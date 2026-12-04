"""Servidor de render de html/ícone para o `tpl.py` (roda no ambiente da api: mesmo gerador da produção).

Uma linha JSON por pedido no stdin, uma por resposta no stdout:
{"spec", "storage", "out", "bg", "animated"?, "words"?, "duration_ms"?}
-> {"ok", "width", "height", "errors": [...]}
"""

import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path

API = Path(__file__).resolve().parent.parent / "api"
CACHE = Path(__file__).resolve().parent / "out" / ".cache"
sys.path.insert(0, str(API))

from PIL import Image  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.contents import counter, defaults, motion, prepare  # noqa: E402
from app.core.storage import LocalStorage  # noqa: E402
from app.generators import animated, graphics  # noqa: E402

# Textos do html: tamanho, corte, saída da raiz e colisão. `data-deco` = texto decorativo (ignorado);
# `data-overlap` = sobreposição proposital.
INSPECT_JS = """() => {
  const root = document.getElementById('__root') || document.body;
  const R = root.getBoundingClientRect();
  const errs = [], items = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const text = n.textContent.trim(), el = n.parentElement;
    if (!text || !el || el.closest('[data-deco],style,script')) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const rects = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1);
    if (!rects.length) continue;
    const tag = '"' + text.slice(0, 24) + '"';
    const size = parseFloat(cs.fontSize);
    if (!el.closest('svg') && size < 30) errs.push(`html: texto ${tag} com ${Math.round(size)}px (mín. 30)`);
    for (const r of rects) {
      const pad = r.height * 0.15;
      let box = R;
      for (let p = el; p && p !== root; p = p.parentElement) {
        const o = getComputedStyle(p);
        if (o.overflow !== 'visible') { box = p.getBoundingClientRect(); break; }
      }
      if (r.left < box.left - 3 || r.right > box.right + 3 || r.top + pad < box.top - 3 || r.bottom - pad > box.bottom + 3)
        { errs.push(`html: texto ${tag} cortado ou fora do quadro`); break; }
    }
    items.push({ el, tag, size, color: cs.color, rects: rects.map(r => ({ x: r.left - R.left, y: r.top - R.top + r.height * 0.15,
      w: r.width, h: r.height * 0.7 })), overlap: !!el.closest('[data-overlap]') });
  }
  for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) {
    const a = items[i], b = items[j];
    if (a.overlap || b.overlap || a.el === b.el) continue;
    if (a.rects.some(p => b.rects.some(q => Math.min(p.x + p.w, q.x + q.w) - Math.max(p.x, q.x) > 6 &&
        Math.min(p.y + p.h, q.y + q.h) - Math.max(p.y, q.y) > 6))) errs.push(`html: textos ${a.tag} e ${b.tag} se sobrepõem`);
  }
  return { errs: [...new Set(errs)], width: R.width, height: R.height,
    items: items.map(({ el, ...rest }) => rest) };
}"""

HIDE_TEXT = ("*{color:transparent!important;-webkit-text-fill-color:transparent!important;"
             "text-shadow:none!important;-webkit-text-stroke-color:transparent!important;"
             "caret-color:transparent!important}")


def _lum(rgb):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def contrast(png: bytes, items: list, bg: str) -> list[str]:
    base = Image.new("RGBA", (1, 1), bg)
    shot = Image.open(io.BytesIO(png)).convert("RGBA")
    im = Image.alpha_composite(Image.new("RGBA", shot.size, base.getpixel((0, 0))), shot).convert("RGB")
    errs = []
    for it in items:
        c = [float(x) for x in it["color"].split("(")[-1].rstrip(")").replace("/", " ").replace(",", " ").split()[:4]
             if x.replace(".", "", 1).isdigit()]
        if len(c) < 3 or (len(c) == 4 and c[3] < 0.5):
            continue
        ratios = []
        for r in it["rects"]:
            box = (max(0, int(r["x"])), max(0, int(r["y"])), min(im.width, int(r["x"] + r["w"])),
                   min(im.height, int(r["y"] + r["h"])))
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            crop = im.crop(box)
            crop.thumbnail((80, 40))
            raw = crop.tobytes()
            for p in zip(raw[0::3], raw[1::3], raw[2::3]):
                x, y = sorted((_lum(c[:3]), _lum(p)), reverse=True)
                ratios.append((x + 0.05) / (y + 0.05))
        if not ratios:
            continue
        worst = sorted(ratios)[len(ratios) // 10]
        need = 3.0 if it["size"] >= 48 else 4.5
        if worst < need:
            errs.append(f"html: contraste {worst:.1f} em {it['tag']} (mín. {need})")
    return errs


def static(job: dict, storage: LocalStorage) -> dict:
    spec, out = job["spec"], Path(job["out"])
    if spec["type"] == "icon":
        key = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        cached = CACHE / f"{key}.png"
        if not cached.is_file():
            doc, width = graphics.document_for(spec, storage)
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = cached.with_name(f"{key}.{id(job)}.tmp")
            tmp.write_bytes(graphics.screenshot(doc, width))
            tmp.replace(cached)
        out.write_bytes(cached.read_bytes())
        return {"errors": []}
    doc, width = graphics.document_for(spec, storage)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(doc)
    path = Path(f.name)
    page = graphics.get_browser().new_page(viewport={"width": width, "height": 400})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"html: erro de script: {str(e)[:200]}"))
    page.on("request", lambda r: r.url.startswith("http") and errors.append(f"html: recurso externo: {r.url[:100]}"))
    try:
        page.goto(path.as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.evaluate(graphics.FINISH_JS)
        found = page.evaluate(INSPECT_JS)
        target = page.locator("#__root")
        target = target.first if target.count() else page.locator("body")
        out.write_bytes(target.screenshot(omit_background=True))
        bare = None
        if found["items"]:
            page.add_style_tag(content=HIDE_TEXT)
            bare = target.screenshot(omit_background=True)
    finally:
        page.close()
        path.unlink(missing_ok=True)
    return {"errors": errors + found["errs"] + (contrast(bare, found["items"], job["bg"]) if bare else [])}


def resolve_job(job: dict) -> dict:
    """`motion`, `counter` e âncoras do pedido -> formato do resolved, como no prepare."""
    D, words = job["duration_ms"] / 1000, job["words"]
    if job["job"] == "anchor":
        return {"t": motion.anchor_time(job["spec"], words, D, "proportional", "start")}
    if job["job"] == "motion":
        m = job["motion"]
        if isinstance(m, list):
            m = {"actions": m}
        if job.get("background") and "type" in m:
            return {"motion": m}
        if job.get("background"):
            return {"motion": motion.resolve(m, words=words, D=D, path="motion", background=True).motion}
        return {"motion": prepare._element_motion(m, words=words, D=D, path="motion")[0]}
    el = job["el"]
    t0 = motion.anchor_time(el.get("count_start"), words, D, "proportional", "count_start")
    t0 = el.get("start") or 0.0 if t0 is None else t0
    out = {"type": "counter", "values": counter.values(el, t0, D), "font": {"key": el["font"]},
           "font_size": el["font_size"], "color": el["color"]}
    out |= {k: el.get(k, defaults.TEXT_BOX[k]) for k in ("padding", "radius", "background_color")}
    out |= {k: el[k] for k in ("placement", "start", "end", "animation", "motion", "max_lines", "max_height",
                               "min_font_size") if k in el}
    return {"element": out}


def main() -> None:
    reply = sys.stdout
    sys.stdout = sys.stderr
    for line in sys.stdin:
        job = json.loads(line)
        try:
            settings.STORAGE_DIR = job["storage"]
            storage = LocalStorage()
            if job.get("job"):
                reply.write(json.dumps(resolve_job(job) | {"ok": True}) + "\n")
                reply.flush()
                continue
            if job.get("animated"):
                out = Path(job["out"])
                key = out.relative_to(storage.root).with_suffix("").as_posix()
                meta = animated.render(job["spec"], job["words"], job["duration_ms"], storage, key)
                res = {"errors": [], "key": meta["key"], "width": meta["width"], "height": meta["height"],
                       "duration_ms": meta["duration_ms"]}
            else:
                res = static(job, storage)
                with Image.open(job["out"]) as im:
                    res |= {"width": im.width, "height": im.height}
            res["ok"] = True
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}"}
        reply.write(json.dumps(res) + "\n")
        reply.flush()


if __name__ == "__main__":
    main()
