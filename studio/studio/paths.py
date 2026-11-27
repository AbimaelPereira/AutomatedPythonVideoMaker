"""Chave de storage -> caminho absoluto (sem seguir symlink)."""

import os
from typing import Any

from .errors import InvalidInput, MissingFile


def resolve_key(root: str, key: str, must_exist: bool = True) -> str:
    root_n = os.path.normpath(os.path.abspath(root))
    if not key or os.path.isabs(key):
        raise InvalidInput(f"chave inválida: {key!r}")
    path = os.path.normpath(os.path.join(root_n, key))
    if path == root_n or os.path.commonpath([root_n, path]) != root_n:
        raise InvalidInput(f"chave fora da raiz: {key!r}")
    if must_exist and not os.path.isfile(path):
        raise MissingFile(key)
    return path


def collect_keys(data: Any) -> list[str]:
    """Todas as chaves citadas no resolved (key, audio_key, timestamps_key, tracks[])."""
    keys: list[str] = []

    def walk(o: Any):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("key", "audio_key", "timestamps_key") and isinstance(v, str):
                    keys.append(v)
                elif k == "tracks" and isinstance(v, list):
                    keys.extend(x for x in v if isinstance(x, str))
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    return list(dict.fromkeys(keys))


def check_keys(root: str, data: Any) -> None:
    keys = collect_keys(data)
    for k in keys:  # primeiro "fora da raiz" (2), depois existência (3)
        resolve_key(root, k, must_exist=False)
    for k in keys:
        resolve_key(root, k)
