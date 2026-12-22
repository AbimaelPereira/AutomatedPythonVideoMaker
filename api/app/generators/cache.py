"""Cache de síntese (TTS) e transcrição (Whisper) DENTRO de um conteúdo: `contents/<uid>/_cache/`.

Nunca compartilhado entre conteúdos (mesmo texto em outro conteúdo não reaproveita). Reuso só ao refazer
cena/preview do mesmo conteúdo. Some junto com a pasta do conteúdo (limpeza de `worker/cleanup.py`)."""

import hashlib
import json
from pathlib import Path
from typing import Any

# Versão da chave: mudou o formato/significado do que é guardado, incremente para invalidar.
CACHE_VERSION = 1


def digest(obj: Any) -> str:
    """sha256 do JSON canônico de `obj` (ordem de chaves fixa)."""
    raw = json.dumps({"v": CACHE_VERSION, "obj": obj}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def write_atomic(path: Path, data: bytes) -> None:
    """Grava via `.tmp` + rename: leitor nunca vê arquivo pela metade."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def load_json(path: Path) -> Any | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
