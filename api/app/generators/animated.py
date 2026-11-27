"""html `animated: true` -> vídeo sincronizado com as palavras da narração.

Roda no prepare DEPOIS do TTS da cena (os tempos só existem aí). Relógio virtual: animações
CSS/WAAPI ficam pausadas e são posicionadas em `t` a cada quadro; os quadros são independentes e
a captura é dividida entre vários Chromium (`HTML_ANIM_WORKERS`).

Na página: CSS `--nome: 2.340s` em `:root`; JS `window.SYNC`, `window.DURATION` (s),
`window.WORDS = [{w, s, e}]` e `window.onFrame = t => {...}` opcional.

spec: {html|template, data, width, height, fps, transparent, sync: {nome: âncora}}
âncora: "start" | "end" | "50%" | segundos (número) | {"word": "texto"} (início da 1ª ocorrência)
Opaco (`transparent: false`) -> mp4 H.264 (muito mais rápido); transparente -> mov PNG+alfa.
"""

import base64
import json
import math
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from app.core.config import settings
from app.core.storage import LocalStorage
from app.generators import common, graphics, media_probe
from app.generators.timestamps.sanitize import normalize_token

CLOCK_JS = """
window.__setTime = async (t) => {
  for (const a of document.getAnimations()) { a.pause(); a.currentTime = t * 1000; }
  if (typeof window.onFrame === 'function') { await window.onFrame(t); }
  await new Promise(r => requestAnimationFrame(() => r()));
};
"""


def resolve_sync(sync: dict | None, words: list[dict], duration_s: float) -> dict[str, float]:
    """`{nome: âncora}` -> `{nome: segundos}`. Âncora não resolvida cai em 0s."""
    out: dict[str, float] = {}
    for name, spec in (sync or {}).items():
        t: float | None = None
        if isinstance(spec, (int, float)) and not isinstance(spec, bool):
            t = float(spec)
        elif spec == "start":
            t = 0.0
        elif spec == "end":
            t = duration_s
        elif isinstance(spec, str) and spec.endswith("%"):
            t = duration_s * float(spec[:-1]) / 100
        elif isinstance(spec, dict) and spec.get("word"):
            target = normalize_token(str(spec["word"]))
            for w in words:
                if normalize_token(w["word"]) == target:
                    t = w["start_ms"] / 1000
                    break
        out[name] = round(max(0.0, min(duration_s, t if t is not None else 0.0)), 3)
    return out


def inject(doc: str, sync: dict, duration_s: float, words: list[dict]) -> str:
    css_vars = ";".join(f"--{k}:{v}s" for k, v in sync.items())
    words_js = [{"w": w["word"], "s": round(w["start_ms"] / 1000, 3), "e": round(w["end_ms"] / 1000, 3)} for w in words]
    head = (
        f"<style>:root{{{css_vars};--duration:{duration_s}s}}</style>"
        f"<script>window.SYNC={json.dumps(sync)};window.DURATION={duration_s};"
        f"window.WORDS={json.dumps(words_js, ensure_ascii=False)};</script>"
    )
    return doc.replace("<head>", "<head>" + head, 1) if "<head>" in doc else head + doc


def _capture(uri: str, *, width: int, height: int, duration: float, fps: int, frames: range,
             transparent: bool, out: dict) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=graphics.CHROME_ARGS)
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.add_init_script(CLOCK_JS)
            page.goto(uri, wait_until="networkidle")
            page.evaluate("document.fonts.ready")

            def root_box():
                return page.evaluate("""() => { const e = document.getElementById('__root') || document.body;
                    const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }""")

            page.evaluate("t => window.__setTime(t)", 0.0)
            b0 = root_box()
            page.evaluate("t => window.__setTime(t)", duration)
            b1 = root_box()
            x0, y0 = min(b0[0], b1[0]), min(b0[1], b1[1])
            w = int((max(b0[0] + b0[2], b1[0] + b1[2]) - x0) // 2 * 2) or 2  # yuv exige par
            h = int((max(b0[1] + b0[3], b1[1] + b1[3]) - y0) // 2 * 2) or 2
            clip = {"x": x0, "y": y0, "width": w, "height": h}
            cdp = None if transparent else page.context.new_cdp_session(page)
            for i in frames:
                page.evaluate("t => window.__setTime(t)", i / fps)
                if transparent:
                    out[i] = page.screenshot(clip=clip, omit_background=True)
                else:
                    r = cdp.send("Page.captureScreenshot", {
                        "format": "jpeg", "quality": 90, "optimizeForSpeed": True, "clip": {**clip, "scale": 1}})
                    out[i] = base64.b64decode(r["data"])
        finally:
            browser.close()


def render(spec: dict, words: list[dict], duration_ms: int, storage: LocalStorage, dest_stem: str) -> dict:
    """Grava `dest_stem.mp4|mov` com a animação de 0 a `duration_ms`. Devolve `{key, width, height, duration_ms}`."""
    fps = int(spec.get("fps") or 30)
    width = int(spec.get("width") or 1080)
    height = int(spec.get("height") or 1920)
    transparent = spec.get("transparent", True) is not False
    ext = "mov" if transparent else "mp4"
    if common.is_fake():
        key = storage.put(f"{dest_stem}.{ext}", f"FAKE-ANIM {duration_ms}".encode())
        return {"key": key, "width": width, "height": height, "duration_ms": duration_ms}

    duration = duration_ms / 1000
    sync = resolve_sync(spec.get("sync"), words, duration)
    doc = inject(graphics.html_document(spec, storage), sync, duration, words)
    n_frames = max(1, int(round(duration * fps)))
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(doc)
    uri = Path(f.name).as_uri()
    n_workers = max(1, min(settings.HTML_ANIM_WORKERS, math.ceil(n_frames / 24)))
    chunk = math.ceil(n_frames / n_workers)
    frames: dict[int, bytes] = {}
    errors: list[Exception] = []

    def run(r: range):
        try:
            _capture(uri, width=width, height=height, duration=duration, fps=fps, frames=r,
                     transparent=transparent, out=frames)
        except Exception as e:  # noqa: BLE001 — repassado depois do join
            errors.append(e)

    try:
        threads = [threading.Thread(target=run, args=(range(k * chunk, min(n_frames, (k + 1) * chunk)),))
                   for k in range(n_workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        os.unlink(f.name)
    if errors:
        raise errors[0]

    key = f"{dest_stem}.{ext}"
    final = storage.local_path(key)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(f".{final.name}.tmp.{ext}")
    if transparent:
        enc_in, enc_out = ["-c:v", "png"], ["-c:v", "png", "-pix_fmt", "rgba"]
    else:
        enc_in = ["-c:v", "mjpeg"]
        enc_out = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p"]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps),
                           *enc_in, "-i", "-", *enc_out, str(tmp)], stdin=subprocess.PIPE)
    try:
        for i in range(n_frames):
            ff.stdin.write(frames[i])
    finally:
        ff.stdin.close()
        rc = ff.wait()
    if rc != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg falhou ao montar o vídeo do html animado")
    os.replace(tmp, final)
    pr = media_probe.probe(final)
    return {"key": key, "width": pr.width or width, "height": pr.height or height,
            "duration_ms": pr.duration_ms or duration_ms}
