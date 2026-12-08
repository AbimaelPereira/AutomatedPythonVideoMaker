"""Publicações vistas pela API: criar, listar, editar, cancelar e liberar."""

import logging
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ulid import ULID

from app.contents.models import Content, Scene
from app.core import clients
from app.core.auth import Principal
from app.core.external import ExternalError
from app.publications import remote, state
from app.publications.models import ACCOUNTS, MODELS
from app.publications.rules import format_error
from app.publications.schemas import (
    InstagramOut, InstagramPatch, InstagramSpec, PublicationList, PublicationSummary, YoutubeOut, YoutubePatch,
    YoutubeSpec,
)

log = logging.getLogger(__name__)

PATCHABLE = ("waiting_content", "awaiting_approval", "queued")


def _422(msg: str) -> HTTPException:
    return HTTPException(422, msg)


def _to_utc(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    v = v.astimezone(UTC).replace(tzinfo=None)
    return v.replace(microsecond=v.microsecond // 1000 * 1000)


def pick_account(session: Session, brand_id: int, network: str, account_id: int | None):
    """Conta ativa da marca; sem `account_id`, a única ativa."""
    model = ACCOUNTS[network]
    q = select(model).where(model.brand_id == brand_id, model.is_active.is_(True))
    if account_id is not None:
        account = session.scalar(q.where(model.id == account_id))
        if account is None:
            raise _422(f"{network}: conta {account_id} não existe, está inativa ou é de outra marca")
        return account
    found = session.scalars(q.limit(2)).all()
    if len(found) != 1:
        raise _422(f"{network}: a marca tem {'nenhuma' if not found else 'mais de uma'} conta ativa; informe account_id")
    return found[0]


def _schedule_error(scheduled_at: datetime | None, privacy: str) -> str | None:
    """`publishAt` do YouTube sempre torna o vídeo público."""
    if scheduled_at is not None and scheduled_at > state.utcnow() and privacy != "public":
        return f"youtube: agendamento publica como `public`; informe privacy=public (efetivo: {privacy})"
    return None


def prepare_spec(session: Session, brand_id: int, network: str, spec: YoutubeSpec | InstagramSpec) -> dict:
    """Valida conta e agenda; devolve as colunas da publicação (menos conteúdo, thumb e estado)."""
    account = pick_account(session, brand_id, network, spec.account_id)
    when = _to_utc(spec.scheduled_at)
    cols: dict = {"account_id": account.id, "scheduled_at": when}
    if isinstance(spec, InstagramSpec):
        return {**cols, "media_type": spec.media_type, "caption": spec.caption,
                "share_to_feed": spec.share_to_feed, "cover_offset_ms": spec.cover_offset_ms}
    privacy = spec.privacy or account.default_privacy
    if msg := _schedule_error(when, privacy):
        raise _422(msg)
    return {**cols, "privacy": privacy, "title": spec.title, "description": spec.description, "tags": spec.tags,
            "category_id": spec.category_id or account.default_category_id, "made_for_kids": spec.made_for_kids,
            "synthetic_media": spec.synthetic_media, "language": spec.language, "playlist_id": spec.playlist_id,
            "notify_subscribers": spec.notify_subscribers}


def default_title(title: str) -> str:
    return title.replace("<", "").replace(">", "")[:100].strip() or "video"


def add_publication(session: Session, content: Content, network: str, cols: dict, approval: str,
                    thumbnail_id: int | None):
    """Grava a publicação já no status que o conteúdo permite (sem commit)."""
    cols = dict(cols)
    if network == "youtube" and not cols.get("title"):
        cols["title"] = default_title(content.title)
    p = MODELS[network](uid=str(ULID()), content_id=content.id, thumbnail_content_id=thumbnail_id,
                        status="waiting_content", approval=approval, attempts=0, created_at=state.utcnow(), **cols)
    session.add(p)
    session.flush()
    state.sync(session, p)
    session.flush()
    return p


# ---------- endpoints ----------


def _content(session: Session, principal: Principal, uid: str) -> Content:
    c = session.scalar(select(Content).where(Content.uid == uid, Content.brand_id == principal.brand.id))
    if c is None:
        raise HTTPException(404, "Conteúdo não encontrado")
    return c


def _auto_thumbnail(session: Session, content: Content) -> Content | None:
    """Filho criado pelo campo `thumbnail` do POST: nasce na mesma transação, é o filho mais antigo."""
    if not (content.request or {}).get("thumbnail"):
        return None
    return session.scalar(select(Content).where(Content.parent_id == content.id).order_by(Content.id).limit(1))


def _thumbnail_id(session: Session, content: Content, value: str | None, explicit: bool) -> int | None:
    if value is None:
        return None
    if value == "auto":
        child = _auto_thumbnail(session, content)
        if child is None and explicit:
            raise _422("youtube.thumbnail=auto: o conteúdo não foi criado com o campo `thumbnail`")
        return child.id if child else None
    child = session.scalar(select(Content).where(Content.uid == value, Content.parent_id == content.id,
                                                 Content.type == "image"))
    if child is None:
        raise _422("youtube.thumbnail: não é um filho image deste conteúdo")
    return child.id


def _scene_count(session: Session, content: Content) -> int:
    return session.scalar(select(func.count()).select_from(Scene).where(Scene.content_id == content.id))


def create(session: Session, principal: Principal, uid: str, network: str, spec, approval: str):
    content = _content(session, principal, uid)
    media_type = getattr(spec, "media_type", None)
    if msg := format_error(network, media_type, content.type, _scene_count(session, content)):
        raise _422(msg)
    cols = prepare_spec(session, principal.brand.id, network, spec)
    thumb = None
    if network == "youtube":
        thumb = _thumbnail_id(session, content, spec.thumbnail, "thumbnail" in spec.model_fields_set)
    p = add_publication(session, content, network, cols, approval, thumb)
    session.commit()
    return _out(session, p)


def _uids(session: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return dict(session.execute(select(Content.id, Content.uid).where(Content.id.in_(ids))).all())


def _out(session: Session, p):
    uids = _uids(session, {i for i in (p.content_id, p.thumbnail_content_id) if i})
    cls = YoutubeOut if p.network == "youtube" else InstagramOut
    extra = {"network": p.network, "content_uid": uids.get(p.content_id),
             "thumbnail_uid": uids.get(p.thumbnail_content_id)}
    return cls(**{f: extra[f] if f in extra else getattr(p, f) for f in cls.model_fields})


def _of_content(session: Session, content_id: int, network: str) -> list:
    model = MODELS[network]
    return list(session.scalars(select(model).where(model.content_id == content_id).order_by(model.id)))


def _listing(session: Session, content: Content) -> PublicationList:
    return PublicationList(**{n: [_out(session, p) for p in _of_content(session, content.id, n)] for n in MODELS})


def list_publications(session: Session, principal: Principal, uid: str) -> PublicationList:
    return _listing(session, _content(session, principal, uid))


def summaries(session: Session, content_id: int) -> list[PublicationSummary]:
    return [PublicationSummary(network=n, uid=p.uid, status=p.status)
            for n in MODELS for p in _of_content(session, content_id, n)]


def _locked(session: Session, content: Content, network: str, pub_uid: str):
    model = MODELS[network]
    p = session.scalar(select(model).where(model.uid == pub_uid, model.content_id == content.id)
                       .with_for_update().execution_options(populate_existing=True))
    if p is None:
        raise HTTPException(404, "Publicação não encontrada")
    return p


def patch(session: Session, principal: Principal, uid: str, network: str, pub_uid: str,
          body: YoutubePatch | InstagramPatch):
    content = _content(session, principal, uid)
    p = _locked(session, content, network, pub_uid)
    future = p.scheduled_at is not None and p.scheduled_at > state.utcnow()
    if p.status not in PATCHABLE or state.maybe_sent(p) or (p.status == "queued" and not future):
        raise HTTPException(409, "Publicação não pode mais ser alterada")
    changes = {f: getattr(body, f) for f in body.model_fields_set}
    if "scheduled_at" in changes:
        changes["scheduled_at"] = _to_utc(changes["scheduled_at"])
    if "account_id" in changes:
        pick_account(session, principal.brand.id, network, changes["account_id"])
    if network == "youtube":
        if "thumbnail" in changes:
            changes["thumbnail_content_id"] = _thumbnail_id(session, content, changes.pop("thumbnail"), True)
        msg = _schedule_error(changes.get("scheduled_at", p.scheduled_at), changes.get("privacy", p.privacy))
        if msg:
            raise _422(msg)
    elif "media_type" in changes:
        if msg := format_error(network, changes["media_type"], content.type, _scene_count(session, content)):
            raise _422(msg)
    if state.unconfirmed(p):  # o publisher não aplica edição: cancela o envio anterior antes
        try:
            remote.cancel_unconfirmed(p)
        except (ExternalError, RuntimeError) as e:
            session.rollback()
            raise HTTPException(502, str(e))
        if p.status == "scheduled":
            session.commit()
            raise HTTPException(409, "O publisher já publicou ou tentou publicar o envio anterior: aguarde o resultado")
        p.error = None
        p.next_attempt_at = None
    for k, v in changes.items():
        setattr(p, k, v)
    if network == "youtube":
        p.upload_session_url = None  # sessão parcial levaria os metadados antigos
    session.flush()
    state.sync(session, p)
    session.commit()
    return _out(session, p)


def cancel(session: Session, principal: Principal, uid: str, network: str, pub_uid: str):
    content = _content(session, principal, uid)
    p = _locked(session, content, network, pub_uid)
    if p.status == "canceled":
        return _out(session, p)
    if p.status == "published" or state.leased(p):
        raise HTTPException(409, "Publicação já publicada ou em envio")
    if network == "youtube" and state.maybe_sent(p):
        raise HTTPException(409, "Vídeo já enviado ao YouTube")
    if network == "instagram" and p.remote_id and p.status == "failed" and p.sent_at:
        # resultado já conhecido: cancela só aqui (o `error` fica); o ack apaga a linha se ela ainda existir
        try:
            clients.publisher().ack([p.remote_id])
        except (ExternalError, RuntimeError) as e:
            log.warning("publicação %s: ack no cancelamento falhou: %s", p.uid, e)
    elif network == "instagram" and p.remote_id:
        try:
            clients.publisher().delete_post(p.remote_id)
        except ExternalError as e:
            session.rollback()
            if e.status == 409:
                raise HTTPException(409, "O publisher já publicou ou tentou publicar: aguarde o resultado")
            raise HTTPException(502, str(e))
        except RuntimeError as e:  # publisher sem configuração
            session.rollback()
            raise HTTPException(502, str(e))
    p.status = "canceled"
    p.next_attempt_at = None
    session.commit()
    return _out(session, p)


def release(session: Session, principal: Principal, uid: str, wanted: list[str] | None) -> PublicationList:
    """Libera as publicações em `awaiting_approval` (tudo ou nada quando há lista)."""
    content = _content(session, principal, uid)
    if content.status != "rendered":
        raise HTTPException(409, "Conteúdo ainda não renderizado")
    pubs = []
    for model in MODELS.values():
        pubs += session.scalars(select(model).where(model.content_id == content.id).with_for_update()
                                .execution_options(populate_existing=True))
    if wanted:
        by_uid = {p.uid: p for p in pubs}
        if missing := [u for u in wanted if u not in by_uid]:
            raise HTTPException(404, f"Publicações não encontradas: {missing}")
        pubs = [by_uid[u] for u in wanted]
        if blocked := [p.uid for p in pubs if p.status != "awaiting_approval"]:
            raise HTTPException(409, f"Publicações fora de awaiting_approval: {blocked}")
    now = state.utcnow()
    for p in pubs:
        if p.status == "awaiting_approval":
            p.status = "queued"
            p.approved_at = now
    session.commit()
    return _listing(session, content)
