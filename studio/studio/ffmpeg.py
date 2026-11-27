"""Execução do ffmpeg com captura de stderr."""

import subprocess
import sys

from .errors import FfmpegFailed


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def run_ffmpeg(ffmpeg: str, args: list[str]) -> None:
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-15:])
        log(tail)
        raise FfmpegFailed(f"ffmpeg saiu {r.returncode}: {tail[-400:]}")
