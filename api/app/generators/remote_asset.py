"""remote_asset por slug: a mídia menos usada de `app_remote_assets*`, baixada para o storage.

O gerador não conhece Session: recebe um repositório com `candidates/mark_invalid/touch`
(`app.remote_assets.service.SqlRemoteAssets`).
"""

from typing import Protocol

from app.core.storage import LocalStorage
from app.generators import common, http, media_probe

FAKE_SIZE = (1080, 1920)
FAKE_DURATION_MS = 4000


class Repo(Protocol):
    def candidates(self, slug: str) -> list: ...
    def mark_invalid(self, media_id: int) -> None: ...
    def touch(self, media_id: int) -> None: ...


def _media_type(m) -> str:
    if m.type in ("image", "video"):
        return m.type
    return "video" if (m.extension or "").lower() in {"mp4", "mov", "webm", "mkv", "avi"} else "image"


def fetch(slug: str, repo: Repo, storage: LocalStorage, dest_stem: str) -> dict:
    """`{key, type, width, height, duration_ms|None}`. Falha de download marca `is_invalid` e tenta a próxima."""
    cands = repo.candidates(slug)
    if not cands:
        raise LookupError(f"remote_asset '{slug}': sem mídia válida")
    errors: list[str] = []
    for m in cands:
        mtype = _media_type(m)
        try:
            if common.is_fake():
                ext = (m.extension or ("mp4" if mtype == "video" else "png")).lower()
                data = f"FAKE-REMOTE {m.url}".encode() if mtype == "video" else common.tiny_png()
                key = storage.put(f"{dest_stem}.{ext}", data)
                repo.touch(m.id)
                return {"key": key, "type": mtype, "width": FAKE_SIZE[0], "height": FAKE_SIZE[1],
                        "duration_ms": FAKE_DURATION_MS if mtype == "video" else None}
            r = http.get(m.url, timeout=120)
            ext = (m.extension if m.extension and m.extension != "unknown" else None) or common.sniff_ext(
                r.content, r.headers.get("content-type"))
            key = storage.put(f"{dest_stem}.{ext}", r.content)
            pr = media_probe.probe(storage.local_path(key))
            if not pr.width:
                storage.delete(key)
                raise ValueError("arquivo baixado não é mídia válida")
            repo.touch(m.id)
            return {"key": key, "type": mtype, "width": pr.width, "height": pr.height,
                    "duration_ms": pr.duration_ms if mtype == "video" else None}
        except Exception as e:  # noqa: BLE001 — marca e tenta a próxima
            repo.mark_invalid(m.id)
            errors.append(f"{m.url[:60]}: {e}")
    raise RuntimeError(f"remote_asset '{slug}': todas as mídias falharam ({'; '.join(errors)[:400]})")
