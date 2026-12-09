"""CLI `studio`.

stdout: sempre uma linha JSON (ok ou erro). stderr: log livre. Códigos: 0 ok, 1 interno,
2 invalid_input, 3 missing_file, 4 ffmpeg_failed, 5 unsupported.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

from .audio import cmd_render_audio
from .concat import cmd_concat, cmd_mux
from .errors import FfmpegFailed, InvalidInput, MissingFile, StudioError
from .ffmpeg import log, run_ffmpeg
from .graph import Ctx, build_scene_graph
from .transition import cmd_render_transition
from .paths import check_keys
from .probe import probe
from .report import build_report
from .quality import encode_args, fps_for, scene_frames
from .schema import ResolvedVideoScene, check_supported, parse_resolved


def _read_json(path: str):
    """`path == "-"` lê o JSON de stdin; stdin vazio ou JSON inválido -> 2."""
    if path == "-":
        raw = sys.stdin.read()
        if not raw.strip():
            raise InvalidInput("stdin vazio (--input -)")
        try:
            return json.loads(raw)
        except ValueError as e:
            raise InvalidInput(f"JSON inválido em stdin: {e}") from e
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise MissingFile(path) from None
    except (ValueError, UnicodeDecodeError) as e:
        raise InvalidInput(f"JSON inválido em {path}: {e}") from e


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _probe_dict(path: str, ffprobe: str) -> dict:
    p = probe(path, ffprobe)
    return {
        "duration_ms": p.duration_ms, "frames": p.frames, "fps": round(p.fps, 3),
        "width": p.width, "height": p.height, "codec": p.codec,
    }


def cmd_validate(a, work_dir: str) -> dict:
    data = _read_json(a.input)
    r = parse_resolved(data, a.kind)
    check_supported(r)
    return {"kind": "video" if isinstance(r, ResolvedVideoScene) else "image"}


def cmd_frame(a, work_dir: str) -> dict:
    if not 0 < a.scale <= 1:
        raise InvalidInput("--scale deve estar em (0, 1]")
    r = parse_resolved(_read_json(a.input))
    check_supported(r)
    check_keys(a.storage_root, r.model_dump(mode="json"))
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ctx = Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe, out_scale=a.scale)
    inputs, fc, maps = build_scene_graph(r, "frame", ctx, a.t_ms)
    args = [x for grp in inputs for x in grp]
    _run_atomic(a.ffmpeg, [*args, "-filter_complex", fc, *maps, "-frames:v", "1", "-c:v", "png", "-f", "image2",
                           "-update", "1"], out)
    return {"out": out, "probe": _probe_dict(out, a.ffprobe)}


def cmd_layout(a, work_dir: str) -> dict:
    r = parse_resolved(_read_json(a.input), a.kind)
    check_supported(r)
    check_keys(a.storage_root, r.model_dump(mode="json"))
    return build_report(r, Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe), a.t_ms)


def _run_atomic(ffmpeg: str, args: list[str], out: str, tmp_ext: str = ".tmp") -> None:
    """Roda o ffmpeg gravando em `out + .tmp`, renomeia no sucesso e apaga o .tmp na falha."""
    tmp = out + tmp_ext
    try:
        run_ffmpeg(ffmpeg, [*args, tmp])
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def cmd_render_scene(a, work_dir: str) -> dict:
    T = a.transition_frames
    if T < 0:
        raise InvalidInput("--transition-frames deve ser >= 0")
    r = parse_resolved(_read_json(a.input))
    if not isinstance(r, ResolvedVideoScene):
        raise InvalidInput("render-scene exige cena de vídeo")
    check_supported(r)
    check_keys(a.storage_root, r.model_dump(mode="json"))
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fps = fps_for(r.output.quality)
    n = scene_frames(r.scene.duration_ms, fps)
    ctx = Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe)
    inputs, fc, maps = build_scene_graph(r, "video", ctx)
    tr = r.settings.transitions
    ni = tr.intro.frames if tr.intro else 0
    no = tr.outro.frames if tr.outro else 0
    if n < ni + no + 1:
        raise InvalidInput(f"cena com {n} quadros < intro+outro+1 ({ni}+{no})")
    if T > 0 and (n < ni + T + 1 or n < T + no + 1):
        raise InvalidInput(f"cena com {n} quadros curta demais para intro/outro ({ni}/{no}) + transição T={T}")
    if T > 0 and n < 2 * T + 1:
        raise InvalidInput(f"cena com {n} quadros < 2T+1 (T={T}): curta demais para as transições")
    kf = "expr:eq(n,0)" + (f"+eq(n,{T})+eq(n,{n - T})" if T > 0 else "")
    args = [x for grp in inputs for x in grp]
    _run_atomic(a.ffmpeg, [*args, "-filter_complex", fc, *maps, "-frames:v", str(n), "-r", str(fps),
                           *encode_args(r.output.quality), "-force_key_frames", kf,
                           "-movflags", "+faststart", "-f", "mp4"], out)
    res = {"out": out, "probe": _probe_dict(out, a.ffprobe)}
    if res["probe"]["frames"] != n:
        raise FfmpegFailed(f"saída com {res['probe']['frames']} quadros, esperado {n}")
    return res


def cmd_map(a, work_dir: str) -> dict:
    """Mapa avulso (sem resolved): `MapSpec` -> mp4, ou PNG com `--t`."""
    from pydantic import ValidationError

    from .geo.spec import MapSpec

    try:
        spec = MapSpec.model_validate(_read_json(a.input))
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        raise InvalidInput(f"mapa inválido: {errs}") from e
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if a.t is not None:
        import cv2

        from .geo.video import render_frame

        cv2.imwrite(out, render_frame(spec, a.storage_root, a.t))
        return {"out": out}
    from .geo.video import render_video

    res = render_video(spec, a.storage_root, out, ffmpeg=a.ffmpeg, crf=a.crf, preset=a.preset)
    return {**res, "probe": _probe_dict(out, a.ffprobe)}


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--work-dir")
    common.add_argument("--keep-work", action="store_true")
    common.add_argument("--ffmpeg", default="ffmpeg")
    common.add_argument("--ffprobe", default="ffprobe")
    p = argparse.ArgumentParser(prog="studio")
    sp = p.add_subparsers(dest="command", required=True)
    v = sp.add_parser("validate", parents=[common])
    v.add_argument("--input", required=True)
    v.add_argument("--kind", choices=["video", "image"])
    f = sp.add_parser("frame", parents=[common])
    f.add_argument("--input", required=True)
    f.add_argument("--storage-root", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--t-ms", type=int)
    f.add_argument("--scale", type=float, default=1.0)
    ly = sp.add_parser("layout", parents=[common])
    ly.add_argument("--input", required=True)
    ly.add_argument("--storage-root", required=True)
    ly.add_argument("--t-ms", type=int)
    ly.add_argument("--kind", choices=["video", "image"])
    rs = sp.add_parser("render-scene", parents=[common])
    rs.add_argument("--input", required=True)
    rs.add_argument("--storage-root", required=True)
    rs.add_argument("--out", required=True)
    rs.add_argument("--transition-frames", type=int, default=0)
    rt = sp.add_parser("render-transition", parents=[common])
    rt.add_argument("--input", required=True)
    rt.add_argument("--storage-root", required=True)
    rt.add_argument("--out", required=True)
    ra = sp.add_parser("render-audio", parents=[common])
    ra.add_argument("--input", required=True)
    ra.add_argument("--storage-root", required=True)
    ra.add_argument("--out", required=True)
    cc = sp.add_parser("concat", parents=[common])
    cc.add_argument("--input", required=True)
    cc.add_argument("--storage-root", required=True)
    cc.add_argument("--out", required=True)
    mp = sp.add_parser("map", parents=[common])
    mp.add_argument("--input", required=True)
    mp.add_argument("--storage-root", required=True)
    mp.add_argument("--out", required=True)
    mp.add_argument("--t", type=float, help="só um quadro (PNG) nesse instante, em segundos")
    mp.add_argument("--crf", type=int, default=18)
    mp.add_argument("--preset", default="veryfast")
    mx = sp.add_parser("mux", parents=[common])
    mx.add_argument("--video", required=True)
    mx.add_argument("--audio", required=True)
    mx.add_argument("--out", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    command = (argv if argv is not None else sys.argv[1:])[:1]
    try:
        a = parser.parse_args(argv)
    except SystemExit as e:  # argparse sai com 2 em uso inválido
        if e.code in (0, None):
            return 0
        _emit({"ok": False, "command": command[0] if command else None, "code": 2,
               "error": "invalid_input", "message": "argumentos inválidos (ver stderr)"})
        return 2
    t0 = time.monotonic()
    own_tmp = a.work_dir is None
    work_dir = tempfile.mkdtemp(prefix="studio-") if own_tmp else os.path.abspath(a.work_dir)
    os.makedirs(work_dir, exist_ok=True)
    try:
        res = {"validate": cmd_validate, "frame": cmd_frame, "layout": cmd_layout,
               "render-scene": cmd_render_scene,
               "render-transition": cmd_render_transition, "render-audio": cmd_render_audio, "concat": cmd_concat, "mux": cmd_mux,
               "map": cmd_map}[a.command](a, work_dir)
        _emit({"ok": True, "command": a.command, **res, "elapsed_ms": round((time.monotonic() - t0) * 1000)})
        return 0
    except StudioError as e:
        log(f"{e.error}: {e.message}")
        _emit({"ok": False, "command": a.command, "code": e.code, "error": e.error, "message": e.message})
        return e.code
    except Exception as e:  # bug do studio
        log(f"internal: {type(e).__name__}: {e}")
        _emit({"ok": False, "command": a.command, "code": 1, "error": "internal",
               "message": f"{type(e).__name__}: {e}"})
        return 1
    finally:
        if own_tmp and not a.keep_work:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
