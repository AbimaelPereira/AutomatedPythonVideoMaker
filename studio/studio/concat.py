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


class ConcatSpec(_S):
    version: Literal[1] = 1
    overlap_frames: int = Field(0, ge=0)
    scenes: list[ConcatScene] = Field(min_length=1)


def parse_concat(data) -> ConcatSpec:
    if not isinstance(data, dict):
        raise InvalidInput("concat.json deve ser um objeto JSON")
    try:
        spec = ConcatSpec.model_validate(data)
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        raise InvalidInput(f"concat inválido: {errs}") from e
    if spec.overlap_frames > 0:
        raise Unsupported("overlap_frames > 0 (V2)")
    if len({s.position for s in spec.scenes}) != len(spec.scenes):
        raise InvalidInput("positions duplicadas no concat")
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


def concat_scenes(data: dict, root: str, out: str, work_dir: str, ffmpeg: str, ffprobe: str) -> dict:
    spec = parse_concat(data)
    scenes = sorted(spec.scenes, key=lambda s: s.position)
    paths = []
    for s in scenes:
        p = resolve_key(root, s.key)
        if not os.path.isfile(p):
            raise MissingFile(s.key)
        paths.append(p)
    sigs = [_video_signature(p, ffprobe) for p in paths]
    for s, sig in zip(scenes[1:], sigs[1:]):
        if sig != sigs[0]:
            diff = {k: (sigs[0][k], sig[k]) for k in sig if sig[k] != sigs[0][k]}
            raise InvalidInput(f"cena {s.position} incompatível com a cena {scenes[0].position}: {diff}")
    total = sum(probe(p, ffprobe).frames for p in paths)

    lst = os.path.join(work_dir, "concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in paths:
            f.write("file '" + p.replace("'", "'\\''") + "'\n")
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
