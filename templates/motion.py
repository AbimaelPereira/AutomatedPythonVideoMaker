"""Inspeção de animação. Uso: uv run --project studio python templates/motion.py <id> [--theme T] [--times 0,0.5,2]

Renderiza o vídeo de verdade e grava em templates/out/<id>/:
  <tema>.mp4        vídeo
  strip_<tema>.png  quadros em ordem (tempo em cima de cada um)
Imprime a curva de movimento (quanto muda a cada 0,1 s) e alertas.
"""

import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tpl  # noqa: E402

FPS = 10
SMALL = (135, 240)


def frames(mp4: Path, size: tuple[int, int], vf: str) -> list[Image.Image]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vf", f"{vf},scale={size[0]}:{size[1]}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    n = size[0] * size[1] * 3
    return [Image.frombytes("RGB", size, raw[i:i + n]) for i in range(0, len(raw), n)]


def diff(a: Image.Image, b: Image.Image) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--theme", default="default")
    ap.add_argument("--times", help="segundos separados por vírgula")
    a = ap.parse_args()
    try:
        t = tpl.load_template(a.id)
        mp4 = tpl.video(a.id, a.theme)
    except tpl.TemplateError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    dur = t.get("duration_ms", 6000) / 1000
    times = [float(x) for x in a.times.split(",")] if a.times else \
        sorted([0, 0.1, 0.2, 0.3, 0.45, 0.6, 0.85, 1.1, 1.5, 2.0, dur * 0.6, dur - 0.05])
    seq = frames(mp4, SMALL, f"fps={FPS}")
    big = frames(mp4, (270, 480), "fps=30")
    cols = 6
    rows = (len(times) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 282 + 12, rows * 510 + 12), (60, 60, 60))
    d = ImageDraw.Draw(sheet)
    for i, s in enumerate(times):
        x, y = 12 + (i % cols) * 282, 12 + (i // cols) * 510
        d.text((x, y), f"{s:.2f}s", fill=(255, 255, 255), font=ImageFont.load_default())
        sheet.paste(big[min(len(big) - 1, max(0, round(s * 30)))], (x, y + 16))
    out = mp4.with_name(f"strip_{a.theme}.png")
    sheet.save(out)

    move = [diff(p, q) for p, q in zip(seq, seq[1:])]
    moving = [i for i, v in enumerate(move) if v > 0.15]
    print(out)
    print(mp4)
    print("movimento por 0,1 s:", " ".join(f"{v:.1f}" for v in move))
    warns = []
    if not moving:
        warns.append("nada se move")
    else:
        if moving[0] / FPS > 0.4:
            warns.append(f"começa parado até {moving[0] / FPS:.1f}s")
        if len(moving) < 0.15 * len(move):
            warns.append("parado na maior parte do vídeo")
    if diff(seq[0], seq[-1]) > 4 and max(ImageStat.Stat(seq[0]).stddev) < 4:
        warns.append("quadro 0 é liso (sem nada para prender o olho)")
    jumps = [i / FPS for i, v in enumerate(move) if i > 15 and v > 12]
    if jumps:
        warns.append(f"salto brusco depois de 1,5s em {jumps}")
    for w in warns:
        print("alerta", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
