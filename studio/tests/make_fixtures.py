"""Gera as fixtures binárias pequenas de tests/fixtures (rodar uma vez; resultado versionado).

A fonte (assets/fonts/Inter/Inter-700.ttf) é cópia de storage/assets/fonts/Inter (marca `default`).
"""

import json
import os
import subprocess
import sys
import wave

from PIL import Image, ImageDraw

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def p(*a):
    path = os.path.join(FX, *a)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def main():
    img = Image.new("RGB", (360, 640))
    px = img.load()
    for y in range(640):
        for x in range(360):
            px[x, y] = (30 + x // 3, 60 + y // 8, 140 - y // 8)
    img.save(p("assets", "images", "bg.jpg"), quality=80)

    el = Image.new("RGBA", (200, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(el)
    d.ellipse((4, 4, 195, 115), fill=(220, 40, 40, 255), outline=(255, 255, 255, 140), width=6)
    d.rectangle((70, 45, 130, 75), fill=(255, 220, 0, 255))
    el.save(p("assets", "images", "logo.png"), optimize=True)

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc2=s=320x568:r=30:d=2", "-c:v", "libx264", "-crf", "30", "-pix_fmt", "yuv420p",
         "-g", "30", p("assets", "videos", "clip.mp4")], check=True)

    with wave.open(p("contents", "u1", "scenes", "01", "narration.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000 * 3)
    words = "Isto é um teste de legenda com várias palavras para quebrar linhas.".split()
    ts = [{"word": x, "start_ms": 200 + i * 220, "end_ms": 200 + i * 220 + 200} for i, x in enumerate(words)]
    with open(p("contents", "u1", "scenes", "01", "narration.json"), "w") as f:
        json.dump(ts, f)


def audio():
    """Músicas 4 s (tons), SFX 0,3 s (rajada de ruído) em wav 8 kHz mono."""
    import math
    import random

    def wr(path, samples):
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"".join(int(max(-1, min(1, x)) * 32767).to_bytes(2, "little", signed=True)
                                   for x in samples))

    for name, f in (("a", 220.0), ("b", 330.0)):
        wr(p("assets", "music", f"{name}.wav"),
           [0.5 * math.sin(2 * math.pi * f * i / 8000) for i in range(8000 * 4)])
    rnd = random.Random(7)
    wr(p("assets", "sfx", "hit.wav"), [0.8 * (rnd.random() * 2 - 1) for _ in range(int(8000 * 0.3))])


# ---- V2 (elementos video/directory)
def v2():
    """anim_alpha.mov (1 s, 160x160, PNG+alfa: disco) e clip2.mp4 (1 s, opaco, padrão distinto (testsrc, com movimento) do clip.mp4)."""
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=160x160:r=30:d=1",
         "-vf", "format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lt(hypot(X-80,Y-80),70),255,0)'",
         "-c:v", "png", "-pix_fmt", "rgba", p("assets", "videos", "anim_alpha.mov")], check=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x568:r=30:d=1",
         "-c:v", "libx264", "-crf", "30", "-pix_fmt", "yuv420p", "-g", "30",
         p("assets", "videos", "clip2.mp4")], check=True)


if __name__ == "__main__":
    if "--v2" in sys.argv:
        sys.exit(v2())
    sys.exit(audio() if "--audio" in sys.argv else main())
