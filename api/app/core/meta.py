"""Instagram Login (graph.instagram.com, permissões `instagram_business_*`): troca e renovação de token.
A publicação em si é do Cloudflare Worker `publisher/`."""

from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings
from app.core.external import AuthRevoked, ExternalError, error_detail, send

GRAPH = "https://graph.instagram.com"
VERSION = "v24.0"
OAUTH_ERROR = 190  # token inválido/expirado/revogado


@dataclass
class LongToken:
    access_token: str
    expires_in: int  # segundos


class Instagram(Protocol):
    def exchange(self, short_token: str) -> LongToken: ...
    def refresh(self, access_token: str) -> LongToken: ...
    def me(self, access_token: str) -> tuple[str, str]: ...


class HttpInstagram:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=60)

    def _get(self, url: str, params: dict) -> dict:
        r = send(self.client, "instagram", "GET", url, params=params)
        if r.is_success:
            return r.json()
        detail = error_detail(r)
        for secret in (params.get("access_token"), params.get("client_secret")):
            if secret:
                detail = detail.replace(secret, "***")
        try:
            code = r.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        cls = AuthRevoked if code == OAUTH_ERROR else ExternalError
        raise cls(f"instagram: HTTP {r.status_code}: {detail}", r.status_code)

    def exchange(self, short_token: str) -> LongToken:
        if not settings.META_APP_SECRET:
            raise RuntimeError("META_APP_SECRET não configurado")
        j = self._get(f"{GRAPH}/access_token", {"grant_type": "ig_exchange_token",
                                                "client_secret": settings.META_APP_SECRET, "access_token": short_token})
        return LongToken(j["access_token"], int(j["expires_in"]))

    def refresh(self, access_token: str) -> LongToken:
        j = self._get(f"{GRAPH}/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": access_token})
        return LongToken(j["access_token"], int(j["expires_in"]))

    def me(self, access_token: str) -> tuple[str, str]:
        """(ig_user_id da conta profissional, username)."""
        j = self._get(f"{GRAPH}/{VERSION}/me", {"fields": "user_id,username", "access_token": access_token})
        return str(j["user_id"]), j.get("username") or ""
