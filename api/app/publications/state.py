"""Máquina de estados das publicações (contrato 3.6). Usado pela API e pelo worker.

waiting_content -> awaiting_approval (required) | queued (auto) -> uploading -> scheduled | published | failed.
Sem coluna de `approval`: publicação `auto` nasce com `approved_at == created_at`; na `required`, `approved_at`
fica null até o release (e volta a null se o conteúdo renderizar de novo).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.contents.models import Content
from app.publications.models import MODELS, InstagramPublication, YoutubePublication

MAX_ATTEMPTS = 5
BACKOFF_MIN = (1, 5, 30, 30)
FINAL_PREFIX = "final:"
RECONNECT = "reconectar conta"

Publication = YoutubePublication | InstagramPublication


def utcnow() -> datetime:
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)  # datetime(3)


def is_auto(p: Publication) -> bool:
    return p.approved_at is not None and p.approved_at == p.created_at


def maybe_sent(p: Publication) -> bool:
    """A rede (ou o publisher) já recebeu, ou pode ter recebido, a publicação."""
    if p.external_id:
        return True
    if isinstance(p, YoutubePublication):
        return (p.upload_session_url or "").startswith(FINAL_PREFIX)
    return p.sent_at is not None or p.remote_id is not None


def leased(p: Publication) -> bool:
    """Um worker está enviando agora."""
    return p.status == "uploading" and p.next_attempt_at is not None and p.next_attempt_at > utcnow()


def content_ready(session: Session, p: Publication) -> bool:
    ids = [i for i in (p.content_id, p.thumbnail_content_id) if i is not None]
    statuses = session.scalars(select(Content.status).where(Content.id.in_(ids))).all()
    return len(statuses) == len(ids) and all(s == "rendered" for s in statuses)


def sync(session: Session, p: Publication) -> None:
    """Ajusta o status de uma publicação ao estado do conteúdo (e da thumb)."""
    if p.status not in ("waiting_content", "awaiting_approval", "queued", "uploading"):
        return
    ready = content_ready(session, p)
    if p.status == "waiting_content":
        if ready:
            p.status = "queued" if p.approved_at else "awaiting_approval"
        return
    if ready or leased(p) or maybe_sent(p):
        return
    # voltou a renderizar antes do envio
    p.status = "waiting_content"
    p.next_attempt_at = None
    p.attempts = 0
    p.error = None
    if isinstance(p, YoutubePublication):
        p.upload_session_url = None  # upload parcial é do arquivo antigo (não cria vídeo)
        p.thumbnail_set_at = None
    if not is_auto(p):
        p.approved_at = None


def sync_content(session: Session, content_id: int) -> None:
    """Chamado quando o status do conteúdo muda: publicações dele e as que o usam como thumb."""
    session.flush()
    for model in MODELS.values():
        q = select(model).where(or_(model.content_id == content_id, model.thumbnail_content_id == content_id))
        for p in session.scalars(q.with_for_update().execution_options(populate_existing=True)):
            sync(session, p)
    session.flush()


def register_error(p: Publication, message: str, permanent: bool = False) -> None:
    p.attempts += 1
    p.error = message[:2000]
    if permanent or p.attempts >= MAX_ATTEMPTS:
        p.status = "failed"
        p.next_attempt_at = None
    else:
        p.status = "queued"
        p.next_attempt_at = utcnow() + timedelta(minutes=BACKOFF_MIN[p.attempts - 1])


def disconnect_account(session: Session, network: str, account, reason: str) -> None:
    """Conta sem credencial válida: desativa e falha o que ainda não foi enviado."""
    account.is_active = False
    session.flush()
    model = MODELS[network]
    q = select(model).where(model.account_id == account.id,
                            model.status.in_(("waiting_content", "awaiting_approval", "queued", "uploading")))
    for p in session.scalars(q.with_for_update().execution_options(populate_existing=True)):
        p.status = "failed"
        p.next_attempt_at = None
        p.error = f"{RECONNECT}: {reason}"[:2000]
    session.flush()
