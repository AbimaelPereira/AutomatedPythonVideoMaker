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


if __name__ == "__main__":
    sys.exit(main())
