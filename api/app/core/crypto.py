"""Cifras dos tokens das contas: Fernet no MySQL (`APP_SECRET_KEY`) e AES-256-GCM para o publisher
(`PUBLISHER_TOKEN_KEY`; formato em publisher/CLAUDE.md: base64(IV(12) || ciphertext || tag(16)), sem AAD)."""

import base64
import os

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


def _fernet() -> Fernet:
    if not settings.APP_SECRET_KEY:
        raise RuntimeError("APP_SECRET_KEY não configurada")
    return Fernet(settings.APP_SECRET_KEY.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def publisher_encrypt(token: str, key_b64: str | None = None, iv: bytes | None = None) -> str:
    """`token_enc` do publisher. `iv` só para o vetor de teste."""
    key_b64 = key_b64 or settings.PUBLISHER_TOKEN_KEY
    if not key_b64:
        raise RuntimeError("PUBLISHER_TOKEN_KEY não configurada")
    key = base64.b64decode(key_b64)
    if len(key) != 32:
        raise RuntimeError("PUBLISHER_TOKEN_KEY deve ser base64 de 32 bytes")
    iv = iv or os.urandom(12)
    return base64.b64encode(iv + AESGCM(key).encrypt(iv, token.encode(), None)).decode()
