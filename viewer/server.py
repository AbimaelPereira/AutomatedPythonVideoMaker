"""Visualizador local de conteúdos. Rodar da raiz:
    uv run --project api python viewer/server.py   ->  http://localhost:8780
"""
import json
import mimetypes
import re
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
STORAGE = ROOT / "storage"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "api"))
os.chdir(ROOT / "api")  # settings leem api/.env

from sqlalchemy import text  # noqa: E402
from app.core.db import engine  # noqa: E402

MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov", ".mp3", ".wav", ".m4a"}


def files_of(uid: str) -> list[str]:
    d = STORAGE / "contents" / uid
    if not d.is_dir():
        return []
    return sorted(str(p.relative_to(STORAGE)) for p in d.rglob("*") if p.suffix.lower() in MEDIA)


def contents() -> list[dict]:
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT c.id, c.uid, c.title, c.type, c.preview_mode, c.status, c.video_key, c.audio_key,
                   c.output_key, c.error, c.created_at, b.slug AS brand
            FROM app_contents c LEFT JOIN app_brands b ON b.id = c.brand_id
            ORDER BY c.id DESC""")).mappings().all()
        scenes = c.execute(text("""
            SELECT content_id, position, status, preview_key, preview_keys, output_key, error
            FROM app_content_scenes ORDER BY content_id, position""")).mappings().all()
    by = {}
    for s in scenes:
        d = dict(s)
        pk = d["preview_keys"]
        d["preview_keys"] = json.loads(pk) if isinstance(pk, str) else (pk or [])
        by.setdefault(d.pop("content_id"), []).append(d)
    out, seen = [], set()
    for r in rows:
        d = dict(r)
        d["created_at"] = str(d["created_at"])
        d["scenes"] = by.get(d.pop("id"), [])
        d["files"] = files_of(d["uid"])
        seen.add(d["uid"])
        out.append(d)
    cdir = STORAGE / "contents"
    if cdir.is_dir():  # pastas no storage sem registro no banco
        for p in sorted(cdir.iterdir(), reverse=True):
            if p.is_dir() and p.name not in seen:
                out.append({"uid": p.name, "status": "só storage", "scenes": [], "files": files_of(p.name)})
    return out


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        path = unquote(self.path.split("?")[0])
        if path in ("/", "/index.html"):
            return self._file(HERE / "index.html")
        if path == "/api/contents":
            body = json.dumps(contents(), default=str).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/storage/"):
            p = (STORAGE / path[len("/storage/"):]).resolve()
            if STORAGE.resolve() in p.parents and p.is_file():
                return self._file(p)
        self.send_error(404)

    def _file(self, p: Path):
        """Envia o arquivo com suporte a Range (206), exigido pelo player de mídia."""
        size = p.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        if m:
            a, b = m.groups()
            if a:
                start, end = int(a), int(b) if b else size - 1
            elif b:
                start = size - int(b)
            end = min(end, size - 1)
        length = end - start + 1
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                while length > 0:
                    chunk = f.read(min(256 * 1024, length))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    length -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("VIEWER_PORT", 8780))
    print(f"http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
