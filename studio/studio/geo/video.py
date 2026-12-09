"""Renderiza um `MapSpec` em mp4: quadros numpy (2 threads; OpenCV/numpy liberam o GIL) -> stdin do ffmpeg."""

import os
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from ..errors import FfmpegFailed
from ..ffmpeg import log
from ..paths import resolve_key
from .globe import GlobeRenderer
from .pack import load_pack
from .spec import MapSpec


def make_renderer(spec: MapSpec, storage_root: str) -> GlobeRenderer:
    pack = load_pack(resolve_key(storage_root, spec.pack))
    font = resolve_key(storage_root, spec.style.font) if spec.style.font else None
    return GlobeRenderer(spec, pack, font)


def render_frame(spec: MapSpec, storage_root: str, t: float):
    return make_renderer(spec, storage_root).frame(t)


def render_video(spec: MapSpec, storage_root: str, out: str, ffmpeg: str = "ffmpeg",
                 crf: int = 18, preset: str = "veryfast", workers: int | None = None) -> dict:
    r = make_renderer(spec, storage_root)
    n = max(1, round(spec.duration * spec.fps))
    tmp = out + ".tmp.mp4"
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{spec.width}x{spec.height}", "-r", str(spec.fps),
           "-i", "-", "-frames:v", str(n), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp]
    log("$ " + " ".join(cmd))
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    workers = workers or min(4, os.cpu_count() or 2)
    try:
        with ThreadPoolExecutor(workers) as ex:
            q: deque = deque()
            for i in range(n):
                q.append(ex.submit(r.frame, i / spec.fps))
                if len(q) >= workers * 2:
                    proc.stdin.write(q.popleft().result().tobytes())
            while q:
                proc.stdin.write(q.popleft().result().tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise FfmpegFailed(f"ffmpeg saiu {proc.returncode}: {err[-400:]}")
        os.replace(tmp, out)
    except BrokenPipeError:
        err = proc.stderr.read().decode(errors="replace")
        raise FfmpegFailed(f"ffmpeg fechou a entrada: {err[-400:]}") from None
    finally:
        if proc.poll() is None:
            proc.kill()
        if os.path.exists(tmp):
            os.remove(tmp)
    dt = time.monotonic() - t0
    return {"out": out, "frames": n, "render_s": round(dt, 2), "fps_render": round(n / dt, 1)}
