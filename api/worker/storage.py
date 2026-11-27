"""Compat: o storage mora em `app.core.storage` (os geradores não dependem do worker)."""

from app.core.storage import LocalStorage

__all__ = ["LocalStorage"]
