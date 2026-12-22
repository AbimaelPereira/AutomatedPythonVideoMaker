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
from .graph import Ctx, build_frame_graphs, build_scene_graph, frame_t_ms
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


def _still_probe(path: str) -> dict:
    """Mesmo dict que `_probe_dict` daria para PNG de `frame`, sem subprocess (ffprobe custa ~130 ms por
    saída). fps 25.0 é o padrão do demuxer image2 do ffmpeg (o que o ffprobe reporta para esses PNG)."""
    from PIL import Image

    with Image.open(path) as im:
        w, h = im.size
    return {"duration_ms": 0, "frames": 1, "fps": 25.0, "width": w, "height": h, "codec": "png"}


def cmd_validate(a, work_dir: str, scratch: str) -> dict:
    data = _read_json(a.input)
    r = parse_resolved(data, a.kind)
    check_supported(r)
    return {"kind": "video" if isinstance(r, ResolvedVideoScene) else "image"}


def _frame_times(outs: list[str], ts: list[int]) -> list[int | None]:
    """`--out` e `--t-ms` repetíveis em igual quantidade; sem `--t-ms` vale só um `--out` (meio da cena)."""
    if not ts:
        if len(outs) != 1:
            raise InvalidInput("--out repetido exige --t-ms repetido (mesma quantidade)")
        return [None]
    if len(ts) != len(outs):
        raise InvalidInput(f"{len(outs)} --out e {len(ts)} --t-ms: quantidades devem ser iguais")
    return list(ts)


def cmd_frame(a, work_dir: str, scratch: str) -> dict:
    if not 0 < a.scale <= 1:
        raise InvalidInput("--scale deve estar em (0, 1]")
    times = _frame_times(a.out, a.t_ms or [])
    r = parse_resolved(_read_json(a.input))
    check_supported(r)
    check_keys(a.storage_root, r.model_dump(mode="json"))
    outs = [os.path.abspath(o) for o in a.out]
    for o in outs:
        os.makedirs(os.path.dirname(o), exist_ok=True)
    ctx = Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe, out_scale=a.scale, scratch=scratch)
    inputs, fc, labels = build_frame_graphs(r, ctx, times)
    args = [x for grp in inputs for x in grp]
    _run_atomic_multi(a.ffmpeg, [*args, "-filter_complex", fc], labels, outs)
    frames = [{"out": o, "t_ms": frame_t_ms(r, t), "probe": _still_probe(o)} for o, t in zip(outs, times)]
    return {"out": outs[0], "probe": frames[0]["probe"], "frames": frames}


def cmd_layout(a, work_dir: str, scratch: str) -> dict:
    r = parse_resolved(_read_json(a.input), a.kind)
    check_supported(r)
    check_keys(a.storage_root, r.model_dump(mode="json"))
    return build_report(r, Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe), a.t_ms)


def _run_atomic_multi(ffmpeg: str, args: list[str], labels: list[str], outs: list[str]) -> None:
    """Um processo ffmpeg, uma saída PNG por rótulo `[label]`. Cada saída vai para `<out>.tmp.<pid>` e
    troca por `out` só no sucesso; em falha nenhum `out` é tocado e os temporários somem."""
    tmps = [f"{o}.tmp.{os.getpid()}" for o in outs]
    try:
        cmd = list(args)
        for lab, tmp in zip(labels, tmps):
            cmd += ["-map", f"[{lab}]", "-frames:v", "1", "-c:v", "png", "-f", "image2", "-update", "1", tmp]
        run_ffmpeg(ffmpeg, cmd)
        for tmp, o in zip(tmps, outs):
            os.replace(tmp, o)
    finally:
        for tmp in tmps:
            if os.path.exists(tmp):
                os.remove(tmp)


def _run_atomic(ffmpeg: str, args: list[str], out: str, tmp_ext: str = ".tmp") -> None:
    """Roda o ffmpeg gravando em `out + .tmp`, renomeia no sucesso e apaga o .tmp na falha."""
    tmp = out + tmp_ext
    try:
        run_ffmpeg(ffmpeg, [*args, tmp])
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def cmd_render_scene(a, work_dir: str, scratch: str) -> dict:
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
    ctx = Ctx(a.storage_root, work_dir, a.ffmpeg, a.ffprobe, scratch=scratch)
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
    f.add_argument("--out", required=True, action="append")
    f.add_argument("--t-ms", type=int, action="append")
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
    # caches com nome por hash ficam em work_dir (persistente); o resto vai para um scratch desta chamada
    scratch = tempfile.mkdtemp(dir=work_dir, prefix="call-")
    try:
        res = {"validate": cmd_validate, "frame": cmd_frame, "layout": cmd_layout,
               "render-scene": cmd_render_scene,
               "render-transition": cmd_render_transition, "render-audio": cmd_render_audio, "concat": cmd_concat, "mux": cmd_mux}[a.command](a, work_dir, scratch)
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
        if not a.keep_work:
            shutil.rmtree(scratch, ignore_errors=True)
            if own_tmp:
                shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
