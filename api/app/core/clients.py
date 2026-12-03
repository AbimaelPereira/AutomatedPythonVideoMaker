"""Fábrica dos clientes externos. `FAKE_PUBLISHERS=1` = fakes em memória (`app/core/fakes.py`)."""

from app.core import fakes
from app.core.config import settings
from app.core.google import HttpYouTube, YouTube
from app.core.meta import HttpInstagram, Instagram
from app.core.publisher_client import HttpPublisher, Publisher
from app.core.r2 import Bucket, R2Bucket


def youtube() -> YouTube:
    return fakes.youtube if settings.FAKE_PUBLISHERS else HttpYouTube()


def instagram() -> Instagram:
    return fakes.instagram if settings.FAKE_PUBLISHERS else HttpInstagram()


def publisher() -> Publisher:
    return fakes.publisher if settings.FAKE_PUBLISHERS else HttpPublisher()


def bucket() -> Bucket:
    return fakes.bucket if settings.FAKE_PUBLISHERS else R2Bucket()


def publisher_configured() -> bool:
    return bool(settings.FAKE_PUBLISHERS or (settings.PUBLISHER_URL and settings.PUBLISHER_API_KEY))
