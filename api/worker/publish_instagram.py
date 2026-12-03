"""Instagram pelo worker local: sobe a mídia ao R2, agenda no `publisher/`, sincroniza resultados e
mantém o token das contas (Instagram Login)."""

import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.contents.models import Content, Scene
from app.core import clients, crypto, ffmpeg
from app.core.external import AuthRevoked, ExternalError
from app.core.storage import LocalStorage
from app.publications import accounts, state
from app.publications.models import InstagramAccount, InstagramPublication
from app.publications.state import utcnow

log = logging.getLogger(__name__)

LEASE = timedelta(minutes=30)  # um arquivo grande no R2
RENEW_BEFORE = timedelta(days=15)
RENEW_EVERY = timedelta(days=1)
RETRY_ACCOUNT_S = 3600
RESULTS_INTERVAL_S = 60

_last: dict[str, float] = {}  # freios em memória (por processo)


def _due(key: str, interval: float) -> bool:
    now = time.monotonic()
    if key in _last and now - _last[key] < interval:
        return False
    _last[key] = now
    return True


def reset_throttles() -> None:
    _last.clear()


# ---------- contas ----------


def _needs_push(a: InstagramAccount) -> bool:
    return a.publisher_synced_at is None or (
        a.token_refreshed_at is not None and a.publisher_synced_at < a.token_refreshed_at)


def maintain_accounts(session: Session) -> None:
    """Expirado -> desativa; faltando < 15 dias -> renova (no máx. 1x/dia) e reenvia ao publisher."""
    ids = session.scalars(select(InstagramAccount.id).where(InstagramAccount.is_active.is_(True),
                                                            InstagramAccount.access_token.is_not(None))).all()
    for account_id in ids:
        try:
            a = session.get(InstagramAccount, account_id)
            now = utcnow()
            if a.token_expires_at and a.token_expires_at <= now:
                state.disconnect_account(session, "instagram", a, "token do Instagram expirado")
                session.commit()
                continue
            expiring = a.token_expires_at is None or a.token_expires_at < now + RENEW_BEFORE
            stale = a.token_refreshed_at is None or a.token_refreshed_at <= now - RENEW_EVERY
            if expiring and stale and _due(f"renew:{a.id}", RETRY_ACCOUNT_S):
                try:
                    long = clients.instagram().refresh(crypto.decrypt(a.access_token))
                except AuthRevoked as e:
                    state.disconnect_account(session, "instagram", a, str(e))
                    session.commit()
                    continue
                a.access_token = crypto.encrypt(long.access_token)
                a.token_refreshed_at = utcnow()
                a.token_expires_at = a.token_refreshed_at + timedelta(seconds=long.expires_in)
                a.publisher_synced_at = None
                session.commit()
                _last.pop(f"push:{a.id}", None)
            if _needs_push(a) and clients.publisher_configured() and _due(f"push:{a.id}", RETRY_ACCOUNT_S):
                accounts.push_to_publisher(session, a)
        except Exception:  # noqa: BLE001  (uma conta com problema não para o worker)
            session.rollback()
            log.exception("conta instagram %s: falha na manutenção do token", account_id)


# ---------- envio ----------


def _media(session: Session, storage: LocalStorage, content: Content, media_type: str) -> list[tuple[Path, str]]:
    """(arquivo local, content-type) na ordem do post. Imagens vão em JPEG (único formato aceito pelo Instagram)."""
    if content.type == "video":
        return [(storage.local_path(content.output_key), "video/mp4")]
    scenes = session.scalars(select(Scene).where(Scene.content_id == content.id).order_by(Scene.position)).all()
    if media_type != "carousel":
        scenes = scenes[:1]
    out = []
    for s in scenes:
        jpg = storage.local_path(f"contents/{content.uid}/publish/{s.position:02d}.jpg")
        out.append((ffmpeg.to_jpeg(storage.local_path(s.output_key), jpg), "image/jpeg"))
    return out


def process(session: Session, storage: LocalStorage, p: InstagramPublication) -> None:
    """`p` já reservada (`uploading`). Erros sobem para o chamador (backoff)."""
    account = session.get(InstagramAccount, p.account_id)
    if not account.is_active or (account.token_expires_at and account.token_expires_at <= utcnow()):
        state.register_error(p, f"{state.RECONNECT}: conta inativa ou token expirado", permanent=True)
        return
    if _needs_push(account):
        accounts.push_to_publisher(session, account)
    content = session.get(Content, p.content_id)
    keys = []
    for n, (path, mime) in enumerate(_media(session, storage, content, p.media_type)):
        key = f"ig/{p.uid}/{n}.{'mp4' if mime == 'video/mp4' else 'jpg'}"
        p.next_attempt_at = utcnow() + LEASE
        session.commit()
        clients.bucket().upload(path, key, mime)
        keys.append(key)
    p.remote_id = p.uid  # gravado antes do POST: se a resposta se perder, cancelar/editar sabem disso
    session.commit()
    when = p.scheduled_at.replace(tzinfo=UTC).isoformat(timespec="seconds") if p.scheduled_at else None
    try:
        res = clients.publisher().create_post({
            "id": p.uid, "ig_user_id": account.ig_user_id, "media_type": p.media_type, "caption": p.caption,
            "share_to_feed": bool(p.share_to_feed), "cover_offset_ms": p.cover_offset_ms, "r2_keys": keys,
            "scheduled_at": when})
    except ExternalError as e:
        if e.status in (400, 401):  # recusado: com certeza não está lá
            p.remote_id = None
            session.commit()
        raise
    p.media_urls = res.get("media_urls")
    p.sent_at = utcnow()
    p.status = "scheduled"
    p.error = None
    p.next_attempt_at = None


# ---------- resultados ----------


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return d.astimezone(UTC).replace(tzinfo=None) if d.tzinfo else d


def sync_results(session: Session) -> None:
    """`GET /results` -> grava -> `POST /results/ack` (o publisher apaga a linha)."""
    m = InstagramPublication
    waiting = session.scalar(select(m.id).where(m.remote_id.is_not(None), or_(
        m.status.in_(("scheduled", "queued", "uploading")),
        and_(m.status == "failed", m.sent_at.is_(None)))).limit(1))  # failed sem confirmação: pode estar lá
    if waiting is None or not _due("results", RESULTS_INTERVAL_S):
        return
    api = clients.publisher()
    results = api.results()
    ids = []
    for r in results:
        p = session.scalar(select(InstagramPublication).where(InstagramPublication.uid == r["id"])
                           .with_for_update().execution_options(populate_existing=True))
        ids.append(r["id"])
        if p is None:
            log.warning("publisher devolveu resultado de publicação desconhecida: %s %s", r["id"], r.get("status"))
            continue
        p.last_synced_at = utcnow()
        p.external_id = r.get("external_id") or p.external_id
        p.external_url = r.get("external_url") or p.external_url
        if r["status"] == "published":
            p.published_at = _parse(r.get("published_at")) or utcnow()
        if p.status == "canceled":  # cancelamento é final; fica o registro do que aconteceu
            p.error = f"publisher: {r['status']} apesar do cancelamento"
        else:
            p.status = r["status"]
            p.error = r.get("error")
            p.next_attempt_at = None
            p.sent_at = p.sent_at or p.last_synced_at
    session.commit()
    if ids:
        api.ack(ids)
