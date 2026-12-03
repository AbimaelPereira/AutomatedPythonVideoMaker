"""Máquina de estados das publicações (contrato 3.6). Usado pela API e pelo worker.

waiting_content -> awaiting_approval (required) | queued (auto) -> uploading -> scheduled | published | failed.
`approved_at` é gravado quando a publicação entra em `queued` (`auto`) ou no release (`required`); na
`required` volta a null se o conteúdo renderizar de novo.

Instagram com `remote_id` sem `sent_at` = envio não confirmado (pode estar no publisher): só sai de
`waiting_content`, é editado ou reenviado depois do DELETE no publisher (`remote.py`).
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
WARNING = "aviso: "  # `error` de publicação que seguiu apesar de uma falha
MAYBE_PUBLISHED = "conferir no Instagram"  # trecho do `error` do publisher quando o `media_publish` foi tentado

Publication = YoutubePublication | InstagramPublication


def utcnow() -> datetime:
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)  # datetime(3)


def maybe_sent(p: Publication) -> bool:
    """A rede (ou o publisher) já recebeu, ou pode ter recebido, a publicação."""
    if p.external_id:
        return True
    if isinstance(p, YoutubePublication):
        return (p.upload_session_url or "").startswith(FINAL_PREFIX)
    return p.sent_at is not None


def unconfirmed(p: Publication) -> bool:
    """Instagram: o `POST /posts` foi tentado e não confirmado."""
    return isinstance(p, InstagramPublication) and p.remote_id is not None and p.sent_at is None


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
    if p.status == "waiting_content" and unconfirmed(p):
        return  # o envio anterior precisa ser cancelado no publisher antes
    ready = content_ready(session, p)
    if p.status == "waiting_content":
        if ready and p.approval == "auto":
            p.status = "queued"
            p.approved_at = p.approved_at or utcnow()
        elif ready:
            p.status = "awaiting_approval"
        return
    if ready or maybe_sent(p) or (leased(p) and isinstance(p, YoutubePublication)):
        return
    # voltou a renderizar antes do envio. No Instagram vale mesmo durante o envio: o worker relê antes do POST;
    # se o POST pode estar em curso, a trava fica até ele terminar (só então o publisher é cancelado).
    in_flight = unconfirmed(p) and leased(p)
    p.status = "waiting_content"
    if not in_flight:
        p.next_attempt_at = None
    p.attempts = 0
    p.error = None
    if isinstance(p, YoutubePublication):
        p.upload_session_url = None  # upload parcial é do arquivo antigo (não cria vídeo)
        p.thumbnail_set_at = None
    if p.approval == "required":
        p.approved_at = None


def sync_content(session: Session, content_id: int) -> None:
    """Chamado quando o status do conteúdo muda: publicações dele e as que o usam como thumb."""
    session.flush()
    for model in MODELS.values():
        q = select(model).where(or_(model.content_id == content_id, model.thumbnail_content_id == content_id))
        for p in session.scalars(q.with_for_update().execution_options(populate_existing=True)):
            sync(session, p)
    session.flush()


def finish_uploaded(p: YoutubePublication) -> None:
    """Status final de um vídeo que já está no YouTube."""
    p.next_attempt_at = None
    if p.scheduled_at and p.scheduled_at > utcnow():
        p.status = "scheduled"
    else:
        p.status = "published"
        p.published_at = utcnow()


def give_up(p: Publication, message: str) -> None:
    """Sem mais tentativas. Vídeo já enviado não vira `failed`: segue, com a falha como aviso."""
    if isinstance(p, YoutubePublication) and p.external_id:
        finish_uploaded(p)
        p.error = f"{WARNING}thumbnail/playlist não aplicadas: {message}"[:2000]
    else:
        p.status = "failed"
        p.next_attempt_at = None
        p.error = message[:2000]


def register_error(p: Publication, message: str, permanent: bool = False) -> None:
    p.attempts += 1
    p.error = message[:2000]
    if permanent or p.attempts >= MAX_ATTEMPTS:
        give_up(p, message)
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
        give_up(p, f"{RECONNECT}: {reason}")
    session.flush()
