"""Transições unificadas (contrato 2026-11-28-transitions.md) e sombra `{}`."""

import pytest
from pydantic import ValidationError

from app.contents.defaults import SUBTITLE_SHADOW
from app.contents.prepare import _resolve_shadow
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.helpers import auth, fixture
from sqlalchemy import select

from app.contents.models import Content, Scene
from app.jobs.models import Job
from tests.test_prepare import _run
from worker.loop import drain


def _body(scenes, settings=None, chapters=None):
    b = fixture("short_scenes")
    b.pop("scenes", None)
    b["settings"] = {**(b.get("settings") or {}), **(settings or {})}
    # a marca `default` liga intro/outro (0.4 s): os testes partem de bordas desligadas
    tr = dict(b["settings"].get("transitions") or {})
    for edge in ("intro", "outro"):
        tr[edge] = {"duration": 0, **(tr.get(edge) or {})}
    b["settings"]["transitions"] = tr
    if chapters:
        b["chapters"] = chapters
    else:
        b["scenes"] = scenes
    return b


def _d(extra=None):
    return {"duration": 3, **(extra or {})}


JD = {"transitions": {"type": "dissolve", "duration": 0.5}}


# ---- A1: sombra ----


def test_resolve_shadow_regra():
    assert _resolve_shadow(None) is None
    assert _resolve_shadow({}) == SUBTITLE_SHADOW
    assert _resolve_shadow({"blur": 1}) == {**SUBTITLE_SHADOW, "blur": 1}


def test_shadow_vazio_vira_default_e_null_remove(client, session, token, cstorage):
    b = _body([
        _d({"subtitle": {"shadow": {}}}),
        _d({"subtitle": {"shadow": None}}),
        _d(),
    ])
    _, sc = _run(client, session, token, b)
    sub = [s.resolved["settings"]["subtitle"] for s in sc]
    assert sub[0]["shadow"] == SUBTITLE_SHADOW
    assert "shadow" not in sub[1] and "shadow" not in sub[2]


def test_shadow_vazio_no_conteudo(client, session, token, cstorage):
    b = _body([_d(), _d({"subtitle": {"shadow": None}})], settings={"subtitle": {"shadow": {}}})
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved["settings"]["subtitle"]["shadow"] == SUBTITLE_SHADOW
    assert "shadow" not in sc[1].resolved["settings"]["subtitle"]


# ---- A1: pedido ----


def _bad(body):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(body)


def test_formato_antigo_422():
    _bad(_body([_d()], settings={"transitions": {"enabled": True}}))
    _bad(_body([_d()], settings={"junction": {}}))
    _bad(_body([_d({"junction": {"type": "fade"}})]))


def test_type_fora_do_catalogo_422():
    _bad(_body([_d()], settings={"transitions": {"type": "zoom_in"}}))
    _bad(_body([_d()], settings={"transitions": {"type": "zoomin"}}))
    _bad(_body([_d()], settings={"transitions": {"intro": {"type": "none"}}}))
    _bad(_body([_d({"transitions": {"type": "nope"}})]))
    ContentRequest.model_validate(_body([_d({"transitions": {"type": "none"}})]))
    ContentRequest.model_validate(_body([_d({"transitions": {"type": "hblur"}})]))


def test_duration_intro_outro_em_cena_ou_capitulo_422():
    for extra in ({"duration": 0.5}, {"intro": {"duration": 0.5}}, {"outro": {"duration": 0.5}}):
        _bad(_body([_d({"transitions": extra})]))
        ch = [{"title": "c", "settings": {"transitions": extra}, "scenes": [_d()]}]
        _bad(_body(None, chapters=ch))
    ContentRequest.model_validate(_body([_d({"transitions": {"type": "none"}})], settings=JD))


def test_duration_limites():
    for bad in (-0.1, 2.5):
        _bad(_body([_d()], settings={"transitions": {"duration": bad}}))
        _bad(_body([_d()], settings={"transitions": {"intro": {"duration": bad}}}))


def test_transitions_em_image_422():
    b = fixture("image_carousel")
    b["settings"] = {**(b.get("settings") or {}), **JD}
    _bad(b)
    b = fixture("image_carousel")
    b["scenes"][0]["transitions"] = {"type": "fade"}
    _bad(b)


def test_redo_com_duration_na_cena_422(client, session, token, cstorage):
    c, _ = _run(client, session, token, _body([_d(), _d()]))
    r = client.put(f"/contents/{c.uid}/scenes/1", json={"request": {"transitions": {"duration": 1}}},
                   headers=auth(token))
    assert r.status_code == 422


def _studio_literal(name: str):
    import ast
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "studio" / "studio" / "fx" / "transitions.py"
    for node in ast.parse(src.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == name:
            return ast.literal_eval(node.value)
    return None


def test_catalogo_api_igual_ao_studio():
    from app.contents.catalogs import TRANSITION_EDGE_TYPES, TRANSITION_TYPES

    cat, edge = _studio_literal("CATALOG"), _studio_literal("EDGE_CATALOG")
    assert cat is not None, "CATALOG não encontrado no studio"
    assert edge is not None, "EDGE_CATALOG não encontrado no studio"
    assert set(cat) == set(TRANSITION_TYPES) and len(TRANSITION_TYPES) == 20
    assert set(edge) == set(TRANSITION_EDGE_TYPES) and len(TRANSITION_EDGE_TYPES) == 13


def test_tipos_de_camera_no_pedido_e_flash_frames():
    for t in ("whip_up", "whip_down", "whip_left", "whip_right", "zoom_in_through", "zoom_out", "diagonal"):
        ContentRequest.model_validate(_body([_d({"transitions": {"type": t}})], settings={"transitions": {"type": t}}))
    ContentRequest.model_validate(_body([_d()], settings={"transitions": {"type": "whip_left", "flash_frames": 2}}))
    ContentRequest.model_validate(_body([_d()], settings={"transitions": {"flash_frames": 0}}))


def test_flash_frames_invalido_422():
    _bad(_body([_d()], settings={"transitions": {"flash_frames": 3}}))
    _bad(_body([_d()], settings={"transitions": {"flash_frames": -1}}))
    _bad(_body([_d({"transitions": {"flash_frames": 1}})]))
    ch = [{"title": "c", "settings": {"transitions": {"flash_frames": 1}}, "scenes": [_d()]}]
    _bad(_body(None, chapters=ch))


def test_intro_outro_so_xfade_422():
    _bad(_body([_d()], settings={"transitions": {"intro": {"type": "whip_up"}}}))
    _bad(_body([_d()], settings={"transitions": {"outro": {"type": "diagonal"}}}))
    ContentRequest.model_validate(_body([_d()], settings={"transitions": {"intro": {"type": "circleopen"}}}))


# ---- A2: resolved ----

EDGES = {"intro": {"type": "fade", "duration": 0.6, "color": "black"},
         "outro": {"type": "fadewhite", "duration": 1.0, "color": "white"}}


def test_desligada_transitions_sem_emenda_nem_bordas(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d(), _d()]))
    for s in sc:
        tr = s.resolved["settings"]["transitions"]
        assert s.resolved["version"] == 5
        assert (tr["frames"], tr["out_frames"]) == (0, 0) and "intro" not in tr and "outro" not in tr
        assert "junction" not in s.resolved["settings"]


def test_resolved_tres_cenas_formato(client, session, token, cstorage):
    b = _body([_d(), _d({"transitions": {"type": "wipeleft"}}), _d()],
              settings={"transitions": {"type": "dissolve", "duration": 0.5, **EDGES}})
    _, sc = _run(client, session, token, b)
    r = [s.resolved for s in sc]
    for x in r:
        ResolvedVideoScene.model_validate(x)
    tr = [x["settings"]["transitions"] for x in r]
    assert tr[0] == {"type": "dissolve", "frames": 15, "out_frames": 15,
                     "intro": {"type": "fade", "frames": 18, "color": "black"}}
    assert tr[1] == {"type": "wipeleft", "frames": 15, "out_frames": 15}
    assert tr[2] == {"type": "dissolve", "frames": 15, "out_frames": 0,
                     "outro": {"type": "fadewhite", "frames": 30, "color": "white"}}


def test_so_intro_outro_sem_mistura(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d(), _d()], settings={"transitions": EDGES}))
    t0, t1 = (s.resolved["settings"]["transitions"] for s in sc)
    assert (t0["frames"], t0["out_frames"], t0["intro"]["frames"], "outro" not in t0) == (0, 0, 18, True)
    assert (t1["out_frames"], t1["outro"]["frames"], "intro" not in t1) == (0, 30, True)


def test_cena_unica_intro_e_outro(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d()], settings={"transitions": EDGES}))
    tr = sc[0].resolved["settings"]["transitions"]
    assert tr["out_frames"] == 0 and tr["intro"]["frames"] == 18 and tr["outro"]["frames"] == 30


def test_type_none_corta_o_par(client, session, token, cstorage):
    b = _body([_d({"transitions": {"type": "none"}}), _d(), _d()], settings=JD)
    _, sc = _run(client, session, token, b)
    j = [s.resolved["settings"]["transitions"] for s in sc]
    assert (j[0]["type"], j[0]["out_frames"]) == ("none", 0)
    assert (j[1]["out_frames"], j[2]["out_frames"]) == (15, 0)


def test_type_por_capitulo(client, session, token, cstorage):
    ch = [{"title": "a", "settings": {"transitions": {"type": "none"}}, "scenes": [_d(), _d()]},
          {"title": "b", "scenes": [_d()]}]
    _, sc = _run(client, session, token, _body(None, settings=JD, chapters=ch))
    j = [s.resolved["settings"]["transitions"] for s in sc]
    assert [x["out_frames"] for x in j] == [0, 0, 0]


def test_duracao_da_narracao_soma_T_e_O(client, session, token, cstorage):
    nar = {"narration": "uma frase um pouco mais longa para medir"}
    _, a = _run(client, session, token, _body([dict(nar), dict(nar)]))
    _, b = _run(client, session, token, _body([dict(nar), dict(nar)], settings={"transitions": {"duration": 0.5}}))
    base = [s.resolved["scene"]["duration_ms"] for s in a]
    got = [s.resolved["scene"]["duration_ms"] for s in b]
    assert got == [base[0] + 500, base[1]]  # só a cena com emenda de saída
    _, o = _run(client, session, token, _body([dict(nar), dict(nar)], settings={"transitions": {"outro": {"duration": 1.0}}}))
    assert [s.resolved["scene"]["duration_ms"] for s in o] == [base[0], base[1] + 1000]
    _, c = _run(client, session, token, _body([_d(), _d()], settings={"transitions": {"duration": 0.5, **EDGES}}))
    assert [s.resolved["scene"]["duration_ms"] for s in c] == [3000, 3000]  # duration explícita não muda


def test_cena_curta_demais_falha_prepare(client, session, token, cstorage):
    b = _body([_d(), {"duration": 0.5}], settings=JD)
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved is not None and sc[1].resolved is None


def test_intro_curto_demais_falha_prepare(client, session, token, cstorage):
    # cena única (um prepare que falha na 1ª cena travaria a fila das seguintes)
    b = _body([{"duration": 0.5}], settings={"transitions": {"intro": {"duration": 0.6}}})
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved is None


def test_sfx_out_ancora_na_emenda_ou_no_outro(client, session, token, cstorage):
    sfx = {"type": "file", "source": "assets/sfx/ui/beep.mp3", "at": {"transition": "out"}}
    b = _body([_d({"sfx": [sfx]}), _d({"sfx": [sfx]})],
              settings={"transitions": {"type": "dissolve", "duration": 0.5, "outro": {"duration": 1.0}}})
    _, sc = _run(client, session, token, b)
    assert sc[0].resolved["scene"]["sfx"][0]["start_ms"] == 3000 - 500
    assert sc[1].resolved["scene"]["sfx"][0]["start_ms"] == 3000 - 1000


# ---- A3: jobs ----


def _jobs(session, c, type_=None):
    js = list(session.scalars(select(Job).where(Job.content_id == c.id).order_by(Job.id)))
    js = [j for j in js if j.superseded_by is None and j.status != "superseded"]
    return [j for j in js if type_ is None or j.type == type_]


def _create(client, session, token, body):
    uid = client.post("/contents", json=body, headers=auth(token)).json()["uid"]
    return session.scalar(select(Content).where(Content.uid == uid))


def test_plano_tres_cenas_duas_emendas(client, session, token, cstorage):
    c = _create(client, session, token, _body([_d(), _d(), _d()], settings=JD))
    order = [j.type for j in _jobs(session, c)]
    assert order == ["prepare", "render_video"] * 3 + ["render_transition"] * 2 + ["render_audio", "concat_video", "mux"]
    sc = {s.id: s.position for s in session.scalars(select(Scene).where(Scene.content_id == c.id))}
    assert sorted(sc[j.scene_id] for j in _jobs(session, c, "render_transition")) == [1, 2]


def test_plano_sem_mistura_igual_a_antes(client, session, token, cstorage):
    c = _create(client, session, token, _body([_d(), _d(), _d()], settings={"transitions": EDGES}))
    assert not _jobs(session, c, "render_transition")


def test_is_ready_e_concat(client, session, token, cstorage):
    from app.jobs.plan import current_jobs, is_ready

    c = _create(client, session, token, _body([_d(), _d(), _d()], settings=JD))
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    pos = {s.id: s.position for s in scenes}
    jobs = current_jobs(session, c.id)
    j12 = next(j for j in jobs if j.type == "render_transition" and pos[j.scene_id] == 1)
    concat = next(j for j in jobs if j.type == "concat_video")

    def ready(j):
        return is_ready(j, jobs, c, next((s for s in scenes if s.id == j.scene_id), None), pos)

    for j in jobs:
        if j.type == "prepare" or (j.type == "render_video" and pos[j.scene_id] == 1):
            j.status = "done"
    assert not ready(j12)  # falta o render_video da cena 2
    for j in jobs:
        if j.type == "render_video":
            j.status = "done"
    assert ready(j12) and not ready(concat)  # concat espera as emendas
    for j in jobs:
        if j.type == "render_transition":
            j.status = "done"
    assert ready(concat)


def test_redo_substitui_emendas_vizinhas(client, session, token, cstorage):
    c = _create(client, session, token, _body([_d(), _d(), _d()], settings=JD))
    drain(session, content_id=c.id)
    assert all(j.status == "done" for j in _jobs(session, c))
    old_ids = {j.id for j in _jobs(session, c, "render_transition")}
    sc = {s.position: s.id for s in session.scalars(select(Scene).where(Scene.content_id == c.id))}

    def redo(pos):
        r = client.put(f"/contents/{c.uid}/scenes/{pos}", json={"request": {"duration": 3, "background": {"visual": {"type": "color", "color": f"#00000{pos}"}}}},
                       headers=auth(token))
        assert r.status_code == 200, r.text
        session.expire_all()
        return sorted(j.scene_id for j in _jobs(session, c, "render_transition") if j.status == "pending")

    assert redo(2) == sorted([sc[1], sc[2]])
    assert len(_jobs(session, c, "render_transition")) == 2
    assert not ({j.id for j in _jobs(session, c, "render_transition")} & old_ids)
    drain(session, content_id=c.id)
    assert redo(1) == [sc[1]]
    drain(session, content_id=c.id)
    assert redo(3) == [sc[2]]
    assert len(_jobs(session, c, "render_transition")) == 2


def test_redo_muda_type_para_none_concat_ok(client, session, token, cstorage):
    c = _create(client, session, token, _body([_d(), _d(), _d()], settings=JD))
    drain(session, content_id=c.id)
    assert all(j.status == "done" for j in _jobs(session, c))
    r = client.put(f"/contents/{c.uid}/scenes/2", json={"request": {"duration": 3, "transitions": {"type": "none"}}},
                   headers=auth(token))
    assert r.status_code == 200, r.text
    drain(session, content_id=c.id)
    session.expire_all()
    assert all(j.status == "done" for j in _jobs(session, c)), [(j.type, j.status, j.error) for j in _jobs(session, c)]
    sc = {s.position: s for s in session.scalars(select(Scene).where(Scene.content_id == c.id))}
    assert sc[2].resolved["settings"]["transitions"]["out_frames"] == 0
    assert sc[1].resolved["settings"]["transitions"]["out_frames"] == 15  # vizinho não depende de N


def test_executores_fake_emenda_none_sem_arquivo(client, session, token, cstorage):
    b = _body([_d({"transitions": {"type": "none"}}), _d({"transitions": {"type": "wipeleft"}}), _d()], settings=JD)
    c = _create(client, session, token, b)
    drain(session, content_id=c.id)
    assert all(j.status == "done" for j in _jobs(session, c))
    jd = cstorage / "contents" / c.uid / "transitions"
    assert not (jd / "01-02.mp4").exists() and (jd / "02-03.mp4").is_file()


def test_flash_frames_no_resolved_e_no_manifest(client, session, token, cstorage, monkeypatch):
    from app.core.config import settings as cfg
    from worker import executors
    from worker.storage import LocalStorage

    calls = []
    b = _body([_d(), _d(), _d()], settings={"transitions": {"type": "whip_left", "duration": 0.4, "flash_frames": 1}})
    c = _create(client, session, token, b)
    drain(session, content_id=c.id)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    for s in scenes:
        ResolvedVideoScene.model_validate(s.resolved)
        assert s.resolved["version"] == 5
        tr = s.resolved["settings"]["transitions"]
        assert (tr["type"], tr["frames"], tr["flash_frames"]) == ("whip_left", 12, 1)
        s.output_key = f"contents/{c.uid}/scenes/{s.position:02d}/output.mp4"
    monkeypatch.setattr(executors, "run_studio", lambda cmd, args, stdin=None: calls.append((cmd, stdin)) or {"ok": True, "elapsed_ms": 1})
    monkeypatch.setattr(cfg, "FAKE_STUDIO", False)
    executors.render_transition(session, Job(content_id=c.id, type="x"), c, scenes[0], LocalStorage())
    cmd, man = calls[-1]
    assert cmd == "render-transition" and (man["type"], man["frames"], man["flash_frames"]) == ("whip_left", 12, 1)


def test_sem_flash_omitido_no_resolved_e_manifest_zero(client, session, token, cstorage):
    _, sc = _run(client, session, token, _body([_d(), _d()], settings=JD))
    assert all("flash_frames" not in s.resolved["settings"]["transitions"] for s in sc)


def test_executores_manifestos_com_transitions(client, session, token, cstorage, monkeypatch):
    """Sem studio real: confere argumentos e manifestos que o worker monta."""
    import json

    from app.core.config import settings as cfg
    from worker import executors
    from worker.storage import LocalStorage

    calls = []

    def fake_run(cmd, args, stdin=None):
        calls.append((cmd, args, stdin))
        return {"ok": True, "elapsed_ms": 1}

    c = _create(client, session, token, _body([_d(), _d({"transitions": {"type": "none"}}), _d()], settings=JD))
    drain(session, content_id=c.id)  # prepare + fakes
    monkeypatch.setattr(executors, "run_studio", fake_run)
    monkeypatch.setattr(cfg, "FAKE_STUDIO", False)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    for s in scenes:
        s.output_key = f"contents/{c.uid}/scenes/{s.position:02d}/output.mp4"
    storage = LocalStorage()
    job = Job(content_id=c.id, type="x")
    executors.render_video(session, job, c, scenes[0], storage)
    assert calls[-1][1][-2:] == ["--transition-frames", "15"] and "-" in calls[-1][1]
    executors.render_transition(session, job, c, scenes[0], storage)
    assert calls[-1][0] == "render-transition"
    jj = calls[-1][2]
    assert (jj["type"], jj["frames"], jj["a"]["position"], jj["b"]["position"]) == ("dissolve", 15, 1, 2)
    n = len(calls)
    executors.render_transition(session, job, c, scenes[1], storage)  # none: não chama o studio
    assert len(calls) == n
    executors.render_audio(session, job, c, None, storage)
    tl = calls[-1][2]
    assert tl["overlap_frames"] == 0 and tl["transitions"] == [{"after_position": 1, "frames": 15}]
    executors.concat_video(session, job, c, None, storage)
    cj = calls[-1][2]
    assert not [p for p in (cstorage / "contents" / c.uid).rglob("*.json") if "_cache" not in p.parts]
    assert cj["version"] == 2
    assert [(s["head_frames"], s["tail_frames"]) for s in cj["scenes"]] == [(0, 15), (15, 0), (0, 0)]
    assert cj["transitions"] == [{"after_position": 1, "key": f"contents/{c.uid}/transitions/01-02.mp4", "frames": 15}]
