"""Erros e HTTP dos clientes externos (Google, Meta, publisher).

As mensagens nunca incluem URL (a do Instagram leva o token na query; a do upload do YouTube é uma credencial)."""

from typing import Any

import httpx


class ExternalError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class AuthRevoked(ExternalError):
    """Credencial da conta não vale mais: só reconectando."""


def send(client: httpx.Client, who: str, method: str, url: str, **kw: Any) -> httpx.Response:
    """Uma requisição, sem retry automático (o retry é o backoff da publicação)."""
    try:
        return client.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise ExternalError(f"{who}: falha de rede ({type(e).__name__})") from None


def error_detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error", body) if isinstance(body, dict) else body
        if isinstance(err, dict):
            return str(body.get("error_description") or err.get("message") or err.get("error_message") or err)[:300]
        return str(body.get("error_description") or err)[:300]
    except (ValueError, AttributeError):
        return resp.text[:300]


def fail(who: str, resp: httpx.Response) -> ExternalError:
    return ExternalError(f"{who}: HTTP {resp.status_code}: {error_detail(resp)}", resp.status_code)
