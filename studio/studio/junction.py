"""`studio render-junction`: reencoda só a emenda entre duas cenas (contrato studio-junctions 3.4).

Entrada: `junction.json` + os `output.mp4` das cenas. Saída: exatamente T quadros, mesma assinatura
de vídeo das cenas (senão 4). Mistura os últimos T quadros de A com os primeiros T de B (xfade).
"""

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .concat import _video_signature
from .errors import FfmpegFailed, InvalidInput, MissingFile
from .ffmpeg import run_ffmpeg
from .fx import junction as fxj
from .paths import resolve_key
from .probe import probe
from .quality import QUALITY, encode_args


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JunctionScene(_S):
    position: int = Field(ge=1)
    key: str = Field(min_length=1)


class JunctionSpec(_S):
    version: Literal[1] = 1
    type: str
    frames: int = Field(gt=0)
    quality: Literal["low", "medium", "high"]
    a: JunctionScene
    b: JunctionScene


def parse_junction(data) -> JunctionSpec:
    if not isinstance(data, dict):
        raise InvalidInput("junction.json deve ser um objeto JSON")
    try:
        return JunctionSpec.model_validate(data)
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        raise InvalidInput(f"junction inválido: {errs}") from e


def build_junction_graph(spec: JunctionSpec, n_a: int, fps: int) -> str:
    T = spec.frames
    chains = [
        f"[0:v]trim=start_frame={n_a - T},setpts=PTS-STARTPTS,fps={fps},setsar=1,format=yuv420p[a]",
        f"[1:v]trim=end_frame={T},setpts=PTS-STARTPTS,fps={fps},setsar=1,format=yuv420p[b]",
        *fxj.apply(spec.type, T, fps),
        "[j]format=yuv420p[vout]",
    ]
    return ";".join(chains)


def render_junction(data: dict, root: str, out: str, ffmpeg: str, ffprobe: str) -> dict:
    spec = parse_junction(data)
    fxj.check(spec.type)
    T = spec.frames
    paths = []
    for s in (spec.a, spec.b):
        p = resolve_key(root, s.key)
        if not os.path.isfile(p):
            raise MissingFile(s.key)
        paths.append(p)
    pa, pb = probe(paths[0], ffprobe), probe(paths[1], ffprobe)
    for name, pr in (("a", pa), ("b", pb)):
        if pr.frames < 2 * T + 1:
            raise InvalidInput(f"cena {name} com {pr.frames} quadros < 2T+1 (T={T})")
    sig_a, sig_b = _video_signature(paths[0], ffprobe), _video_signature(paths[1], ffprobe)
    if sig_a != sig_b:
        raise InvalidInput("cenas da emenda com assinaturas de vídeo diferentes")
    fps = QUALITY[spec.quality]["fps"]
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    try:
        run_ffmpeg(ffmpeg, ["-i", paths[0], "-i", paths[1], "-filter_complex",
                            build_junction_graph(spec, pa.frames, fps), "-map", "[vout]",
                            "-frames:v", str(T), "-r", str(fps), *encode_args(spec.quality),
                            "-force_key_frames", "expr:eq(n,0)", "-movflags", "+faststart", "-f", "mp4", tmp])
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    pr = probe(out, ffprobe)
    if pr.frames != T:
        raise FfmpegFailed(f"emenda com {pr.frames} quadros, esperado {T}")
    sig_o = _video_signature(out, ffprobe)
    if sig_o != sig_a:
        os.remove(out)
        diff = {k: (sig_a[k], sig_o[k]) for k in sig_o if sig_o[k] != sig_a[k]}
        raise FfmpegFailed(f"assinatura da emenda difere das cenas: {diff}")
    return {"out": out, "probe": {"duration_ms": pr.duration_ms, "frames": pr.frames, "fps": round(pr.fps, 3),
                                  "width": pr.width, "height": pr.height, "codec": pr.codec}}


def cmd_render_junction(a, work_dir: str) -> dict:
    from .cli import _read_json

    return render_junction(_read_json(a.input), a.storage_root, a.out, a.ffmpeg, a.ffprobe)
