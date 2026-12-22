"""Prepare real de uma cena: merge -> geradores -> `resolved` validado.

O resultado aponta só para arquivos que já existem no storage. Nada é gravado no banco aqui:
quem chama (worker/executors.py) grava `scene.resolved` depois da validação.
"""

import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assets.service import resolve_key
from app.contents import counter as counter_mod
from app.contents import crop as crop_mod
from app.contents import motion as motion_mod
from app.contents import parent_ref
from app.contents.defaults import (
    ANIMATION_DURATION_MS, DEFAULT_SCENE_DURATION, FILL, TRANSITION_FPS, MOTION_INTENSITY, SUBTITLE, SUBTITLE_SHADOW, TEXT_BOX,
    HIGHLIGHT, PROGRESS_BAR, PROGRESS_PERCENT, TEXT_REVEAL, SFX_VOLUME_DEFAULT,
    output_size,
)
from app.contents.models import Chapter, Content, Scene
from app.contents.resolved import RESOLVED_VERSION, element_target_ms, resolved_keys, validate_resolved
from app.contents.settings import effective
from app.core.storage import LocalStorage
from app.generations import service as generations
from app.generators import ai_image, ai_video, animated, dedupe, face_focus, graphics, media_probe, pick, remote_asset, tts
from app.remote_assets.service import SqlRemoteAssets

log = logging.getLogger(__name__)


def remote_repo(session: Session) -> SqlRemoteAssets:
    return SqlRemoteAssets(session)

DEFAULT_BG_AUDIO_VOLUME = 0.2
MAX_AI_ELEMENT_SIDE = 1024
_NON_VISUAL = {"placement", "start", "end", "animation", "motion"}


def _italic(el: dict, sub: dict) -> bool:
    """`italic` do elemento; ausente/null herda a legenda (`is None`: `false` explícito vale)."""
    return el["italic"] if el.get("italic") is not None else sub["italic"]


def _text_limits(el: dict) -> dict:
    """Limites de texto informados, sem default (ausente = ausente no `resolved`)."""
    return {k: el[k] for k in ("max_lines", "min_font_size", "max_height") if el.get(k) is not None}


def normalize_animation(anim: str | dict | None) -> dict | None:
    """Pedido (string ou objeto) -> `{in, out, duration_ms}` ou None. Nomes não são validados (o motor recusa com erro 5).

    Sufixo `_in`/`_out` é opcional e removido (`fade_in` -> `fade`, `zoom_out` -> `zoom`); `none` = sem animação.
    """
    if anim is None:
        return None
    if isinstance(anim, str):
        anim = {"in": anim}

    def name(n: str | None) -> str | None:
        if n is None:
            return None
        n = n.strip().lower()
        for suf in ("_in", "_out"):
            if n.endswith(suf):
                n = n[: -len(suf)]
        return None if n in ("", "none") else n

    a_in, a_out = name(anim.get("in")), name(anim.get("out"))
    if a_in is None and a_out is None:
        return None
    dur = anim.get("duration")
    return {"in": a_in, "out": a_out,
            "duration_ms": ANIMATION_DURATION_MS if dur is None else max(1, int(round(float(dur) * 1000)))}


def _element_motion(motion: dict | None, *, words: list[dict], D: float, path: str,
                    stagger: float = 0.0) -> tuple[dict | None, list[dict]]:
    """Motion de elemento do pedido -> (RMotion, eventos de sfx). Preset = formato v3; ações = tracks."""
    if not motion:
        return None, []
    if "type" in motion:
        return motion_mod.preset_motion(motion, MOTION_INTENSITY), []
    r = motion_mod.resolve(motion, words=words, D=D, path=path, stagger=stagger)
    return r.motion, r.sfx


def _sfx_volume(volume: float | None, sfx_default: float) -> float:
    """Volume explícito do SFX > `audio.sfx_volume` (default da cena) > 1.0."""
    return volume if volume is not None else sfx_default


def _motion_sfx(events: list[dict], uid: str, position: int, slot: str, duration_ms: int,
                sfx_default: float, anchor: str = "motion") -> list[dict]:
    """Eventos de sfx de ação -> entradas `scene.sfx`. Pasta: arquivo sorteado de forma determinística."""
    out = []
    for ev in events:
        src = ev["sfx"]["source"]
        key = src
        path = resolve_key(src)
        if path is not None and path.is_dir():
            key = pick.pick_file(src, seed=f"{uid}|s{position}|{slot}|a{ev['action']}|sfx", exts=pick.AUDIO_EXT)
        vol = _sfx_volume(ev["sfx"]["volume"], sfx_default)
        out.append(motion_mod.sfx_entry(key, vol, ev["start"], ev["sfx"]["offset"], duration_ms, anchor))
    return out


def _counter_sfx(c: dict, vals: list[dict], uid: str, position: int, idx: int, duration_ms: int,
                 sfx_default: float) -> list[dict]:
    spec = counter_mod.sfx_spec(c)
    if spec is None:
        return []
    key = spec["source"]
    path = resolve_key(key)
    if path is not None and path.is_dir():
        key = pick.pick_file(key, seed=f"{uid}|s{position}|e{idx}|sfx", exts=pick.AUDIO_EXT)
    vol = _sfx_volume(spec["volume"], sfx_default)
    return [motion_mod.sfx_entry(key, vol, t, 0.0, duration_ms, "counter")
            for t in counter_mod.sfx_times(c, vals)]


def _resolve_shadow(shadow: dict | None) -> dict | None:
    """None -> sem sombra; dict (inclusive `{}`) -> default completado com os campos informados."""
    return None if shadow is None else {**SUBTITLE_SHADOW, **shadow}


def transition_frames(settings: dict) -> int:
    """T (frames) da mistura entre cenas do conteúdo; 0 = desligada."""
    return int(round(float((settings.get("transitions") or {}).get("duration") or 0) * TRANSITION_FPS))


def edge_frames(settings: dict, edge: str) -> int:
    """I (intro) ou O (outro) em frames; 0 = desligado."""
    return int(round(float(((settings.get("transitions") or {}).get(edge) or {}).get("duration") or 0) * TRANSITION_FPS))


def transition_out(positions: list[int], settings_by_pos: dict[int, dict], position: int) -> tuple[int, int, str, bool]:
    """`(T, out_frames, type, in_active)` da cena: `type` efetivo de N governa N -> N+1; `none` = corte seco.

    `in_active` = a cena de entrada tem emenda (derivada de N-1; só para validar duração, não vai no resolved)."""
    me = settings_by_pos[position]
    typ = (me.get("transitions") or {}).get("type") or "fade"
    t = transition_frames(me)
    if t <= 0:
        return 0, 0, typ, False
    i = positions.index(position)

    def active(pos: int) -> bool:
        return (settings_by_pos[pos].get("transitions") or {}).get("type") != "none"

    out_f = t if i < len(positions) - 1 and active(position) else 0
    in_active = i > 0 and active(positions[i - 1])
    return t, out_f, typ, in_active


# ---------- materiais gerados (com hash para dedupe) ----------


class Material:
    """Um material gerável de uma cena (fundo ou elemento) e o hash do seu spec."""

    def __init__(self, slot: str, kind: str, spec: dict[str, Any]):
        self.slot, self.kind, self.spec = slot, kind, spec
        self.hash = dedupe.spec_hash({"kind": kind, **spec})


def _ai_spec(src: dict, w: int, h: int) -> dict:
    params = dict(src.get("params") or {})
    w, h = int(params.pop("width", w)), int(params.pop("height", h))
    return {"provider": src.get("provider") or "pollinations", "prompt": src["prompt"],
            "content_type": src.get("content_type") or "image", "params": params, "width": w, "height": h}


def _element_material(slot: str, el: dict, out_w: int, out_h: int) -> Material | None:
    t = el.get("type")
    side = min(out_w, out_h, MAX_AI_ELEMENT_SIDE)
    if t == "ai":
        return Material(slot, "ai", _ai_spec(el, side, side))
    if t == "remote_asset":
        return Material(slot, "remote_asset", {"slug": el["slug"]})
    if t == "icon" or (t == "html" and not el.get("animated")):
        spec = {k: v for k, v in el.items() if k not in _NON_VISUAL and v is not None}
        spec["width"] = out_w
        return Material(slot, "graphic", spec)
    return None


def _background_material(bg_visual: dict | None, out_w: int, out_h: int) -> Material | None:
    if not bg_visual:
        return None
    if bg_visual["type"] == "ai":
        return Material("bg", "ai", _ai_spec(bg_visual, out_w, out_h))
    if bg_visual["type"] == "remote_asset":
        return Material("bg", "remote_asset", {"slug": bg_visual["slug"]})
    if bg_visual["type"] == "html" and not bg_visual.get("animated"):
        spec = {k: v for k, v in bg_visual.items() if v is not None and k != "animated"}
        return Material("bg", "graphic", spec | {"width": out_w})
    return None


def scene_materials(settings: dict, scene: dict, out_w: int, out_h: int) -> list[Material]:
    mats: list[Material] = []
    bg = _background_material((settings.get("background") or {}).get("visual"), out_w, out_h)
    if bg:
        mats.append(bg)
    for i, el in enumerate(scene.get("visual_elements") or []):
        m = _element_material(f"el_{i:02d}", el, out_w, out_h)
        if m:
            mats.append(m)
    return mats


def _content_scenes(session: Session, content: Content) -> tuple[list[Scene], dict[int | None, Chapter | None]]:
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)))
    chapters = {c.id: c for c in session.scalars(select(Chapter).where(Chapter.content_id == content.id))}
    return scenes, chapters


def _effective_for(content: Content, scene: Scene, chapters: dict) -> tuple[dict, dict, str]:
    ch = chapters.get(scene.chapter_id) if scene.chapter_id else None
    output = (content.settings or {}).get("output") or {"ratio": "9:16", "quality": "high"}
    return effective(content.settings, output, ch.settings if ch else None, scene.request, content.type,
                     chapter_position=ch.position if ch else None)


def _music_scope(content: Content, scene: Scene, chapter: Chapter | None, scope: str) -> tuple[str, str]:
    """(seed, group) do sorteio da música: uma vez por escopo, não por cena."""
    if scope == "scene":
        group = f"s{scene.position}"
    elif scope == "chapter":
        group = f"c{chapter.position}"
    else:
        group = "content"
    return f"{content.uid}|{group}", group


def _directory_history(scenes: list[Scene], scene: Scene, source: str, window: int) -> list[str]:
    """Chaves de segmentos da pasta `source` nas cenas anteriores do conteúdo (ordem de position)."""
    if window <= 0:
        return []
    keys: list[str] = []
    for s in sorted(scenes, key=lambda x: x.position):
        r = s.resolved
        if s.position >= scene.position or not r:
            continue
        v = (r.get("settings", {}).get("background") or {}).get("visual") or {}
        if v.get("type") == "directory" and v.get("source") == source:
            keys += [x["key"] for x in v["segments"]]
        for el in r.get("scene", {}).get("visual_elements") or []:
            if el.get("type") == "directory" and el.get("source") == source:
                keys += [x["key"] for x in el["segments"]]
    return keys


def _fill_plan(all_scenes: list[Scene], scene: Scene, uid: str, source: str, slot_seed: str, fill: dict | None,
               target_ms: int, used: list[str]) -> list[dict]:
    """Plano de segmentos de um `directory` visual (fundo ou elemento). `used`: chaves já usadas nesta cena."""
    f = {**FILL, **{k: v for k, v in (fill or {}).items() if v is not None}}
    history = _directory_history(all_scenes, scene, source, f["no_repeat_window"]) + used
    avoid = history[-f["no_repeat_window"]:] if f["no_repeat_window"] > 0 else []
    plan = pick.build_plan(source, target_ms, seed=f"{uid}|s{scene.position}|{slot_seed}", strategy=f["strategy"],
                           image_duration_ms=f["image_duration_ms"], max_clips=f["max_clips"], avoid=avoid)
    used.extend(x["key"] for x in plan)
    return plan


def _sfx_start_ms(sfx: dict, words: list[dict], duration_ms: int, position: int, i: int,
                  tail_frames: int = 0) -> tuple[int, str]:
    """(start_ms relativo à cena, anchor) de um SFX."""
    at = sfx["at"]
    if at.get("ms") is not None:
        base, anchor = int(at["ms"]), "ms"
    elif at.get("word_index") is not None:
        idx = int(at["word_index"])
        if not words:
            raise ValueError(f"scene {position}: sfx[{i}] usa word_index mas a cena não tem narração")
        if idx >= len(words):
            raise ValueError(f"scene {position}: sfx[{i}] word_index {idx} fora do intervalo (0..{len(words) - 1})")
        base, anchor = int(words[idx]["start_ms"]), "word"
    elif at.get("transition") == "in":
        base, anchor = 0, "transition_in"
    else:
        # emenda ativa (out_frames) ou outro na última cena (O); senão o fim da cena
        tail = int(round(tail_frames * 1000 / TRANSITION_FPS))
        base, anchor = duration_ms - tail, "transition_out"
    return base + int(sfx.get("offset_ms") or 0), anchor


# ---------- geração ----------


def _generate_ai(session: Session, content: Content, storage: LocalStorage, m: Material, stem: str) -> dict:
    """Chamada de IA registrada em `app_ai_generations` (origin='content'); cada chamada = uma linha."""
    fn = ai_video.generate if m.spec["content_type"] == "video" else ai_image.generate
    # Sessão própria (ver generations.service.start_content_call): o job não segura lock de linha aqui.
    row_id = generations.start_content_call(session, content, m.spec)
    try:
        meta = fn(m.spec, storage, stem)
    except Exception as e:
        try:
            generations.fail_content_call(session, row_id, e)
        except Exception:  # noqa: BLE001  (não mascara a falha do provedor)
            log.exception("registro de geração %s: falha ao marcar failed", row_id)
        raise
    generations.finish_content_call(session, row_id, meta, storage)
    return meta


def _generate(session: Session, storage: LocalStorage, m: Material, content: Content):
    def gen(stem: str) -> dict:
        if m.kind == "ai":
            return _generate_ai(session, content, storage, m, stem)
        if m.kind == "remote_asset":
            return remote_asset.fetch(m.spec["slug"], remote_repo(session), storage, stem)
        return graphics.render(m.spec, storage, stem)

    return gen


def _kind_of_key(key: str) -> str:
    return "video" if key.rsplit(".", 1)[-1].lower() in {"mp4", "mov", "webm", "mkv", "avi"} else "image"


def _probe_asset(storage: LocalStorage, key: str) -> dict:
    pr = media_probe.probe(storage.local_path(key))
    if not pr.width:
        raise ValueError(f"asset sem dimensões: {key}")
    return {"width": pr.width, "height": pr.height,
            "duration_ms": pr.duration_ms if _kind_of_key(key) == "video" else None}


def _media_fields(meta: dict, key: str) -> tuple[str, dict]:
    """(`image`|`video`, {width,height,duration_ms}) de um meta de gerador."""
    mtype = meta.get("type") or ("video" if meta.get("duration_ms") else _kind_of_key(key))
    dur = meta.get("duration_ms") if mtype == "video" else None
    return mtype, {"width": meta["width"], "height": meta["height"], "duration_ms": dur}


def _crop_element(storage: LocalStorage, el: dict, key: str) -> dict | None:
    """`aspect` do elemento: `{key, width, height}` do recorte. Sem `aspect` = None (usa o original)."""
    if not el.get("aspect"):
        return None
    return crop_mod.ensure(storage, key, el["aspect"], el.get("focus") or "center")


def _apply_face_focus(storage: LocalStorage, visual: dict) -> None:
    """`focus: face`: ponto do rosto por arquivo (cache por chave). Sem rosto, o campo fica ausente (crop central)."""
    cache: dict[str, dict | None] = {}

    def point(key: str) -> dict | None:
        if key not in cache:
            cache[key] = face_focus.detect(storage.local_path(key))
        return cache[key]

    if visual["type"] == "directory":
        for seg in visual["segments"]:
            if f := point(seg["key"]):
                seg["focus"] = f
    elif visual["type"] in ("image", "video", "ai", "remote_asset"):
        if f := point(visual["key"]):
            visual["focus"] = f


# ---------- prepare ----------


def prepare_scene(session: Session, content: Content, scene: Scene, storage: LocalStorage) -> dict[str, Any]:
    """`resolved` validado da cena. Levanta se algum gerador ou a validação falhar."""
    output_req = (content.settings or {}).get("output") or {"ratio": "9:16", "quality": "high"}
    out_w, out_h = output_size(output_req["ratio"], output_req["quality"])
    is_image = content.type == "image"

    all_scenes, chapters = _content_scenes(session, content)
    per_scene: dict[int, list[Material]] = {}
    eff_by_pos: dict[int, dict] = {}
    for s in all_scenes:
        st, sc, _ = _effective_for(content, s, chapters)
        eff_by_pos[s.position] = st
        per_scene[s.id] = scene_materials(st, sc, out_w, out_h)
    # remote_asset não entra no dedupe: cada uso escolhe uma mídia (ver `material`)
    shared = dedupe.shared_hashes(
        [m.hash for m in mats if m.kind != "remote_asset"] for mats in per_scene.values())
    mats_by_slot = {m.slot: m for m in per_scene.get(scene.id, [])}

    settings, sc, audio_scope = _effective_for(content, scene, chapters)
    sfx_default = (settings.get("audio") or {}).get("sfx_volume")
    sfx_default = SFX_VOLUME_DEFAULT if sfx_default is None else sfx_default
    settings, sc = parent_ref.substitute(session, storage, content, settings, sc)  # thumb: ref ao pai -> imagem
    scene_dir = f"contents/{content.uid}/scenes/{scene.position:02d}"
    storage.delete_tree(f"{scene_dir}/assets")  # redo: não deixa sobra de execução anterior
    chapter = chapters.get(scene.chapter_id) if scene.chapter_id else None

    done: dict[str, dict] = {}  # hash -> meta: mesmo spec na mesma cena (fundo + elemento) gera uma vez
    ra_have: dict[int, dict] = {}  # media_id -> meta: remote_asset já usados nesta cena (bg + elementos)

    def material(slot: str) -> tuple[dict, str]:
        m = mats_by_slot[slot]
        if m.kind == "remote_asset":  # cada uso escolhe mídia diferente (fallback: repete sem válidas suficientes)
            meta = remote_asset.fetch(m.spec["slug"], remote_repo(session), storage,
                                      f"{scene_dir}/assets/{slot}", have=ra_have)
            ra_have[meta.pop("media_id")] = meta
            return meta, meta["key"]
        if m.hash not in done:
            done[m.hash] = dedupe.materialize(
                session, storage, uid=content.uid, h=m.hash, shared=m.hash in shared,
                scene_dir=scene_dir, slot=slot, generate=_generate(session, storage, m, content),
            )
        return done[m.hash], done[m.hash]["key"]

    jn_total, jn_out, jn_type, jn_in_active = (0, 0, "fade", False)
    intro_f = outro_f = 0
    if not is_image:
        positions = [x.position for x in all_scenes]
        jn_total, jn_out, jn_type, jn_in_active = transition_out(positions, eff_by_pos, scene.position)
        if scene.position == positions[0]:
            intro_f = edge_frames(settings, "intro")
        if scene.position == positions[-1]:
            outro_f = edge_frames(settings, "outro")

    # --- narração e duração ---
    narration = None
    tts_resolved = None
    duration_ms = None
    if not is_image:
        tts_cfg = settings.get("tts") or {}
        has_voice = bool(tts_cfg.get("voice") or tts_cfg.get("audio_file"))
        text = (sc.get("narration") or "").strip()
        if text and has_voice:
            n = tts.narrate(text, tts_cfg, storage, scene_dir, fx=settings.get("narration_fx"),
                            cache_dir=f"contents/{content.uid}/_cache")
            narration = {"text": text, "audio_key": n["audio_key"],
                         "timestamps_source": n["timestamps_source"], "words": n["words"]}
            duration_ms = n["duration_ms"]
            tts_resolved = tts_cfg  # sem narração: tts=null e legenda desligada
        explicit = sc.get("duration")
        if explicit is not None:  # o schema garante: só sem narração
            duration_ms = int(round(float(explicit) * 1000))
        elif duration_ms is not None:
            # a fala não perde o trecho da emenda nem o do outro
            duration_ms += int(round((jn_out + outro_f) * 1000 / TRANSITION_FPS))
        if duration_ms is None:
            duration_ms = int(DEFAULT_SCENE_DURATION * 1000)
        n_frames = int(round(duration_ms * TRANSITION_FPS / 1000))
        if jn_total > 0 and n_frames < 2 * jn_total + 1:
            raise ValueError(f"scene {scene.position}: duração curta demais para transitions.duration "
                             f"(precisa de pelo menos 2T+1 frames, T={jn_total})")
        need = intro_f + (jn_total if jn_out > 0 else 0) + outro_f + (jn_total if jn_in_active else 0) + 1
        if (intro_f or outro_f) and n_frames < need:
            raise ValueError(f"scene {scene.position}: duração curta demais para transitions.intro/outro "
                             f"(precisa de pelo menos {need} frames, tem {n_frames})")

    # --- settings resolvidos ---
    bg = settings.get("background") or {}
    r_bg_audio = None
    if bg.get("audio") and not is_image:  # imagem herda a marca, mas não tem áudio
        a = bg["audio"]
        key = a["source"]
        seed, group = _music_scope(content, scene, chapter, audio_scope)
        strategy = a.get("strategy") or "loop"
        tracks = None
        if a["type"] == "directory":
            key = pick.pick_file(key, seed=seed, exts=pick.AUDIO_EXT)
            if strategy == "playlist":
                tracks = pick.pick_playlist(a["source"], seed=seed, exts=pick.AUDIO_EXT)
        else:
            strategy = "loop"
        r_bg_audio = {"key": key, "volume": a.get("volume") if a.get("volume") is not None else DEFAULT_BG_AUDIO_VOLUME,
                      "scope": audio_scope, "group": group, "strategy": strategy}
        if tracks:
            r_bg_audio["tracks"] = tracks
    r_bg_visual = None
    dir_used: list[str] = []  # chaves de `directory` já usadas nesta cena (fundo + elementos)
    if bg.get("visual"):
        v = bg["visual"]
        if v["type"] == "color":
            r_bg_visual = {"type": "color", "color": v["color"]}
        elif v["type"] == "html" and v.get("animated"):
            spec = {k: x for k, x in v.items() if x is not None} | {"width": out_w, "height": out_h,
                                                                  "transparent": False}
            meta = animated.render(spec, narration["words"] if narration else [], duration_ms, storage,
                                   f"{scene_dir}/assets/bg")
            _t, f = _media_fields(meta, meta["key"])
            r_bg_visual = {"type": "video", "key": meta["key"], **f}
        elif v["type"] == "html":
            meta, key = material("bg")
            mtype, f = _media_fields(meta, key)
            r_bg_visual = {"type": mtype, "key": key, **f}
        elif v["type"] in ("ai", "remote_asset"):
            meta, key = material("bg")
            _t, f = _media_fields(meta, key)
            r_bg_visual = {"type": v["type"], "key": key, **f}
        else:
            key = v["source"]
            vtype = v["type"]
            if vtype == "directory" and not is_image:
                plan = _fill_plan(all_scenes, scene, content.uid, key, "bg", v.get("fill"), duration_ms, dir_used)
                r_bg_visual = {"type": "directory", "source": key, "segments": plan}
            else:
                if vtype == "directory":  # imagem: 1 arquivo de imagem, `fill` ignorado
                    key = pick.pick_file(key, seed=f"{content.uid}|s{scene.position}|bg", exts=pick.IMAGE_EXT)
                    vtype = "image"
                r_bg_visual = {"type": vtype, "key": key, **_probe_asset(storage, key)}
        if v.get("focus") == "face" and r_bg_visual is not None:
            _apply_face_focus(storage, r_bg_visual)

    r_settings: dict[str, Any] = {
        "placement": settings["placement"],
        "background": {"audio": r_bg_audio, "visual": r_bg_visual},
    }
    if not is_image:
        sub = dict(settings["subtitle"])
        sub["font"] = {"key": sub["font"]}
        sub["shadow"] = _resolve_shadow(sub.get("shadow"))
        if narration is None:
            sub["enabled"] = False
        tr = settings["transitions"]

        def _edge(name: str, f: int) -> dict | None:
            return {"type": tr[name]["type"], "frames": f, "color": tr[name].get("color") or "black"} if f > 0 else None

        audio = {k: v for k, v in settings["audio"].items() if k != "sfx_volume"}  # sfx_volume fica só na API (D2)
        r_settings.update(tts=tts_resolved, subtitle=sub, audio=audio, transitions={
            "type": jn_type, "frames": jn_total, "out_frames": jn_out,
            "flash_frames": int(tr.get("flash_frames") or 0),  # só no nível do conteúdo (422 em capítulo/cena)
            "intro": _edge("intro", intro_f), "outro": _edge("outro", outro_f)})

    # --- elementos visuais ---
    words = (narration or {}).get("words") or []
    elements: list[dict[str, Any]] = []
    D = (duration_ms or 0) / 1000
    scene_motion = sc.get("motion") or {}
    step = float(scene_motion.get("stagger") or 0) if "type" not in scene_motion else 0.0
    group_n: dict[str, int] = {}
    motion_sfx: list[dict] = []
    prefix = f"scene {scene.position}"
    for i, el in enumerate(sc.get("visual_elements") or []):
        slot = f"el_{i:02d}"
        timing: dict[str, Any] = {}
        offset = 0.0
        if not is_image:
            em = el.get("motion") or {}
            grp = em.get("stagger_group") if "type" not in em else None
            if grp:
                offset = step * group_n.get(grp, 0)
                group_n[grp] = group_n.get(grp, 0) + 1
            try:
                r_motion, events = _element_motion(el.get("motion"), words=words, D=D,
                                                   path=f"visual_elements[{i}].motion", stagger=offset)
            except motion_mod.MotionError as e:
                raise ValueError(f"{prefix}: {e}") from None
            motion_sfx += _motion_sfx(events, content.uid, scene.position, f"e{i}", duration_ms, sfx_default)
            # no progress_bar o `start` do pedido é o início do enchimento (`start_t`), não o do elemento
            el_start = None if el["type"] == "progress_bar" else el.get("start")
            timing = {"start": el_start or 0.0, "end": el.get("end"),
                      "animation": normalize_animation(el.get("animation")), "motion": r_motion}
        base = {"placement": el.get("placement"), **timing}
        t = el["type"]
        if t == "counter":
            sub = {**SUBTITLE, **(settings.get("subtitle") or {})}
            tb = {k: (el[k] if el.get(k) is not None else d) for k, d in TEXT_BOX.items()
                  if k in ("padding", "radius", "background_color")}
            m = el.get("motion") or {}
            on_missing = (m.get("on_missing") if "type" not in m else None) or "proportional"
            rm = base.get("motion")
            vis = rm.get("visible") if rm and "tracks" in rm else None
            cs = el.get("count_start")
            try:
                t0 = motion_mod.anchor_time(cs, words, D, on_missing, f"visual_elements[{i}].count_start")
            except motion_mod.MotionError as e:
                raise ValueError(f"{prefix}: {e}") from None
            if t0 is None:
                t0 = vis["from"] if vis else (base["start"] or 0.0)
            else:
                t0 += offset
            vals = counter_mod.values(el, t0, D)
            elements.append({"type": "counter", "values": vals,
                             "font": {"key": el.get("font") or sub["font"]},
                             "font_size": el.get("font_size") or sub["font_size"],
                             "color": el.get("color") or sub["color"], "italic": _italic(el, sub),
                             **tb, **_text_limits(el), **base})
            motion_sfx += _counter_sfx(el, vals, content.uid, scene.position, i, duration_ms, sfx_default)
            continue
        if t == "progress_bar":
            m = el.get("motion") or {}
            on_missing = (m.get("on_missing") if "type" not in m else None) or "proportional"
            rm = base.get("motion")
            vis = rm.get("visible") if rm and "tracks" in rm else None
            try:
                t0 = motion_mod.anchor_time(el.get("start"), words, D, on_missing, f"visual_elements[{i}].start")
            except motion_mod.MotionError as e:
                raise ValueError(f"{prefix}: {e}") from None
            if t0 is None:
                t0 = vis["from"] if vis else 0.0
            else:
                t0 += offset
            pb = {k: (el[k] if el.get(k) is not None else d) for k, d in PROGRESS_BAR.items()}
            if "track_color" in el:  # null explícito = sem trilho
                pb["track_color"] = el["track_color"]
            half = pb["height"] / 2
            radius = half if el.get("radius") is None else min(el["radius"], half)
            percent = None
            if el.get("percent"):
                sub = {**SUBTITLE, **(settings.get("subtitle") or {})}
                ps = el.get("percent_style") or {}
                gap = ps.get("gap")
                percent = {
                    "font": {"key": ps.get("font") or sub["font"]},
                    "font_size": ps.get("font_size") or round(PROGRESS_PERCENT["font_size_ratio"] * pb["height"]),
                    "color": ps.get("color") or pb["color"],
                    "position": ps.get("position") or PROGRESS_PERCENT["position"],
                    "gap": PROGRESS_PERCENT["gap"] if gap is None else gap}
            elements.append({"type": "progress_bar", "from": float(el.get("from", 0.0)), "to": float(el.get("to", 1.0)),
                             "start_t": round(min(D, max(0.0, t0)), 4), **pb, "radius": radius,
                             "percent": percent, **base})
            continue
        if t == "text_reveal":
            sub = {**SUBTITLE, **(settings.get("subtitle") or {})}
            m = el.get("motion") or {}
            on_missing = (m.get("on_missing") if "type" not in m else None) or "proportional"
            rm = base.get("motion")
            vis = rm.get("visible") if rm and "tracks" in rm else None
            try:
                t0 = motion_mod.anchor_time(el.get("reveal_start"), words, D, on_missing,
                                            f"visual_elements[{i}].reveal_start")
            except motion_mod.MotionError as e:
                raise ValueError(f"{prefix}: {e}") from None
            if t0 is None:
                t0 = vis["from"] if vis else (base["start"] or 0.0)
            else:
                t0 += offset
            letter = el.get("unit") == "letter"
            d = TEXT_REVEAL["letter" if letter else "word"]
            pick_ = lambda k: el[k] if el.get(k) is not None else TEXT_REVEAL[k]  # noqa: E731
            shadow = el.get("shadow")
            elements.append({
                "type": "text_reveal", "text": el["text"], "unit": "letter" if letter else "word",
                "reveal_t": round(min(D, max(0.0, t0)), 4),
                "font": {"key": el.get("font") or sub["font"]},
                "font_size": el.get("font_size") or sub["font_size"],
                "color": el.get("color") or sub["color"], "italic": _italic(el, sub),
                "stagger_frames": float(el["stagger_frames"] if el.get("stagger_frames") is not None
                                        else d["stagger_frames"]),
                "unit_duration_frames": el.get("unit_duration_frames") or d["unit_duration_frames"],
                "blur_from": pick_("blur_from"), "rise_px": pick_("rise_px"), "ease": pick_("ease"),
                "shadow": None if shadow is None else {**TEXT_REVEAL["shadow"], **shadow},
                "align": el.get("align") or TEXT_BOX["align"],
                "stroke_color": el.get("stroke_color"), "stroke_width": el.get("stroke_width") or 0,
                **_text_limits(el), **base})
            continue
        if t == "highlight":
            hl = {"type": "highlight", "color": el["color"],
                  **{k: (el[k] if el.get(k) is not None else d) for k, d in HIGHLIGHT.items()}}
            if el.get("text"):
                sub = {**SUBTITLE, **(settings.get("subtitle") or {})}
                hl.update(text=el["text"], font={"key": el.get("font") or sub["font"]},
                          font_size=el.get("font_size") or sub["font_size"], italic=_italic(el, sub))
            elements.append({**hl, **base})
            continue
        if t == "text_box":
            sub = {**SUBTITLE, **(settings.get("subtitle") or {})}  # defaults do text_box vêm da legenda (D4)
            tb = {k: (el[k] if el.get(k) is not None else d) for k, d in TEXT_BOX.items()}
            elements.append({"type": "text_box", "text": el["text"],
                             "font": {"key": el.get("font") or sub["font"]},
                             "font_size": el.get("font_size") or sub["font_size"],
                             "color": el.get("color") or sub["color"], "italic": _italic(el, sub),
                             **tb, **_text_limits(el), **base})
        elif t == "image":
            key = el["source"]
            size = _crop_element(storage, el, key) or _probe_asset(storage, key)
            elements.append({"type": "image", "source_type": "image", "key": size.get("key", key),
                             "width": size["width"], "height": size["height"], **base})
        elif t == "directory" and not is_image:
            target = element_target_ms(base["start"], base["end"], duration_ms)
            if target <= 0:
                raise ValueError(f"scene {scene.position}: visual_elements[{i}] directory sem janela de tempo")
            plan = _fill_plan(all_scenes, scene, content.uid, el["source"], f"el{i}", el.get("fill"), target, dir_used)
            elements.append({"type": "directory", "source": el["source"], "segments": plan, **base})
        elif t == "directory":  # imagem: 1 arquivo de imagem, `fill` ignorado
            key = pick.pick_file(el["source"], seed=f"{content.uid}|s{scene.position}|el{i}", exts=pick.IMAGE_EXT)
            elements.append({"type": "image", "source_type": "directory", "key": key,
                             **{k: v for k, v in _probe_asset(storage, key).items() if k != "duration_ms"}, **base})
        elif t == "html" and el.get("animated"):
            spec = {k: v for k, v in el.items() if k not in _NON_VISUAL and v is not None}
            spec.setdefault("width", out_w)
            spec.setdefault("height", out_h)
            # depende da narração da cena: nunca compartilhado entre cenas
            meta = animated.render(spec, words, duration_ms, storage, f"{scene_dir}/assets/{slot}")
            elements.append({"type": "video", "source_type": "html", "key": meta["key"],
                             "width": meta["width"], "height": meta["height"], **base})
        else:  # ai, remote_asset, html estático, icon
            meta, key = material(slot)
            mtype, f = _media_fields(meta, key)
            if el.get("aspect"):  # ai imagem / remote_asset imagem (o schema barra os demais tipos)
                if mtype == "video":
                    raise ValueError(f"scene {scene.position}: visual_elements[{i}] `aspect` só vale para imagem")
                f = _crop_element(storage, el, key) or f
                key = f.get("key", key)
            elements.append({"type": mtype, "source_type": "image" if t == "image" else t, "key": key,
                             "width": f["width"], "height": f["height"], **base})

    scene_body: dict[str, Any] = {
        "position": scene.position,
        "chapter_position": chapter.position if chapter else None,
        "visual_elements": elements,
    }
    if not is_image:
        r_sfx = []
        for i, fx in enumerate(sc.get("sfx") or []):
            key = fx["source"]
            if fx["type"] == "directory":
                key = pick.pick_file(key, seed=f"{content.uid}|s{scene.position}|sfx{i}", exts=pick.AUDIO_EXT)
            start_ms, anchor = _sfx_start_ms(fx, words, duration_ms, scene.position, i, jn_out or outro_f)
            r_sfx.append({"key": key, "volume": _sfx_volume(fx.get("volume"), sfx_default), "start_ms": start_ms, "anchor": anchor})
        s_motion = sc.get("motion")
        if s_motion and "type" not in s_motion:  # ações: tracks do fundo (+ sfx); só `stagger` = sem motion
            try:
                r = motion_mod.resolve(s_motion, words=words, D=D, path="motion", background=True)
            except motion_mod.MotionError as e:
                raise ValueError(f"{prefix}: {e}") from None
            s_motion = r.motion
            motion_sfx += _motion_sfx(r.sfx, content.uid, scene.position, "bg", duration_ms, sfx_default)
        r_sfx += sorted(motion_sfx, key=lambda x: x["start_ms"])
        scene_body.update(duration_ms=duration_ms, narration=narration, motion=s_motion,
                          filters=sc.get("filters"), sfx=r_sfx)

    resolved = {
        "version": RESOLVED_VERSION,
        "output": {**output_req, "width": out_w, "height": out_h},
        "settings": r_settings,
        "scene": scene_body,
    }
    data = validate_resolved(resolved, content.type)
    _drop_null_v2_keys(data)
    missing = [k for k in resolved_keys(data) if not storage.exists(k)]
    if missing:
        raise FileNotFoundError(f"resolved aponta para chaves inexistentes no storage: {missing}")
    return data


def _drop_null_v2_keys(data: dict[str, Any]) -> None:
    """Omite `transitions.intro|outro`, `subtitle.shadow`, `element.motion` e os limites de texto quando null:
    ausente == null para o studio (extra=forbid) e para o schema da API (default None)."""
    tr = data["settings"].get("transitions")
    if tr is not None:
        if not tr.get("flash_frames"):
            tr.pop("flash_frames", None)
        for k in ("intro", "outro"):
            if tr.get(k) is None:
                tr.pop(k, None)
    sub = data["settings"].get("subtitle")
    if sub is not None and sub.get("shadow") is None:
        sub.pop("shadow", None)
    (data["scene"].get("narration") or {}).pop("timestamps_key", None)
    for el in data["scene"]["visual_elements"]:
        for k in ("motion", "max_lines", "min_font_size", "max_height"):
            if el.get(k) is None:
                el.pop(k, None)


def resolved_json(data: dict[str, Any]) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=1).encode()
