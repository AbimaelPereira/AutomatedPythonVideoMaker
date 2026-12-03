"""Instagram pelo worker local: sobe a mídia ao R2, agenda no `publisher/`, sincroniza resultados e
mantém o token das contas (Instagram Login)."""

import logging
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.contents.models import Content, Scene
from app.core import clients, crypto, ffmpeg
from app.core.external import AuthRevoked, ExternalError
from app.core.storage import LocalStorage
from app.publications import accounts, remote, state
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


def _own(session: Session, p: InstagramPublication, lease: datetime) -> bool:
    """Relê (travando a linha): a publicação segue em `uploading` com a trava deste envio?"""
    session.refresh(p, with_for_update=True)
    return p.status == "uploading" and p.next_attempt_at == lease


def _renew(session: Session, p: InstagramPublication, lease: datetime) -> datetime | None:
    """Renova a trava; None = cancelada, refeita ou retomada por outro worker enquanto enviava."""
    if not _own(session, p, lease):
        _abandon(session, p, lease)
        return None
    p.next_attempt_at = new = utcnow() + LEASE
    session.commit()
    return new


def _abandon(session: Session, p: InstagramPublication, lease: datetime, posted_id: str | None = None) -> None:
    """Larga um envio que deixou de valer (`p` recém-relida). `posted_id` = o POST pode ter chegado."""
    if p.status == "waiting_content" and (posted_id is None or p.remote_id == posted_id):
        if p.next_attempt_at == lease:
            p.next_attempt_at = None  # `flush_stale` cancela o que tiver ficado no publisher
    elif posted_id is not None:
        try:
            clients.publisher().delete_post(posted_id)
        except Exception as e:  # noqa: BLE001
            log.error("publicação %s: não cancelou o envio descartado %s: %s", p.uid, posted_id, e)
    session.commit()


def process(session: Session, storage: LocalStorage, p: InstagramPublication) -> None:
    """`p` já reservada (`uploading`). Erros sobem para o chamador (backoff).

    Cada `POST /posts` usa um id novo (`<uid>-<sufixo>`, também nas chaves do R2); o anterior não confirmado
    é cancelado antes."""
    lease = p.next_attempt_at
    account = session.get(InstagramAccount, p.account_id)
    if not account.is_active or (account.token_expires_at and account.token_expires_at <= utcnow()):
        state.register_error(p, f"{state.RECONNECT}: conta inativa ou token expirado", permanent=True)
        return
    if state.unconfirmed(p):
        remote.cancel_unconfirmed(p)
        if p.status != "uploading":  # 409: o anterior está sendo publicado
            return
        session.commit()
    if _needs_push(account):
        accounts.push_to_publisher(session, account)
    api = clients.publisher()  # sem configuração falha aqui, antes de marcar envio
    post_id = f"{p.uid}-{secrets.token_hex(6)}"
    content = session.get(Content, p.content_id)
    keys = []
    try:
        for n, (path, mime) in enumerate(_media(session, storage, content, p.media_type)):
            key = f"ig/{post_id}/{n}.{'mp4' if mime == 'video/mp4' else 'jpg'}"
            if (lease := _renew(session, p, lease)) is None:
                return
            clients.bucket().upload(path, key, mime)
            keys.append(key)
    except Exception:
        if not _own(session, p, lease):
            _abandon(session, p, lease)
            return
        raise
    if (lease := _renew(session, p, lease)) is None:  # o upload pode ter demorado mais que a trava
        return
    p.remote_id = post_id  # gravado antes do POST: se a resposta se perder, o próximo passo cancela
    session.commit()
    when = p.scheduled_at.replace(tzinfo=UTC).isoformat(timespec="seconds") if p.scheduled_at else None
    try:
        res = api.create_post({
            "id": post_id, "ig_user_id": account.ig_user_id, "media_type": p.media_type, "caption": p.caption,
            "share_to_feed": bool(p.share_to_feed), "cover_offset_ms": p.cover_offset_ms, "r2_keys": keys,
            "scheduled_at": when})
    except Exception as e:
        if not _own(session, p, lease):
            _abandon(session, p, lease, post_id)
            return
        if isinstance(e, ExternalError) and e.status in (400, 401):  # recusado: com certeza não está lá
            p.remote_id = None
            session.commit()
        raise
    if not _own(session, p, lease):
        _abandon(session, p, lease, post_id)
        return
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
        m.status.in_(("scheduled", "queued", "uploading", "waiting_content")),
        and_(m.status == "failed", m.sent_at.is_(None)))).limit(1))  # failed sem confirmação: pode estar lá
    if waiting is None or not _due("results", RESULTS_INTERVAL_S):
        return
    api = clients.publisher()
    results = api.results()
    ids = []
    for r in results:
        p = session.scalar(select(m).where(m.remote_id == r["id"])
                           .with_for_update().execution_options(populate_existing=True))
        ids.append(r["id"])
        maybe = r["status"] == "failed" and state.MAYBE_PUBLISHED in (r.get("error") or "")
        if p is None:
            log.warning("publisher devolveu resultado de envio desconhecido: %s %s", r["id"], r.get("status"))
            old = session.scalar(select(m).where(m.uid == r["id"].split("-")[0]))
            if old is not None and (r["status"] == "published" or maybe):
                what = r.get("external_url") or r.get("error") or r["id"]
                old.error = f"{state.WARNING}resultado de um envio descartado: {what}"[:2000]
            continue
        # envio antigo falhou sem chance de ter publicado: nada a cancelar, segue para o novo. Se pode ter
        # publicado, a publicação fica `failed` com o aviso (abaixo) e nada é reenviado.
        if p.status == "waiting_content" and r["status"] == "failed" and not maybe:
            p.remote_id = p.next_attempt_at = p.error = None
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
