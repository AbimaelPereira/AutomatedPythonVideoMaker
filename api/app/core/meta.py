"""Login do Facebook (graph.facebook.com, permissões `instagram_basic` e `instagram_content_publish`).
O token (sem expiração) é gerado no painel da Meta; a publicação é do Cloudflare Worker `publisher/`."""

from typing import Protocol

import httpx

from app.core.external import AuthRevoked, ExternalError, error_detail, send

GRAPH = "https://graph.facebook.com"
VERSION = "v24.0"
OAUTH_ERROR = 190  # token inválido/expirado/revogado


class Instagram(Protocol):
    def username(self, access_token: str, ig_user_id: str) -> str: ...


class HttpInstagram:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=60)

    def _get(self, url: str, params: dict) -> dict:
        r = send(self.client, "instagram", "GET", url, params=params)
        if r.is_success:
            return r.json()
        detail = error_detail(r)
        if params.get("access_token"):
            detail = detail.replace(params["access_token"], "***")
        try:
            code = r.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        cls = AuthRevoked if code == OAUTH_ERROR else ExternalError
        raise cls(f"instagram: HTTP {r.status_code}: {detail}", r.status_code)

    def username(self, access_token: str, ig_user_id: str) -> str:
        """Username da conta profissional; falha se o token não a acessa."""
        j = self._get(f"{GRAPH}/{VERSION}/{ig_user_id}", {"fields": "username", "access_token": access_token})
        return j.get("username") or ""
