"""Dedupe de materiais DENTRO do conteúdo (sem cache entre conteúdos).

hash = sha256 do spec normalizado. Hash usado por 2+ cenas -> `contents/{uid}/assets/{hash}.{ext}`;
por 1 cena -> pasta da cena. Escrita idempotente entre workers: lock MySQL por `(uid, hash)`; dentro
dele, se a chave já existe reaproveita; senão gera (gravação atômica via `.tmp` + rename no storage).
"""

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.storage import LocalStorage

LOCK_TIMEOUT_S = 900


def spec_hash(spec: dict[str, Any]) -> str:
    raw = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def shared_hashes(per_scene_hashes: Iterable[Iterable[str]]) -> set[str]:
    """Hashes usados por 2+ cenas (cada cena conta uma vez)."""
    c: Counter[str] = Counter()
    for hashes in per_scene_hashes:
        c.update(set(hashes))
    return {h for h, n in c.items() if n >= 2}


def lock_name(uid: str, h: str) -> str:
    # GET_LOCK aceita até 64 chars: `dedupe:{uid 26}:{hash[:24]}` = 58
    return f"dedupe:{uid}:{h[:24]}"


@contextmanager
def named_lock(session: Session, name: str, timeout: int = LOCK_TIMEOUT_S):
    got = session.execute(text("SELECT GET_LOCK(:n, :t)"), {"n": name, "t": timeout}).scalar()
    if got != 1:
        raise TimeoutError(f"não obteve o lock {name}")
    try:
        yield
    finally:
        session.execute(text("SELECT RELEASE_LOCK(:n)"), {"n": name}).scalar()


def shared_stem(uid: str, h: str) -> str:
    return f"contents/{uid}/assets/{h}"


def _meta_key(uid: str, h: str) -> str:
    return f"contents/{uid}/assets/.meta/{h}.json"


def materialize(
    session: Session,
    storage: LocalStorage,
    *,
    uid: str,
    h: str,
    shared: bool,
    scene_dir: str,
    slot: str,
    generate: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """Devolve o `meta` do gerador (`{key, ...}`). `generate(dest_stem)` grava o arquivo e devolve o meta."""
    if not shared:
        return generate(f"{scene_dir}/assets/{slot}")
    with named_lock(session, lock_name(uid, h)):
        meta_key = _meta_key(uid, h)
        if storage.exists(meta_key):
            meta = json.loads(storage.get(meta_key))
            if storage.exists(meta["key"]):
                return meta
        meta = generate(shared_stem(uid, h))
        storage.put(meta_key, json.dumps(meta, ensure_ascii=False).encode())
        return meta
