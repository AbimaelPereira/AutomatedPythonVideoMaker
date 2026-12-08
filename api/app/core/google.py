"""Cliente YouTube/Google OAuth (httpx puro). Upload resumível: a sessão é criada uma vez e retomada;
o vídeo só existe quando o último byte é aceito, então retomar a mesma sessão nunca duplica."""

import re
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.external import AuthRevoked, ExternalError, error_detail, fail, send

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPES = (
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
)
VIDEOS_PER_REQUEST = 50
_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_duration(iso: str) -> int:
    """ISO 8601 do `contentDetails.duration` (ex.: PT1M30S) -> segundos."""
    m = _DURATION.match(iso or "")
    if not m:
        raise ExternalError("youtube: duração inválida")
    d, h, mi, s = (int(g or 0) for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


class SessionExpired(ExternalError):
    """A sessão de upload resumível não existe mais."""


@dataclass
class UploadState:
    offset: int = 0  # bytes já aceitos
    video: dict | None = None  # preenchido quando o upload terminou

    @property
    def done(self) -> bool:
        return self.video is not None


@dataclass
class Tokens:
    access_token: str
    expires_in: int
    refresh_token: str | None = None


class YouTube(Protocol):
    def refresh(self, refresh_token: str) -> Tokens: ...
    def exchange_code(self, code: str, redirect_uri: str, verifier: str) -> Tokens: ...
    def my_channel(self, access_token: str) -> tuple[str, str]: ...
    def start_upload(self, access_token: str, metadata: dict, size: int, notify: bool) -> str: ...
    def query_upload(self, access_token: str, session_url: str, size: int) -> UploadState: ...
    def upload_chunk(self, access_token: str, session_url: str, data: bytes, offset: int, size: int) -> UploadState: ...
    def set_thumbnail(self, access_token: str, video_id: str, jpeg: bytes) -> None: ...
    def add_to_playlist(self, access_token: str, playlist_id: str, video_id: str) -> None: ...
    def get_video(self, access_token: str, video_id: str) -> dict | None: ...
    def video_details(self, access_token: str, ids: list[str]) -> dict[str, dict]: ...
    def recent_upload_ids(self, access_token: str, limit: int) -> list[str]: ...
    def videos_info(self, access_token: str, ids: list[str]) -> list[dict]: ...
    def analytics_report(self, access_token: str, params: dict) -> dict: ...


def auth_url(redirect_uri: str, state: str, challenge: str) -> str:
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        raise RuntimeError("GOOGLE_OAUTH_CLIENT_ID não configurado")
    return AUTH_URL + "?" + urlencode({
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


class HttpYouTube:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=180)

    def _send(self, method: str, url: str, token: str | None = None, **kw: Any) -> httpx.Response:
        headers = dict(kw.pop("headers", {}))
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return send(self.client, "youtube", method, url, headers=headers, **kw)

    def _ok(self, method: str, url: str, token: str, **kw: Any) -> httpx.Response:
        r = self._send(method, url, token, **kw)
        if not r.is_success:
            raise fail("youtube", r)
        return r

    def _token(self, data: dict) -> Tokens:
        if not (settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET):
            raise RuntimeError("GOOGLE_OAUTH_CLIENT_ID/SECRET não configurados")
        r = self._send("POST", TOKEN_URL, data={**data, "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                                                "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET})
        if not r.is_success:
            if "invalid_grant" in r.text:
                raise AuthRevoked(f"youtube: invalid_grant: {error_detail(r)}", r.status_code)
            raise fail("google oauth", r)
        j = r.json()
        return Tokens(j["access_token"], int(j.get("expires_in", 3600)), j.get("refresh_token"))

    def refresh(self, refresh_token: str) -> Tokens:
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def exchange_code(self, code: str, redirect_uri: str, verifier: str) -> Tokens:
        return self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                            "code_verifier": verifier})

    def my_channel(self, access_token: str) -> tuple[str, str]:
        items = self._ok("GET", f"{API}/channels", access_token,
                         params={"part": "snippet", "mine": "true"}).json().get("items") or []
        if not items:
            raise ExternalError("youtube: a conta autorizada não tem canal")
        return items[0]["id"], items[0]["snippet"]["title"]

    def start_upload(self, access_token: str, metadata: dict, size: int, notify: bool) -> str:
        r = self._ok("POST", f"{UPLOAD}/videos", access_token,
                     params={"uploadType": "resumable", "part": "snippet,status",
                             "notifySubscribers": "true" if notify else "false"},
                     json=metadata, headers={"X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
        url = r.headers.get("Location")
        if not url:
            raise ExternalError("youtube: sessão de upload sem Location")
        return url

    def _state(self, r: httpx.Response) -> UploadState:
        if r.status_code in (200, 201):
            return UploadState(video=r.json())
        if r.status_code == 308:
            rng = r.headers.get("Range")  # `bytes=0-N`
            return UploadState(offset=int(rng.rsplit("-", 1)[1]) + 1 if rng else 0)
        if r.status_code in (404, 410):
            raise SessionExpired("youtube: sessão de upload expirada", r.status_code)
        raise fail("youtube upload", r)

    def query_upload(self, access_token: str, session_url: str, size: int) -> UploadState:
        return self._state(self._send("PUT", session_url, access_token, content=b"",
                                      headers={"Content-Range": f"bytes */{size}"}))

    def upload_chunk(self, access_token: str, session_url: str, data: bytes, offset: int, size: int) -> UploadState:
        headers = {"Content-Range": f"bytes {offset}-{offset + len(data) - 1}/{size}", "Content-Type": "video/mp4"}
        return self._state(self._send("PUT", session_url, access_token, content=data, headers=headers))

    def set_thumbnail(self, access_token: str, video_id: str, jpeg: bytes) -> None:
        self._ok("POST", f"{UPLOAD}/thumbnails/set", access_token, params={"videoId": video_id, "uploadType": "media"},
                 content=jpeg, headers={"Content-Type": "image/jpeg"})

    def add_to_playlist(self, access_token: str, playlist_id: str, video_id: str) -> None:
        """Idempotente: consulta antes de inserir (um retry não repete o item)."""
        found = self._ok("GET", f"{API}/playlistItems", access_token,
                         params={"part": "id", "playlistId": playlist_id, "videoId": video_id}).json()
        if found.get("items"):
            return
        self._ok("POST", f"{API}/playlistItems", access_token, params={"part": "snippet"},
                 json={"snippet": {"playlistId": playlist_id,
                                   "resourceId": {"kind": "youtube#video", "videoId": video_id}}})

    def get_video(self, access_token: str, video_id: str) -> dict | None:
        items = self._ok("GET", f"{API}/videos", access_token,
                         params={"part": "status", "id": video_id}).json().get("items") or []
        return items[0] if items else None

    def video_details(self, access_token: str, ids: list[str]) -> dict[str, dict]:
        """`{id: {"duration_s": int}}`; ids que a Data API não devolve ficam de fora. Lotes de 50."""
        out: dict[str, dict] = {}
        for i in range(0, len(ids), VIDEOS_PER_REQUEST):
            batch = ids[i:i + VIDEOS_PER_REQUEST]
            items = self._ok("GET", f"{API}/videos", access_token,
                             params={"part": "contentDetails,statistics", "id": ",".join(batch)}).json().get("items") or []
            for it in items:
                out[it["id"]] = {"duration_s": parse_duration(it.get("contentDetails", {}).get("duration", ""))}
        return out

    def recent_upload_ids(self, access_token: str, limit: int) -> list[str]:
        """Ids dos últimos `limit` vídeos do canal autorizado (`mine`), mais novo primeiro. Uma página só."""
        channels = self._ok("GET", f"{API}/channels", access_token,
                            params={"part": "contentDetails", "mine": "true"}).json().get("items") or []
        if not channels:
            raise ExternalError("youtube: a conta autorizada não tem canal")
        uploads = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        items = self._ok("GET", f"{API}/playlistItems", access_token,
                         params={"part": "contentDetails", "playlistId": uploads,
                                 "maxResults": min(limit, VIDEOS_PER_REQUEST)}).json().get("items") or []
        return [it["contentDetails"]["videoId"] for it in items][:limit]

    def videos_info(self, access_token: str, ids: list[str]) -> list[dict]:
        """Resources `videos` (snippet, status, contentDetails) dos ids; lotes de 50; ids ausentes somem."""
        out: list[dict] = []
        for i in range(0, len(ids), VIDEOS_PER_REQUEST):
            batch = ids[i:i + VIDEOS_PER_REQUEST]
            out += self._ok("GET", f"{API}/videos", access_token,
                            params={"part": "snippet,status,contentDetails", "id": ",".join(batch)}).json().get("items") or []
        return out

    def analytics_report(self, access_token: str, params: dict) -> dict:
        return self._ok("GET", ANALYTICS, access_token, params={"ids": "channel==MINE", **params}).json()
