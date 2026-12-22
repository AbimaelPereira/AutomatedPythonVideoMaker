"""Escrita atômica para caches com nome por hash (`--work-dir` persistente, chamadas em paralelo).

Grava em `<path>.tmp.<pid>` e troca com `os.replace`: quem lê nunca vê arquivo pela metade.
"""

import os
from collections.abc import Callable


def touch(path: str) -> None:
    """Renova o mtime de um cache usado (hit). Falha (arquivo sumiu, sem permissão) é ignorada."""
    try:
        os.utime(path, None)
    except OSError:
        pass


def write_atomic(path: str, write: Callable[[str], None]) -> None:
    """`write(tmp)` grava o arquivo temporário (o formato deve ser explícito: a extensão é `.tmp.<pid>`)."""
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        write(tmp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
