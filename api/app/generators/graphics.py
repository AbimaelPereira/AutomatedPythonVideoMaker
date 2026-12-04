"""html / icon -> PNG com Playwright/Chromium.

Um Chromium por processo do worker, reaproveitado entre cenas (lock + página nova por elemento).

spec html : {type: "html", html|template, data, width}     template = `assets/templates/html/<nome>.html`
spec icon : {type: "icon", name: "prefixo:nome" (Iconify), color, size}
"""

import atexit
import base64
import mimetypes
import tempfile
import threading
from pathlib import Path

from app.core.storage import LocalStorage
from app.generators import common, http, media_probe

CHROME_ARGS = ["--allow-file-access-from-files"]
TEMPLATES_PREFIX = "assets/templates/html"

# Leva animações CSS/WAAPI e `window.onFrame` ao estado final (no-op em html estático).
FINISH_JS = """async () => {
  for (const a of document.getAnimations()) {
    try { a.pause(); const t = a.effect.getComputedTiming();
          a.currentTime = isFinite(t.endTime) ? t.endTime : (t.delay || 0) + 600000; } catch (e) {}
  }
  if (typeof window.onFrame === 'function') { try { await window.onFrame(window.DURATION || 600); } catch (e) {} }
  await new Promise(r => requestAnimationFrame(() => r()));
}"""


# ---------- navegador compartilhado ----------

_lock = threading.RLock()
_pw = None
_browser = None


def get_browser():
    """Chromium único do processo (lazy). Usar sempre sob `browser_lock`."""
    global _pw, _browser
    with _lock:
        if _browser is None or not _browser.is_connected():
            from playwright.sync_api import sync_playwright

            _pw = sync_playwright().start()
            _browser = _pw.chromium.launch(args=CHROME_ARGS)
        return _browser


def close_browser() -> None:
    global _pw, _browser
    with _lock:
        try:
            if _browser is not None:
                _browser.close()
            if _pw is not None:
                _pw.stop()
        except Exception:  # noqa: BLE001
            pass
        _browser = _pw = None


atexit.register(close_browser)
browser_lock = _lock


# ---------- montagem do HTML ----------


def template_text(name: str, storage: LocalStorage) -> str:
    key = name if name.startswith("assets/") else f"{TEMPLATES_PREFIX}/{name}.html"
    if not storage.exists(key):
        raise FileNotFoundError(f"template html '{name}' não encontrado ({key})")
    return storage.get(key).decode("utf-8")


def page(body: str, css: str = "", transparent: bool = True, background: str = "#000", padding: int = 0) -> str:
    bg = "transparent" if transparent else background
    return (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        f"html,body{{margin:0;padding:0;background:{bg};}}"
        f"#__root{{display:inline-block;padding:{padding}px;box-sizing:content-box;}}{css}"
        f'</style></head><body><div id="__root">{body}</div></body></html>'
    )


def asset_uri(key: str, storage: LocalStorage) -> str:
    """`{{ asset('assets/...') }}` no HTML: arquivo do storage (fonte, foto) como data URI."""
    if not key.startswith("assets/") or ".." in key.split("/"):
        raise ValueError(f"asset inválido no html: {key}")
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(storage.get(key)).decode()}"


def html_document(spec: dict, storage: LocalStorage) -> str:
    from jinja2 import Environment

    env = Environment(autoescape=True)
    env.globals["asset"] = lambda key: asset_uri(key, storage)
    params = spec.get("data") or {}
    if spec.get("template"):
        doc = env.from_string(template_text(spec["template"], storage)).render(**params)
        if 'id="__root"' not in doc:
            doc = doc.replace("<body>", '<body><div id="__root" style="display:inline-block">', 1)
            doc = doc.replace("</body>", "</div></body>", 1)
        return doc
    if not spec.get("html"):
        raise ValueError("elemento html precisa de `template` ou `html`")
    return page(env.from_string(spec["html"]).render(**params))


def fetch_icon_svg(name: str, color: str | None) -> str:
    if ":" not in name:
        raise ValueError(f"icon '{name}': use 'prefixo:nome' do Iconify (ex: noto:clown-face)")
    prefix, icon = name.split(":", 1)
    r = http.get(f"https://api.iconify.design/{prefix}/{icon}.svg", params={"color": color} if color else {},
                 timeout=20)
    if "<svg" not in r.text:
        raise RuntimeError(f"icon '{name}' não encontrado no Iconify")
    return r.text


def icon_document(spec: dict) -> tuple[str, int]:
    size = int(spec.get("size") or 512)
    svg = fetch_icon_svg(spec["name"], spec.get("color"))
    css = f"#__icon svg{{width:{size}px;height:{size}px;display:block;}}"
    return page(f'<div id="__icon">{svg}</div>', css), size


def document_for(spec: dict, storage: LocalStorage) -> tuple[str, int]:
    """`(html, largura da página)`."""
    if spec["type"] == "icon":
        doc, size = icon_document(spec)
        return doc, size + 40
    return html_document(spec, storage), int(spec.get("width") or 1080)


# ---------- render ----------


def screenshot(doc: str, width: int, height: int = 400) -> bytes:
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(doc)
    path = Path(f.name)
    try:
        with browser_lock:
            pg = get_browser().new_page(viewport={"width": width, "height": height})
            try:
                pg.goto(path.as_uri(), wait_until="load")
                pg.evaluate("document.fonts.ready")
                pg.evaluate(FINISH_JS)
                target = pg.locator("#__root")
                if target.count():
                    return target.first.screenshot(omit_background=True)
                return pg.screenshot(full_page=True, omit_background=True)
            finally:
                pg.close()
    finally:
        path.unlink(missing_ok=True)


def render(spec: dict, storage: LocalStorage, dest_stem: str) -> dict:
    """PNG do elemento. Devolve `{key, width, height}`."""
    if common.is_fake():
        w = int(spec.get("size") or spec.get("width") or 1080)
        key = storage.put(f"{dest_stem}.png", common.tiny_png())
        return {"key": key, "width": w, "height": w}
    doc, width = document_for(spec, storage)
    key = storage.put(f"{dest_stem}.png", screenshot(doc, width))
    pr = media_probe.probe(storage.local_path(key))
    return {"key": key, "width": pr.width, "height": pr.height}

