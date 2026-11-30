"""`studio concat` e `studio mux` (contrato 2026-11-27-studio-v1, S4)."""

import json
import os
import subprocess
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audio import probe_audio
from .errors import FfmpegFailed, InvalidInput, MissingFile, Unsupported
from .ffmpeg import log, run_ffmpeg
from .paths import resolve_key
from .probe import probe

FRAME_MS_TOL = 1  # folga de arredondamento (ms) além de 1 frame


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConcatScene(_S):
    position: int = Field(ge=1)
    key: str
    head_frames: int = Field(0, ge=0)   # quadros do início consumidos pela transição anterior (v2)
    tail_frames: int = Field(0, ge=0)   # quadros do fim consumidos pela transição seguinte (v2)


class ConcatTransition(_S):
    after_position: int = Field(ge=1)
    key: str
    frames: int = Field(gt=0)


class ConcatSpec(_S):
    version: Literal[1, 2] = 1
    overlap_frames: int = Field(0, ge=0)  # só v1
    scenes: list[ConcatScene] = Field(min_length=1)
    transitions: list[ConcatTransition] = []


def parse_concat(data) -> ConcatSpec:
    if not isinstance(data, dict):
        raise InvalidInput("concat.json deve ser um objeto JSON")
    try:
        spec = ConcatSpec.model_validate(data)
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        raise InvalidInput(f"concat inválido: {errs}") from e
    if spec.overlap_frames > 0:
        raise Unsupported("overlap_frames > 0 (use concat v2 com transitions)")
    if len({s.position for s in spec.scenes}) != len(spec.scenes):
        raise InvalidInput("positions duplicadas no concat")
    if spec.version == 1 and (spec.transitions or any(s.head_frames or s.tail_frames for s in spec.scenes)):
        raise InvalidInput("transitions/head_frames/tail_frames exigem version 2")
    return spec


def _video_signature(path: str, ffprobe: str) -> dict:
    cmd = [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
           "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,time_base",
           "-of", "json", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-300:]}")
    streams = json.loads(r.stdout).get("streams", [])
    if not streams:
        raise FfmpegFailed(f"sem stream de vídeo: {path}")
    st = streams[0]
    return {k: st.get(k) for k in ("codec_name", "profile", "width", "height", "pix_fmt", "r_frame_rate",
                                   "time_base")}


def _probe_dict(p) -> dict:
    return {"duration_ms": p.duration_ms, "frames": p.frames, "fps": round(p.fps, 3),
            "width": p.width, "height": p.height, "codec": p.codec}


def _check_pairs(spec: ConcatSpec, scenes: list[ConcatScene]) -> dict[int, ConcatTransition]:
    """head/tail de cada cena batem com `frames` das transições vizinhas (senão 2)."""
    pos = [s.position for s in scenes]
    tmap = {j.after_position: j for j in spec.transitions}
    if len(tmap) != len(spec.transitions):
        raise InvalidInput("transitions duplicadas no concat")
    for k in tmap:
        i = pos.index(k) if k in pos else -1
        if i < 0 or i == len(pos) - 1:
            raise InvalidInput(f"transição após a cena {k}: sem cena seguinte")
    for i, s in enumerate(scenes):
        want_head = tmap[pos[i - 1]].frames if i > 0 and pos[i - 1] in tmap else 0
        want_tail = tmap[s.position].frames if s.position in tmap else 0
        if s.head_frames != want_head or s.tail_frames != want_tail:
            raise InvalidInput(f"cena {s.position}: head/tail ({s.head_frames}/{s.tail_frames}) diferem das "
                               f"transições vizinhas ({want_head}/{want_tail})")
    return tmap


def _keyframe_dts(path: str, ffprobe: str, idx: int) -> float:
    """dts (s) do pacote `idx` em ordem de decodificação; exige que seja keyframe (corte sem reencode)."""
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "packet=dts_time,flags", "-of", "csv=p=0", path], capture_output=True, text=True)
    if r.returncode != 0:
        raise FfmpegFailed(f"ffprobe falhou em {path}: {r.stderr[-300:]}")
    rows = [ln.split(",") for ln in r.stdout.splitlines() if ln.strip()]
    if idx >= len(rows) or "K" not in rows[idx][1]:
        raise InvalidInput(f"{os.path.basename(path)}: sem keyframe no quadro {idx} "
                           f"(renderize a cena com --transition-frames)")
    return float(rows[idx][0])


def _q(p: str) -> str:
    return "'" + p.replace("'", "'\\''") + "'"


def concat_scenes(data: dict, root: str, out: str, work_dir: str, ffmpeg: str, ffprobe: str) -> dict:
    spec = parse_concat(data)
    scenes = sorted(spec.scenes, key=lambda s: s.position)
    tmap = _check_pairs(spec, scenes)
    paths = []
    for s in scenes:
        p = resolve_key(root, s.key)
        if not os.path.isfile(p):
            raise MissingFile(s.key)
        paths.append(p)
    jpaths = {}
    for k, j in tmap.items():
        p = resolve_key(root, j.key)
        if not os.path.isfile(p):
            raise MissingFile(j.key)
        jpaths[k] = p
    allp = paths + list(jpaths.values())
    sigs = [_video_signature(p, ffprobe) for p in allp]
    for p, sig in zip(allp[1:], sigs[1:]):
        if sig != sigs[0]:
            diff = {k: (sigs[0][k], sig[k]) for k in sig if sig[k] != sigs[0][k]}
            raise InvalidInput(f"{os.path.basename(p)} incompatível com {os.path.basename(allp[0])}: {diff}")
    fps = probe(paths[0], ffprobe).fps or 30.0
    total = 0
    lst = os.path.join(work_dir, "concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s, p in zip(scenes, paths):
            n = probe(p, ffprobe).frames
            if n - s.head_frames - s.tail_frames <= 0:
                raise InvalidInput(f"cena {s.position}: head+tail >= {n} quadros")
            total += n - s.head_frames - s.tail_frames
            f.write(f"file {_q(p)}\n")
            if s.head_frames:
                _keyframe_dts(p, ffprobe, s.head_frames)
                f.write(f"inpoint {s.head_frames / fps:.6f}\n")
            if s.tail_frames:
                # outpoint compara com o dts (adiantado pelo atraso de B-frames), não com o pts; o demuxer
                # mantém pacotes com dts < outpoint, então recua meio quadro para o arredondamento de
                # :.6f nunca jogar o outpoint acima do dts do keyframe (que entraria no corte)
                f.write(f"outpoint {_keyframe_dts(p, ffprobe, n - s.tail_frames) - 0.5 / fps:.6f}\n")
            if s.head_frames or s.tail_frames:
                # duração explícita: o offset da próxima parte não pode depender do outpoint em dts
                f.write(f"duration {(n - s.head_frames - s.tail_frames) / fps:.6f}\n")
            if s.position in jpaths:
                nj = probe(jpaths[s.position], ffprobe).frames
                if nj != tmap[s.position].frames:
                    raise FfmpegFailed(f"transição após a cena {s.position} com {nj} quadros, "
                                       f"esperado {tmap[s.position].frames}")
                total += nj
                f.write(f"file {_q(jpaths[s.position])}\n")
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    try:
        run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-an",
                            "-movflags", "+faststart", "-f", "mp4", tmp])
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    pr = probe(out, ffprobe)
    if pr.frames != total:
        raise FfmpegFailed(f"concat com {pr.frames} quadros, esperado {total}")
    return {"out": out, "probe": _probe_dict(pr)}


def mux(video: str, audio: str, out: str, ffmpeg: str, ffprobe: str) -> dict:
    for p in (video, audio):
        if not os.path.isfile(p):
            raise MissingFile(p)
    pv = probe(video, ffprobe)
    pa = probe_audio(audio, ffprobe)
    frame_ms = 1000 / pv.fps if pv.fps else 1000 / 30
    if abs(pv.duration_ms - pa["duration_ms"]) > frame_ms + FRAME_MS_TOL:
        raise FfmpegFailed(f"duração de vídeo ({pv.duration_ms} ms) e áudio ({pa['duration_ms']} ms) "
                           f"diferem em mais de 1 frame")
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    try:
        run_ffmpeg(ffmpeg, ["-i", video, "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
                            "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", tmp])
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    log(f"mux: vídeo {pv.duration_ms} ms, áudio {pa['duration_ms']} ms")
    return {"out": out, "probe": {**_probe_dict(probe(out, ffprobe)), "audio_codec": pa["codec"],
                                  "audio_duration_ms": pa["duration_ms"]}}


def cmd_concat(a, work_dir: str) -> dict:
    from .cli import _read_json

    return concat_scenes(_read_json(a.input), a.storage_root, a.out, work_dir, a.ffmpeg, a.ffprobe)


def cmd_mux(a, work_dir: str) -> dict:
    return mux(a.video, a.audio, a.out, a.ffmpeg, a.ffprobe)
