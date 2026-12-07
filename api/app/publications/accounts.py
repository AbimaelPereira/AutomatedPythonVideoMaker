"""Contas conectadas (usado pela CLI): grava tokens cifrados e envia o do Instagram ao publisher."""

from datetime import UTC, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.brands.models import Brand
from app.core import clients, crypto
from app.core.google import Tokens
from app.publications.models import InstagramAccount, YoutubeAccount
from app.publications.state import utcnow


def brand_by_slug(session: Session, slug: str) -> Brand:
    brand = session.scalar(select(Brand).where(Brand.slug == slug))
    if brand is None:
        raise ValueError(f"Marca '{slug}' não existe")
    return brand


def _upsert(session: Session, model, brand: Brand, field: str, value: str):
    account = session.scalar(select(model).where(getattr(model, field) == value))
    if account is None:
        account = model(brand_id=brand.id, **{field: value})
        session.add(account)
    elif account.brand_id != brand.id:
        raise ValueError(f"{field} {value} já está conectado a outra marca")
    account.is_active = True
    return account


def save_youtube(session: Session, brand: Brand, tokens: Tokens) -> YoutubeAccount:
    if not tokens.refresh_token:
        raise ValueError("o Google não devolveu refresh_token")
    channel_id, title = clients.youtube().my_channel(tokens.access_token)
    account = _upsert(session, YoutubeAccount, brand, "channel_id", channel_id)
    account.channel_title = title[:255]
    account.access_token = crypto.encrypt(tokens.access_token)
    account.refresh_token = crypto.encrypt(tokens.refresh_token)
    account.token_expires_at = utcnow() + timedelta(seconds=tokens.expires_in)
    session.commit()
    return account


def push_to_publisher(session: Session, account: InstagramAccount) -> None:
    expires = account.token_expires_at
    clients.publisher().put_account(
        account.ig_user_id, crypto.publisher_encrypt(crypto.decrypt(account.access_token)),
        expires.replace(tzinfo=UTC).isoformat() if expires else None)
    account.publisher_synced_at = utcnow()
    session.commit()


def connect_instagram(session: Session, brand: Brand, token: str, ig_user_id: str) -> tuple[InstagramAccount, str | None]:
    """(conta gravada, erro do envio ao publisher). Se o envio falhar o worker tenta de novo."""
    if not ig_user_id.isdigit():
        raise ValueError("ig_user_id deve ser numérico")
    username = clients.instagram().username(token, ig_user_id)
    account = _upsert(session, InstagramAccount, brand, "ig_user_id", ig_user_id)
    account.username = username[:255] or None
    account.access_token = crypto.encrypt(token)
    account.token_expires_at = None  # token do login do Facebook sem expiração
    account.token_refreshed_at = utcnow()
    account.publisher_synced_at = None
    session.commit()
    try:
        push_to_publisher(session, account)
    except Exception as e:  # noqa: BLE001
        session.rollback()
        return account, str(e)
    return account, None


def describe(session: Session, brand: Brand) -> list[str]:
    lines = []
    for network, model, ident, name in (("youtube", YoutubeAccount, "channel_id", "channel_title"),
                                        ("instagram", InstagramAccount, "ig_user_id", "username")):
        for a in session.scalars(select(model).where(model.brand_id == brand.id).order_by(model.id)):
            lines.append(f"{network}\tid={a.id}\t{getattr(a, ident)}\t{getattr(a, name) or '-'}\t"
                         f"{'ativa' if a.is_active else 'inativa'}\texpira(UTC)={a.token_expires_at or '-'}")
    return lines
