"""Cliente HTTP do Cloudflare Worker `publisher/` (rotas em publisher/CLAUDE.md)."""

from typing import Any, Protocol

import httpx

from app.core.config import settings
from app.core.external import fail, send


class Publisher(Protocol):
    def put_account(self, ig_user_id: str, token_enc: str, expires_at: str | None) -> None: ...
    def create_post(self, post: dict) -> dict: ...
    def delete_post(self, post_id: str, timeout: float | None = None) -> None: ...
    def results(self) -> list[dict]: ...
    def ack(self, ids: list[str]) -> None: ...


class HttpPublisher:
    def __init__(self, client: httpx.Client | None = None):
        if not (settings.PUBLISHER_URL and settings.PUBLISHER_API_KEY):
            raise RuntimeError("PUBLISHER_URL/PUBLISHER_API_KEY não configurados")
        self.base = settings.PUBLISHER_URL.rstrip("/")
        self.client = client or httpx.Client(timeout=60)

    def _call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        r = send(self.client, "publisher", method, self.base + path,
                 headers={"Authorization": f"Bearer {settings.PUBLISHER_API_KEY}"}, **kw)
        if not r.is_success:
            raise fail("publisher", r)  # `.status`: 400 recusado, 409 já publicado/publicando
        return r

    def put_account(self, ig_user_id: str, token_enc: str, expires_at: str | None) -> None:
        self._call("PUT", f"/accounts/{ig_user_id}", json={"token_enc": token_enc, "expires_at": expires_at})

    def create_post(self, post: dict) -> dict:
        return self._call("POST", "/posts", json=post).json()

    def delete_post(self, post_id: str, timeout: float | None = None) -> None:
        self._call("DELETE", f"/posts/{post_id}", **({"timeout": timeout} if timeout else {}))

    def results(self) -> list[dict]:
        return self._call("GET", "/results").json()

    def ack(self, ids: list[str]) -> None:
        self._call("POST", "/results/ack", json={"ids": ids})
