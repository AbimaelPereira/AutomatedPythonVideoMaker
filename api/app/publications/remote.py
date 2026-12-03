"""Cancelamento no publisher de envios do Instagram não confirmados."""

import logging
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import clients
from app.core.external import ExternalError
from app.publications import state
from app.publications.models import InstagramPublication

log = logging.getLogger(__name__)

RETRY = timedelta(minutes=1)
ALREADY_PUBLISHING = f"{state.WARNING}o publisher já publicou ou tentou publicar o envio anterior; aguardando resultado"


def cancel_unconfirmed(p: InstagramPublication) -> None:
    """`DELETE /posts/{remote_id}`. 409 = publicado, em publicação ou `failed` que pode ter publicado: passa a
    `scheduled` e espera o resultado (`GET /results`), sem reenviar.
    Outras falhas sobem. O id cancelado nunca é reutilizado (o publisher mantém a lápide)."""
    try:
        clients.publisher().delete_post(p.remote_id)
    except ExternalError as e:
        if e.status != 409:
            raise
        p.status = "scheduled"
        p.sent_at = state.utcnow()
        p.next_attempt_at = None
        p.error = ALREADY_PUBLISHING
        return
    p.remote_id = None
    p.media_urls = None


def flush_stale(session: Session, content_id: int | None = None) -> None:
    """Publicações que voltaram a `waiting_content` com envio não confirmado: cancela e libera. Faz commit."""
    m = InstagramPublication
    due = or_(m.next_attempt_at.is_(None), m.next_attempt_at <= state.utcnow())
    q = select(m.id).where(m.status == "waiting_content", m.remote_id.is_not(None), m.sent_at.is_(None), due)
    if content_id is not None:
        q = q.where(m.content_id == content_id)
    for pub_id in session.scalars(q).all():
        p = session.scalar(select(m).where(m.id == pub_id).with_for_update().execution_options(populate_existing=True))
        if p.status == "waiting_content" and state.unconfirmed(p):
            try:
                cancel_unconfirmed(p)
            except Exception as e:  # noqa: BLE001  (publisher fora do ar ou sem configuração: tenta depois)
                log.warning("publicação %s: envio anterior não cancelado: %s", pub_id, e)
                p.next_attempt_at = state.utcnow() + RETRY
                p.error = f"aguardando cancelar o envio anterior no publisher: {e}"[:2000]
            else:
                if p.status == "waiting_content":
                    p.next_attempt_at = None
                    p.error = None
                    state.sync(session, p)
        session.commit()
