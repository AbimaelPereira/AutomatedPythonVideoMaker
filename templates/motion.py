"""Inspeção de animação. Uso: uv run --project studio python templates/motion.py <id> [id2 ...]

Um id: renderiza o vídeo de verdade e grava em templates/out/<id>/:
  <nome>.mp4        vídeo (<nome> = tema, ou tema_variante[_Ss] fora do padrão)
  strip_<nome>.png  quadros em ordem (tempo em cima de cada um)
Imprime a direção do designer, a curva de movimento (quanto muda a cada 0,1 s), erros e alertas.
  --variant typical|min|max|long_word|caps   conteúdo (também only_required, img_light, img_dark)
  --duration S                               duração da cena (a narração de exemplo acompanha)
  --times 0,0.5,2                            instantes da tira
  --matrix                                   texto max em 3 s e 12 s (outra com --variant) e resumo

Dois ou mais ids: prévia em sequência (sem áudio) com a transição escolhida, em templates/out/reel/<ids>/.
  --transition fade|none|whip_left|...  --transition-duration 0.4  --flash 0..2
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parent))
import movement  # noqa: E402
import tpl  # noqa: E402

FPS = 10
SMALL = (135, 240)
MATRIX_DURATIONS = (3.0, 12.0)
MATRIX_VARIANT = "max"  # pior caso de texto; outra com --variant
STILL_S = 4.0


def frames(mp4: Path, size: tuple[int, int], vf: str) -> list[Image.Image]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vf", f"{vf},scale={size[0]}:{size[1]}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    n = size[0] * size[1] * 3
    return [Image.frombytes("RGB", size, raw[i:i + n]) for i in range(0, len(raw), n)]


def diff(a: Image.Image, b: Image.Image) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def sample_times(dur: float) -> list[float]:
    """Entrada densa + sustentação proporcional + último quadro, para qualquer duração."""
    early = [0, 0.1, 0.2, 0.3, 0.45, 0.6, 0.85, 1.1, 1.5]
    later = [2.0] + [dur * f for f in (0.35, 0.5, 0.65, 0.8)]
    out: list[float] = []
    for s in sorted(early + later) + [dur - 0.05]:
        if 0 <= s <= dur - 0.05 + 1e-9 and (not out or s - out[-1] >= 0.099):
            out.append(round(s, 2))
    return out


def strip(big: list[Image.Image], rows: list[list[float]], out: Path) -> None:
    """Quadros a 30 fps (270x480) nos instantes pedidos; cada lista de `rows` começa uma linha."""
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 282 + 12, len(rows) * 510 + 12), (60, 60, 60))
    d = ImageDraw.Draw(sheet)
    for j, row in enumerate(rows):
        for i, s in enumerate(row):
            x, y = 12 + i * 282, 12 + j * 510
            d.text((x, y), f"{s:.2f}s", fill=(255, 255, 255), font=ImageFont.load_default())
            sheet.paste(big[min(len(big) - 1, max(0, round(s * 30)))], (x, y + 16))
    sheet.save(out)


def motion_curve(mp4: Path, subtitle: dict | None) -> list[float]:
    """Mudança a cada 0,1 s, sem contar a faixa da legenda (que troca sozinha)."""
    seq = frames(mp4, SMALL, f"fps={FPS}")
    if subtitle:
        r = subtitle["rect"]
        k = SMALL[0] / 1080
        for f in seq:
            ImageDraw.Draw(f).rectangle((0, int(r["y"] * k) - 2, SMALL[0], int((r["y"] + r["h"]) * k) + 2), fill=0)
    return [diff(p, q) for p, q in zip(seq, seq[1:])]


def late_anchors(t: dict, dur: float) -> list[str]:
    """`at`/`start` fixo além da cena: o studio/API cortam em D e o movimento some."""
    out = []
    for el in t["elements"]:
        m = el.get("motion")
        actions = m if isinstance(m, list) else (m or {}).get("actions", [])
        times = [a.get("at") for a in actions] + [el.get(k) for k in ("start", "reveal_start", "count_start")]
        late = [x for x in times if isinstance(x, (int, float)) and x >= dur]
        if late:
            out.append(f"{el['id']}: tempo fixo {max(late)}s além da cena de {dur:g}s")
    return out


def curve_warnings(move: list[float], mp4: Path) -> list[tuple[str, str]]:
    """(mensagem, detalhe): os números ficam no detalhe para o resumo da matriz agrupar."""
    warns = []
    moving = [i for i, v in enumerate(move) if v > 0.15]
    if not moving:
        warns.append(("nada se move", ""))
    else:
        if moving[0] / FPS > 0.4:
            warns.append(("começa parado", f"até {moving[0] / FPS:.1f}s"))
        edges = [-1] + moving + [len(move)]
        gap, at = max((b - a - 1, a + 1) for a, b in zip(edges, edges[1:]))
        if gap / FPS >= STILL_S:
            warns.append((f"parado por {STILL_S:g}s ou mais seguidos", f"{gap / FPS:.1f}s a partir de {at / FPS:.1f}s"))
        elif len(moving) < 0.15 * len(move):
            warns.append(("parado na maior parte do vídeo", ""))
    first = frames(mp4, SMALL, f"fps={FPS}")
    if diff(first[0], first[-1]) > 4 and max(ImageStat.Stat(first[0]).stddev) < 4:
        warns.append(("quadro 0 é liso (sem nada para prender o olho)", ""))
    jumps = [i / FPS for i, v in enumerate(move) if i > 15 and v > 12]
    if jumps:
        warns.append(("salto brusco depois de 1,5s", f"em {jumps}"))
    return warns


def inspect(tid: str, theme: str, variant: str, duration: float | None, times: list[float] | None) -> dict:
    """Renderiza uma combinação: {mp4, strip, move, errors, warnings} (mensagens como (texto, detalhe))."""
    sb = tpl.Sandbox()
    try:
        t, resolved, meta = tpl.video_scene(sb, tid, theme, variant, duration)
        report = tpl.studio(sb, resolved, "layout")
        errs, warns = movement.collisions(resolved, report, meta)
        if variant == "caps":
            errs, warns = {}, warns | errs
        stem = tpl.output_stem(theme, variant, duration)
        mp4 = (tpl.OUT / tid / f"{stem}.mp4").resolve()
        mp4.parent.mkdir(parents=True, exist_ok=True)
        tpl.studio(sb, resolved, "render-scene", "--out", str(mp4))
        settle = movement.settle_times(resolved, report, meta)
    finally:
        sb.close()
    dur = resolved["scene"]["duration_ms"] / 1000
    png = mp4.with_name(f"strip_{stem}.png")
    ts = times or sample_times(dur)
    strip(frames(mp4, (270, 480), "fps=30"), [ts[i:i + 6] for i in range(0, len(ts), 6)], png)
    move = motion_curve(mp4, report.get("subtitle"))
    notes = curve_warnings(move, mp4) + [(w, "") for w in late_anchors(t, dur)]
    notes += [(f"{i}: ainda entrando perto do fim (menos de 1s para ler)", f"termina em {s:.1f}s de {dur:g}s")
              for i, s in settle.items() if s > dur - 1 + 1e-6]
    return {"mp4": mp4, "strip": png, "move": move, "errors": list(errs.items()),
            "warnings": list(warns.items()) + notes}


def line(msg: tuple[str, str]) -> str:
    return msg[0] + (f" ({msg[1]})" if msg[1] else "")


def run_single(a) -> int:
    t = tpl.load_template(a.ids[0])
    if t.get("direction"):
        print("direção:", json.dumps(t["direction"], ensure_ascii=False))
    times = [float(x) for x in a.times.split(",")] if a.times else None
    r = inspect(a.ids[0], a.theme, a.variant or "typical", a.duration, times)
    print(r["strip"])
    print(r["mp4"])
    print("movimento por 0,1 s:", " ".join(f"{v:.1f}" for v in r["move"]))
    for m in r["errors"]:
        print("erro  ", line(m))
    for m in r["warnings"]:
        print("alerta", line(m))
    return 1 if r["errors"] else 0


def run_matrix(a) -> int:
    names = [a.variant or MATRIX_VARIANT]
    videos: list[Path] = []
    durations = [a.duration] if a.duration else list(MATRIX_DURATIONS)
    summary: dict[tuple[str, str], list[str]] = {}
    total = 0
    for theme in a.theme.split(","):
        for dur in durations:
            for v in names:
                where = f"{theme}/{v}/{dur:g}s"
                total += 1
                try:
                    r = inspect(a.ids[0], theme, v, dur, None)
                except tpl.TemplateError as ex:
                    level = "alerta" if v == "caps" else "erro"
                    summary.setdefault((level, str(ex)), []).append(where)
                    print(f"falhou {where}")
                    continue
                videos.append(r["mp4"])
                print(f"ok     {where}  {len(r['errors'])} erros, {len(r['warnings'])} alertas  {r['strip']}")
                for level, msgs in (("erro", r["errors"]), ("alerta", r["warnings"])):
                    for msg, detail in msgs:
                        summary.setdefault((level, msg), []).append(where + (f", {detail}" if detail else ""))
    errors = sum(1 for level, _ in summary if level == "erro")
    print(f"resumo: {total} combinações, {errors} erros, {len(summary) - errors} alertas distintos")
    for (level, msg), where in sorted(summary.items(), key=lambda x: x[0][0] != "erro"):
        print(f"  {level:6} {msg}  [{len(where)}x, ex.: {where[0]}]")
    if not errors:  # vídeos de teste só ficam quando há erro para investigar; as tiras ficam
        for mp4 in videos:
            mp4.unlink(missing_ok=True)
    return 1 if errors else 0


def run_reel(a) -> int:
    """render-scene (--transition-frames) -> render-transition -> concat, tudo pela CLI do studio."""
    T = 0 if a.transition == "none" else round(a.transition_duration * 30)
    if a.transition != "none" and T < 1:
        raise tpl.TemplateError("--transition-duration curta demais (use --transition none para corte seco)")
    variant = a.variant or "typical"
    stem = tpl.output_stem(a.theme, variant, a.duration) + f"_{a.transition}"
    if T:
        stem += f"_{T}q" + (f"_flash{a.flash}" if a.flash else "")
    folder = (tpl.OUT / "reel" / "+".join(a.ids)).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    mp4 = folder / f"{stem}.mp4"
    sb = tpl.Sandbox()
    try:
        work = sb.root / "render"
        work.mkdir()
        scenes, joins, lengths = [], [], []
        for i, tid in enumerate(a.ids, 1):
            _, resolved, _ = tpl.video_scene(sb, tid, a.theme, variant, a.duration)
            last = i == len(a.ids)
            resolved["scene"]["position"] = i
            resolved["settings"]["transitions"] = {"type": a.transition if T else "fade", "frames": T,
                                                   "out_frames": 0 if last else T, "flash_frames": a.flash}
            res = tpl.studio(sb, resolved, "render-scene", "--out", str(work / f"s{i}.mp4"),
                             "--transition-frames", str(T))
            lengths.append(res["probe"]["frames"])
            scenes.append({"position": i, "key": f"render/s{i}.mp4", "head_frames": T if i > 1 else 0,
                           "tail_frames": 0 if last else T})
        for i in range(1, len(a.ids)) if T else []:
            spec = {"version": 1, "type": a.transition, "frames": T, "flash_frames": a.flash, "quality": "low",
                    "a": {"position": i, "key": f"render/s{i}.mp4"},
                    "b": {"position": i + 1, "key": f"render/s{i + 1}.mp4"}}
            tpl.studio(sb, spec, "render-transition", "--out", str(work / f"t{i}.mp4"))
            joins.append({"after_position": i, "key": f"render/t{i}.mp4", "frames": T})
        done = tpl.studio(sb, {"version": 2, "scenes": scenes, "transitions": joins}, "concat", "--out", str(mp4))
    finally:
        sb.close()
    rows, start = [], 0
    for i, n in enumerate(lengths[:-1]):
        start += n - T  # início da emenda i na linha do tempo final
        s, d = start / 30, T / 30
        if T:
            rows.append([max(0, s - 0.5), s - 1 / 30, s + d * 0.25, s + d * 0.5, s + d * 0.75, s + d, s + d + 0.3,
                         s + d + 1.0])
        else:
            rows.append([max(0, s - 0.5), s - 0.2, s - 1 / 30, s, s + 0.1, s + 0.3, s + 0.6, s + 1.0])
    total = done["probe"]["frames"] / 30
    rows = [[0, total * 0.25, total * 0.5, total * 0.75, total - 0.05]] + rows
    png = folder / f"strip_{stem}.png"
    strip(frames(mp4, (270, 480), "fps=30"), rows, png)
    print(png)
    print(mp4)
    print(f"{len(a.ids)} cenas, {done['probe']['frames']} quadros ({total:.2f}s), transição {a.transition} de {T} quadros")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--theme", default="default")
    ap.add_argument("--variant")
    ap.add_argument("--duration", type=float, help="segundos")
    ap.add_argument("--times", help="segundos separados por vírgula")
    ap.add_argument("--matrix", action="store_true")
    ap.add_argument("--transition", default="fade")
    ap.add_argument("--transition-duration", type=float, default=0.4)
    ap.add_argument("--flash", type=int, default=0, choices=(0, 1, 2))
    a = ap.parse_args()
    try:
        if len(a.ids) > 1:
            if a.matrix or a.times:
                raise tpl.TemplateError("--matrix/--times valem para um id só")
            return run_reel(a)
        return run_matrix(a) if a.matrix else run_single(a)
    except tpl.TemplateError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
