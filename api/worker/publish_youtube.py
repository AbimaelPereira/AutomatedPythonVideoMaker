"""Envio ao YouTube pelo worker local.

Sem duplicar vídeo: a URL da sessão resumível é gravada antes do 1º byte e toda retomada consulta a mesma
sessão; antes do último bloco ela ganha o prefixo `final:` (se a sessão sumir depois disso, não reenvia);
o `external_id` é gravado antes da thumb/playlist (retry não sobe de novo).
Sem travar o render: cada chamada envia blocos por até `YOUTUBE_UPLOAD_BUDGET_S` e devolve a vez."""

import time
from datetime import UTC, timedelta

from sqlalchemy.orm import Session

from app.contents.models import Content
from app.core import clients, crypto, ffmpeg
from app.core.config import settings
from app.core.google import SessionExpired
from app.core.storage import LocalStorage
from app.publications import state
from app.publications.models import YoutubeAccount, YoutubePublication
from app.publications.state import FINAL_PREFIX, utcnow

LEASE = timedelta(minutes=15)
CHECK_INTERVAL = timedelta(minutes=5)
THUMB_MAX_BYTES = 2_000_000
DEFAULT_CATEGORY = "22"


def access_token(session: Session, account: YoutubeAccount) -> str:
    """Renova pelo refresh_token se faltam menos de 5 min. `invalid_grant` -> AuthRevoked."""
    fresh = account.token_expires_at and account.token_expires_at > utcnow() + timedelta(minutes=5)
    if fresh and account.access_token:
        return crypto.decrypt(account.access_token)
    tokens = clients.youtube().refresh(crypto.decrypt(account.refresh_token))
    account.access_token = crypto.encrypt(tokens.access_token)
    if tokens.refresh_token:
        account.refresh_token = crypto.encrypt(tokens.refresh_token)
    account.token_expires_at = utcnow() + timedelta(seconds=tokens.expires_in)
    session.commit()
    return tokens.access_token


def metadata(p: YoutubePublication) -> dict:
    snippet = {"title": p.title, "description": p.description or "", "categoryId": p.category_id or DEFAULT_CATEGORY}
    if p.tags:
        snippet["tags"] = p.tags
    if p.language:
        snippet["defaultLanguage"] = snippet["defaultAudioLanguage"] = p.language
    status = {"privacyStatus": p.privacy, "selfDeclaredMadeForKids": bool(p.made_for_kids),
              "containsSyntheticMedia": bool(p.synthetic_media)}
    if p.scheduled_at and p.scheduled_at > utcnow():
        status["privacyStatus"] = "private"
        status["publishAt"] = p.scheduled_at.replace(tzinfo=UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"snippet": snippet, "status": status}


def _upload(session: Session, storage: LocalStorage, p: YoutubePublication, token: str) -> bool:
    """Envia o vídeo. True = `external_id` gravado; False = orçamento de tempo esgotado (continua depois)."""
    api = clients.youtube()
    content = session.get(Content, p.content_id)
    path = storage.local_path(content.output_key)
    size = path.stat().st_size
    st = None
    if p.upload_session_url:
        final = p.upload_session_url.startswith(FINAL_PREFIX)
        url = p.upload_session_url.removeprefix(FINAL_PREFIX)
        try:
            st = api.query_upload(token, url, size)
        except SessionExpired:
            if final:
                state.register_error(p, "sessão de upload sumiu depois do último bloco: conferir no YouTube antes de "
                                        "reenviar (pode ter publicado)", permanent=True)
                return False
    if st is None:
        url = api.start_upload(token, metadata(p), size, bool(p.notify_subscribers))
        p.upload_session_url = url
        session.commit()
    offset = st.offset if st else 0
    video = st.video if st else None
    chunk = settings.YOUTUBE_CHUNK_MB * 1024 * 1024
    deadline = time.monotonic() + settings.YOUTUBE_UPLOAD_BUDGET_S
    with path.open("rb") as f:
        while video is None:
            f.seek(offset)
            data = f.read(chunk)
            if not data:
                raise RuntimeError("youtube: upload sem bytes restantes e sem resposta final")
            if offset + len(data) >= size:
                p.upload_session_url = FINAL_PREFIX + url
            p.next_attempt_at = utcnow() + LEASE
            session.commit()
            st = api.upload_chunk(token, url, data, offset, size)
            offset, video = st.offset, st.video
            if video is None and time.monotonic() >= deadline:
                p.next_attempt_at = utcnow()  # trava liberada: segue na próxima volta
                session.commit()
                return False
    p.external_id = video["id"]
    p.external_url = f"https://youtu.be/{video['id']}"
    p.upload_session_url = None
    session.commit()
    return True


def process(session: Session, storage: LocalStorage, p: YoutubePublication) -> None:
    """`p` já reservada (`uploading`). Erros sobem para o chamador (backoff)."""
    account = session.get(YoutubeAccount, p.account_id)
    if not account.is_active:
        state.register_error(p, f"{state.RECONNECT}: conta inativa", permanent=True)
        return
    token = access_token(session, account)
    api = clients.youtube()
    if not p.external_id and not _upload(session, storage, p, token):
        return
    p.next_attempt_at = utcnow() + LEASE
    session.commit()
    if p.thumbnail_content_id and not p.thumbnail_set_at:
        thumb = session.get(Content, p.thumbnail_content_id)
        out = storage.local_path(f"contents/{thumb.uid}/publish/thumbnail.jpg")
        ffmpeg.to_jpeg(storage.local_path(thumb.output_key), out, THUMB_MAX_BYTES)
        api.set_thumbnail(token, p.external_id, out.read_bytes())
        p.thumbnail_set_at = utcnow()
        session.commit()
    if p.playlist_id:
        api.add_to_playlist(token, p.playlist_id, p.external_id)
    p.error = None
    p.next_attempt_at = None
    if p.scheduled_at and p.scheduled_at > utcnow():
        p.status = "scheduled"
    else:
        p.status = "published"
        p.published_at = utcnow()


def check_scheduled(session: Session, p: YoutubePublication) -> None:
    """`scheduled` cujo `publishAt` passou: confirma no YouTube."""
    token = access_token(session, session.get(YoutubeAccount, p.account_id))
    video = clients.youtube().get_video(token, p.external_id)
    p.last_synced_at = utcnow()
    if video is None:
        p.status = "failed"
        p.error = "vídeo não encontrado no YouTube"
    elif video.get("status", {}).get("privacyStatus") != "private":
        p.status = "published"
        p.published_at = utcnow()
        p.error = None
