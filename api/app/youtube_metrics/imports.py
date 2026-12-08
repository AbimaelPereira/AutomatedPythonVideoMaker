"""Importa para a marca os últimos vídeos do canal que não foram publicados pela API (`source='imported'`).

Só cria o que falta: publicação existente (da API ou já importada) não muda. Sem `content_id`."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session
from ulid import ULID

from app.core import clients
from app.publications.models import YoutubeAccount, YoutubePublication
from app.publications.state import utcnow

IMPORT_LIMIT = 50
TITLE_MAX = 100


def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(UTC).replace(tzinfo=None)


def _pub(account: YoutubeAccount, video: dict, now: datetime) -> YoutubePublication:
    snippet, status = video.get("snippet", {}), video.get("status", {})
    lang = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or None
    return YoutubePublication(
        uid=str(ULID()), account_id=account.id, content_id=None, source="imported", status="published",
        approval="auto", attempts=0, created_at=now, updated_at=now,
        external_id=video["id"], external_url=f"https://youtu.be/{video['id']}",
        title=(snippet.get("title") or "")[:TITLE_MAX] or "video", description=snippet.get("description") or None,
        tags=snippet.get("tags") or None, category_id=snippet.get("categoryId"),
        privacy=status.get("privacyStatus", "private"), made_for_kids=bool(status.get("madeForKids")),
        synthetic_media=False, language=lang[:10] if lang else None, notify_subscribers=False,
        published_at=_when(snippet["publishedAt"]))


def import_recent(session: Session, account: YoutubeAccount, token: str) -> int:
    """Cria publicações `imported` dos últimos vídeos ainda não conhecidas. Devolve quantas criou."""
    api = clients.youtube()
    ids = list(dict.fromkeys(api.recent_upload_ids(token, IMPORT_LIMIT)))
    if not ids:
        return 0
    known = set(session.scalars(select(YoutubePublication.external_id).where(
        YoutubePublication.account_id == account.id, YoutubePublication.external_id.in_(ids))).all())
    missing = [i for i in ids if i not in known]
    if not missing:
        return 0
    now = utcnow()
    videos = api.videos_info(token, missing)
    for video in videos:
        session.add(_pub(account, video, now))
    session.flush()
    return len(videos)
