"""Legenda .ass (libass): frases, estilos classic/karaoke, fonte e calibração de tamanho."""

import json
import os
import re
import struct
import tempfile

from .atomic import touch, write_atomic
from .errors import InvalidInput, Unsupported
from .ffmpeg import log, run_ffmpeg
from .layout import SubtitleBox
from .schema import RSubtitle, Word

# ---------------------------------------------------------------- cor

_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def parse_color(c: str) -> tuple[int, int, int, int]:
    """'#RGB' | '#RRGGBB' | '#RRGGBBAA' -> (r, g, b, a) com a=255 opaco."""
    m = _HEX.match(c.strip())
    if not m:
        raise InvalidInput(f"cor inválida: {c!r} (esperado #RRGGBB[AA])")
    h = m.group(1)
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = int(h[6:8], 16) if len(h) == 8 else 255
    return r, g, b, a


def ass_color(c: str) -> str:
    """&HAABBGGRR (alpha ASS: 00 opaco)."""
    r, g, b, a = parse_color(c)
    return f"&H{255 - a:02X}{b:02X}{g:02X}{r:02X}"


def ass_inline_color(c: str) -> str:
    r, g, b, _ = parse_color(c)
    return f"&H{b:02X}{g:02X}{r:02X}&"


# ---------------------------------------------------------------- fonte


def _name_records(path: str) -> dict[int, str]:
    out: dict[int, str] = {}
    try:
        with open(path, "rb") as f:
            data = f.read()
        num = struct.unpack(">H", data[4:6])[0]
        off = None
        for i in range(num):
            rec = 12 + i * 16
            if data[rec:rec + 4] == b"name":
                off = struct.unpack(">I", data[rec + 8:rec + 12])[0]
                break
        if off is None:
            return {}
        count, soff = struct.unpack(">HH", data[off + 2:off + 6])
        base = off + soff
        for i in range(count):
            rec = off + 6 + i * 12
            plat, enc, _lang, nid, length, o = struct.unpack(">HHHHHH", data[rec:rec + 12])
            raw = data[base + o:base + o + length]
            try:
                val = raw.decode("utf-16-be") if plat == 3 or enc == 1 else raw.decode("latin-1")
            except UnicodeDecodeError:
                continue
            val = val.strip()
            if val and nid not in out:
                out[nid] = val
    except (OSError, struct.error):
        return {}
    return out


def font_family(path: str) -> str:
    """Família legada (nameID 1, inclui o peso: 'Inter SemiBold'), não a tipográfica (16)."""
    rec = _name_records(path)
    name = rec.get(1) or rec.get(16)
    if not name:
        raise InvalidInput(f"fonte ilegível (sem nome de família): {os.path.basename(path)}")
    return name


_PROBE_TEXT = "HAMBURGEFONTS"
_mem_cache: dict[str, float] = {}


def calibrate_scale(font_path: str, work_dir: str, ffmpeg: str = "ffmpeg", italic: bool = False,
                    scratch: str | None = None) -> float:
    """Fator que casa `font_size` (px, medido com PIL) com a altura real do libass.

    Mede a largura da tinta de um texto-sonda a 100 px em PIL e em libass; fator = PIL/ASS.
    `font_path` é o arquivo efetivo (já é a variante itálica quando `italic`).
    Cache em memória + `{work_dir}/font_scale.json`. Falha de medição -> 1.0.
    """
    from PIL import Image, ImageFont

    key = os.path.abspath(font_path) + ("#italic" if italic else "")
    cache_file = os.path.join(work_dir, "font_scale.json")
    if key in _mem_cache:
        if not os.path.isfile(cache_file):
            _store(cache_file, {key: _mem_cache[key]})
        else:
            touch(cache_file)
        return _mem_cache[key]
    disk: dict[str, float] = {}
    if os.path.isfile(cache_file):
        try:
            with open(cache_file) as f:
                disk = json.load(f)
        except (OSError, ValueError):
            disk = {}
    if key in disk:
        touch(cache_file)
        _mem_cache[key] = float(disk[key])
        return _mem_cache[key]

    scale = 1.0
    try:
        size = 100
        font = ImageFont.truetype(font_path, size)
        bbox = font.getbbox(_PROBE_TEXT)
        pil_w = bbox[2] - bbox[0]
        family = font_family(font_path)
        with tempfile.TemporaryDirectory(dir=scratch or work_dir) as td:
            ass_path = os.path.join(td, "probe.ass")
            with open(ass_path, "w", encoding="utf-8") as f:
                f.write(
                    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n"
                    "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
                    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                    "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                    "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                    f"Style: P,{family},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,{_ital(italic)},0,0,"
                    "100,100,0,0,1,0,0,5,0,0,0,1\n\n[Events]\n"
                    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    f"Dialogue: 0,0:00:00.00,0:00:01.00,P,,0,0,0,,{{\\pos(960,540)}}{_PROBE_TEXT}\n"
                )
            png = os.path.join(td, "probe.png")
            run_ffmpeg(ffmpeg, [
                "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=30:d=1",
                "-vf", f"ass={fq(ass_path)}:fontsdir={fq(os.path.dirname(os.path.abspath(font_path)))}",
                "-frames:v", "1", "-update", "1", png,
            ])
            img = Image.open(png).convert("L")
            col = img.point(lambda v: 255 if v > 128 else 0).getbbox()
            if col and col[2] - col[0] > 0 and pil_w > 0:
                scale = round(pil_w / (col[2] - col[0]), 4)
            else:
                log(f"calibrate_scale: tinta/medida vazia para {font_path}; fator 1.0 (fallback)")
    except Exception as e:  # medição nunca derruba o render
        log(f"calibrate_scale: falha ({type(e).__name__}: {e}) para {font_path}; fator 1.0 (fallback)")
        scale = 1.0
    _mem_cache[key] = scale
    disk[key] = scale
    _store(cache_file, disk)
    return scale


def _store(cache_file: str, data: dict) -> None:
    def write(tmp: str) -> None:
        with open(tmp, "w") as f:
            json.dump(data, f)
    try:
        write_atomic(cache_file, write)
    except OSError:
        pass


def _ital(italic: bool) -> int:
    """Campo `Italic` do ASS: -1 pede a face itálica da família (libass), 0 a normal."""
    return -1 if italic else 0


def fq(path: str) -> str:
    """Caminho entre aspas simples para opção de filtro do ffmpeg."""
    return "'" + path.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------- frases


def _ends_sentence(word: str) -> bool:
    return word.rstrip("\"')]»”’").endswith((".", "!", "?"))


def group_phrases(words: list[Word], max_words: int) -> list[list[Word]]:
    phrases: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if not w.word.strip():
            continue
        cur.append(w)
        if len(cur) >= max_words or _ends_sentence(w.word):
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    return phrases


def _t(ms: int) -> str:
    cs = round(ms / 10)
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _text(s: str) -> str:
    return s.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", " ")


def build_events(words: list[Word], style: str, max_words: int, color: str, highlight: str):
    """[(start_ms, end_ms, texto ASS)]. classic: 1 evento/frase; karaoke: 1 evento/palavra."""
    phrases = group_phrases(words, max_words)
    events: list[tuple[int, int, str]] = []
    for i, ph in enumerate(phrases):
        nxt = phrases[i + 1][0].start_ms if i + 1 < len(phrases) else ph[-1].end_ms
        if style == "classic":
            events.append((ph[0].start_ms, max(nxt, ph[0].start_ms + 1), _text(" ".join(w.word for w in ph))))
            continue
        hi = ass_inline_color(highlight)
        base = ass_inline_color(color)
        for j, w in enumerate(ph):
            end = ph[j + 1].start_ms if j + 1 < len(ph) else nxt
            parts = []
            for k, x in enumerate(ph):
                t = _text(x.word)
                parts.append(f"{{\\1c{hi}}}{t}{{\\1c{base}}}" if k == j else t)
            events.append((w.start_ms, max(end, w.start_ms + 1), " ".join(parts)))
    return events


_TAG_1C = re.compile(r"\{\\1c&H[0-9A-Fa-f]{6}&\}")


def shadow_ass_color(sh) -> str:
    """&HAABBGGRR da sombra: alpha do #RRGGBBAA (se houver) vezes `opacity`."""
    r, g, b, a = parse_color(sh.color)
    alpha = round(255 * (a / 255) * sh.opacity)
    return f"&H{255 - alpha:02X}{b:02X}{g:02X}{r:02X}"


def build_ass(
    sub: RSubtitle, words: list[Word], out_size: tuple[int, int], box: SubtitleBox,
    family: str, scale: float, italic: bool = False,
) -> str:
    """`italic`: True só com a variante itálica efetiva (fallback já resolvido pelo chamador)."""
    fs = max(1, round(sub.font_size * scale))
    outline = max(0, round(sub.stroke_width * scale))
    mw, mh = out_size
    sh = sub.shadow
    shadow_style = ""
    if sh is not None:
        # camada de sombra: mesmo texto na cor da sombra (contorno incluso), borrado por \blur
        # num evento próprio; o texto nítido fica na layer 1 por cima.
        sc = shadow_ass_color(sh)
        shadow_style = (
            f"Style: Shadow,{family},{fs},{sc},{sc},{sc},&HFF000000,0,{_ital(italic)},0,0,100,100,0,0,1,"
            f"{outline},0,{box.an},0,0,0,1\n"
        )
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {mw}\nPlayResY: {mh}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: None\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{family},{fs},{ass_color(sub.color)},{ass_color(sub.color)},"
        f"{ass_color(sub.stroke_color)},&H00000000,0,{_ital(italic)},0,0,100,100,0,0,1,{outline},0,{box.an},0,0,0,1\n"
        f"{shadow_style}\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    ml, mr = box.left, mw - box.right
    lines = []
    layer = 1 if sh is not None else 0
    for s, e, txt in build_events(words, sub.style, sub.max_words, sub.color, sub.highlight_color):
        if sh is not None:
            dx, dy = sh.offset
            blur = f"\\blur{sh.blur * scale:.1f}" if sh.blur > 0 else ""
            spos = f"{{\\an{box.an}\\pos({box.cx + dx},{box.y + dy}){blur}}}"
            plain = _TAG_1C.sub("", txt)
            lines.append(f"Dialogue: 0,{_t(s)},{_t(e)},Shadow,,{ml},{mr},0,,{spos}{plain}")
        pos = f"{{\\an{box.an}\\pos({box.cx},{box.y})}}"
        lines.append(f"Dialogue: {layer},{_t(s)},{_t(e)},Default,,{ml},{mr},0,,{pos}{txt}")
    return head + "\n".join(lines) + "\n"


def check_subtitle(sub: RSubtitle) -> None:
    """Recursos de legenda não suportados -> 5 (nenhum hoje; `shadow` é suportada desde V6)."""
    return None
