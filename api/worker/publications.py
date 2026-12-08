"""`tick()`: uma volta das publicações, chamada pelo worker depois dos jobs de render.

Cada volta envia no máximo uma publicação por rede (YouTube limitado por tempo) e sincroniza o resto."""

import logging
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

import app.brands.models  # noqa: F401  (metadata completo p/ FKs)
import app.users.models  # noqa: F401
from app.core.config import settings
from app.core.external import AuthRevoked
from app.core.storage import LocalStorage
from app.publications import remote, state
from app.publications.models import ACCOUNTS, MODELS, InstagramPublication, YoutubePublication
from app.publications.state import utcnow
from worker import publish_instagram, publish_youtube

log = logging.getLogger(__name__)

PROCESSORS = {"youtube": publish_youtube, "instagram": publish_instagram}
POSTPONE = timedelta(minutes=1)


def _only(q, model, content_id: int | None):
    return q if content_id is None else q.where(model.content_id == content_id)


def _promote(session: Session, content_id: int | None) -> None:
    """Rede de segurança: `waiting_content` cujo conteúdo (e thumb) já renderizou."""
    for model in MODELS.values():
        q = _only(select(model).where(model.status == "waiting_content"), model, content_id)
        for p in session.scalars(q.with_for_update(skip_locked=True).execution_options(populate_existing=True)):
            state.sync(session, p)
    session.commit()


def _claim(session: Session, network: str, content_id: int | None):
    """`queued` vencida (ou `uploading` com trava vencida/devolvida) -> `uploading` com trava."""
    model = MODELS[network]
    now = utcnow()
    queued = and_(model.status == "queued", or_(model.next_attempt_at.is_(None), model.next_attempt_at <= now))
    resumable = and_(model.status == "uploading", or_(model.next_attempt_at.is_(None), model.next_attempt_at <= now))
    q = _only(select(model).where(or_(queued, resumable)), model, content_id)
    if model is YoutubePublication:  # importado (source='imported') nunca é enviado
        q = q.where(model.source == "api")
    if model is InstagramPublication:
        horizon = now + timedelta(days=settings.PUBLISHER_WINDOW_DAYS)
        q = q.where(or_(model.scheduled_at.is_(None), model.scheduled_at <= horizon))
    q = q.order_by((model.status == "uploading").desc(), model.scheduled_at, model.id).limit(1)
    p = session.scalar(q.with_for_update(skip_locked=True).execution_options(populate_existing=True))
    if p is None:
        session.rollback()
        return None
    if not p.external_id and not state.content_ready(session, p):  # refazendo: não envia arquivo pela metade
        p.status = "queued"
        p.next_attempt_at = None
        state.sync(session, p)
        if p.status == "queued":
            p.next_attempt_at = now + POSTPONE
        session.commit()
        return None
    p.status = "uploading"
    p.next_attempt_at = now + publish_youtube.LEASE
    session.commit()
    return p


def _fail(session: Session, network: str, pub_id: int, error: Exception) -> None:
    session.rollback()
    model = MODELS[network]
    p = session.get(model, pub_id, populate_existing=True)
    if isinstance(error, AuthRevoked):
        state.disconnect_account(session, network, session.get(ACCOUNTS[network], p.account_id), str(error))
    else:
        state.register_error(p, f"{type(error).__name__}: {error}")
    session.commit()


def _send_one(session: Session, storage: LocalStorage, network: str, content_id: int | None) -> bool:
    p = _claim(session, network, content_id)
    if p is None:
        return False
    pub_id = p.id
    try:
        PROCESSORS[network].process(session, storage, p)
        session.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("publicação %s %s: %s", network, pub_id, e)
        _fail(session, network, pub_id, e)
    return True


def _check_youtube(session: Session, content_id: int | None) -> None:
    m = YoutubePublication
    now = utcnow()
    q = select(m.id).where(m.source == "api", m.status == "scheduled", m.scheduled_at <= now,
                           or_(m.last_synced_at.is_(None), m.last_synced_at <= now - publish_youtube.CHECK_INTERVAL))
    for pub_id in session.scalars(_only(q, m, content_id).limit(20)).all():
        try:
            publish_youtube.check_scheduled(session, session.get(m, pub_id, populate_existing=True))
            session.commit()
        except Exception as e:  # noqa: BLE001  (o vídeo já está agendado: só registra e confere depois)
            session.rollback()
            p = session.get(m, pub_id, populate_existing=True)
            p.last_synced_at = utcnow()
            if not (p.error or "").startswith(state.WARNING):
                p.error = f"{type(e).__name__}: {e}"[:2000]
            if isinstance(e, AuthRevoked):
                state.disconnect_account(session, "youtube", session.get(ACCOUNTS["youtube"], p.account_id), str(e))
            session.commit()


def tick(session: Session, storage: LocalStorage | None = None, content_id: int | None = None) -> bool:
    """True se enviou (ou tentou enviar) algo: há mais trabalho possível sem esperar. Nunca levanta."""
    storage = storage or LocalStorage()
    worked = False
    steps = [
        ("cancelar envios antigos", lambda: remote.flush_stale(session, content_id)),
        ("promover", lambda: _promote(session, content_id)),
        ("contas instagram", lambda: publish_instagram.maintain_accounts(session)),
        ("youtube", lambda: _send_one(session, storage, "youtube", content_id)),
        ("instagram", lambda: _send_one(session, storage, "instagram", content_id)),
        ("conferir youtube", lambda: _check_youtube(session, content_id)),
        ("resultados instagram", lambda: publish_instagram.sync_results(session)),
    ]
    try:
        session.commit()
        session.expire_all()  # a sessão do worker vive muito: relê o que a API mudou
    except Exception:  # noqa: BLE001
        session.rollback()
    for name, step in steps:
        try:
            worked = bool(step()) or worked
        except Exception:  # noqa: BLE001  (publicação nunca derruba o render)
            session.rollback()
            log.exception("publicações: falha em %s", name)
    return worked
