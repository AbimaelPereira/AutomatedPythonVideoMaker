"""Limpeza do storage: apaga `contents/<uid>` sem alteração há mais de CLEANUP_MAX_AGE_H horas.

Pula conteúdo com job pendente/rodando (dele ou de um filho, ex.: thumb que lê os frames do pai)
ou com publicação ainda não concluída. Ao apagar, zera as chaves no banco (o registro fica;
as chaves não apontam mais para arquivos)."""

import logging
import os
import shutil
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.contents.models import Content, Scene
from app.generations.service import expire_content_generations, purge_expired
from app.core.config import settings
from app.core.storage import LocalStorage
from app.jobs.models import Job
from app.publications.models import MODELS

log = logging.getLogger(__name__)

PUB_DONE = ("published", "failed", "canceled")
JOB_ACTIVE = ("pending", "running")

_last_run = [0.0]
RECENT_S = 600  # arquivo tocado há menos disso pode estar em uso por uma chamada do studio: não mexe
SCRATCH_PREFIX = "call-"  # scratch de chamada do studio (apagado pela própria CLI ao fim; órfão se a CLI morrer)
SCRATCH_MAX_AGE_S = 6 * 3600  # scratch sem atividade há mais que isso = órfão (timeout/kill)


def _warn_walk(err: OSError) -> None:
    log.warning("cache do studio: subpasta ilegível %s (%s)", err.filename, err.strerror)


def _newest_mtime(d: Path) -> float:
    """Maior mtime da árvore. Some no meio (race com o studio/limpeza): ignora; raiz sumida = 0.0.
    Erro de leitura (stat, lstat ou listagem de subpasta, ex.: PermissionError) = inf: não dá para saber o
    mtime real, então conta como recente (nada é apagado)."""
    try:
        newest = d.stat().st_mtime
    except FileNotFoundError:
        return 0.0
    except OSError:
        return float("inf")
    unreadable = []

    def _onerror(err: OSError) -> None:
        unreadable.append(err)
        _warn_walk(err)

    for root, dirs, files in os.walk(d, onerror=_onerror):
        for name in dirs + files:
            try:
                newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
            except FileNotFoundError:
                pass
            except OSError:
                return float("inf")
    if unreadable:
        return float("inf")
    return newest


def _tree_bytes(d: Path) -> int:
    total = 0
    for dirpath, _, filenames in os.walk(d, onerror=_warn_walk):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def _remove_file(f: Path) -> bool:
    """Apaga um arquivo. True só se ele de fato saiu (falha de permissão/race = False, segue a passada)."""
    try:
        f.unlink(missing_ok=True)
        return not f.exists()
    except OSError:
        return False


def prune_studio_cache(root: Path | None = None, now: float | None = None) -> list[str]:
    """Cache do studio (`STUDIO_CACHE_DIR`):
    - scratch de chamada (`call-*`, pasta real, não symlink) sem atividade há mais de SCRATCH_MAX_AGE_S (órfão de
      timeout/kill): apaga a pasta;
    - arquivos sem uso há mais de STUDIO_CACHE_MAX_AGE_D dias (0 = não) saem;
    - se o total (arquivos + scratch restante) passar de STUDIO_CACHE_MAX_MB, saem os arquivos mais antigos por mtime
      (o studio renova o mtime no hit, então o mais antigo é o menos usado).
    Scratch recente nunca é apagado, mas conta no limite de MB. Arquivo tocado nos últimos RECENT_S segundos não sai.
    Symlinks ficam de fora. `removed` lista só o que de fato saiu; race (arquivo/pasta que some) é ignorada."""
    root = root or settings.STUDIO_CACHE_DIR
    try:
        if not root.is_dir():
            return []
        entries = sorted(root.iterdir())
    except OSError:  # raiz ilegível: nada a fazer nesta passada
        return []
    now = now or time.time()
    removed: list[str] = []
    scratch_bytes = 0
    for d in entries:
        if not d.name.startswith(SCRATCH_PREFIX):
            continue
        try:  # item com erro de leitura é pulado; a passada segue
            if d.is_symlink() or not d.is_dir() or not d.exists():  # sumiu depois da listagem = pula
                continue
            if _newest_mtime(d) < now - SCRATCH_MAX_AGE_S and d.exists():
                shutil.rmtree(d, ignore_errors=True)
                if not d.exists():  # só conta o que esta passada apagou (não o que outro processo levou)
                    removed.append(d.name)
            if d.exists():
                scratch_bytes += _tree_bytes(d)
        except OSError:
            log.warning("cache do studio: pulando %s (erro de leitura)", d.name)
            continue
    files: list[tuple[float, int, Path]] = []  # (mtime, bytes, path)
    for dirpath, dirnames, filenames in os.walk(root, onerror=_warn_walk):
        dirnames[:] = [d for d in dirnames if not d.startswith(SCRATCH_PREFIX)]
        for name in filenames:
            f = Path(dirpath) / name
            if f.is_symlink():
                continue
            try:
                st = os.lstat(f)
            except OSError:  # sumiu (race) ou sem permissão: pula
                continue
            files.append((st.st_mtime, st.st_size, f))
    files.sort()  # mais antigos primeiro
    limit_age = now - settings.STUDIO_CACHE_MAX_AGE_D * 86400
    keep: list[tuple[float, int, Path]] = []
    for mtime, size, f in files:
        if mtime >= now - RECENT_S:
            keep.append((mtime, size, f))
        elif settings.STUDIO_CACHE_MAX_AGE_D > 0 and mtime < limit_age:
            if _remove_file(f):
                removed.append(f.name)
        else:
            keep.append((mtime, size, f))
    max_bytes = settings.STUDIO_CACHE_MAX_MB * 1024 * 1024
    total = scratch_bytes + sum(size for _, size, _ in keep)
    for mtime, size, f in keep:
        if total <= max_bytes:
            break
        if mtime >= now - RECENT_S:
            continue
        if _remove_file(f):
            removed.append(f.name)
            total -= size
    if removed:
        log.info("cache do studio: %d item(ns) removido(s)", len(removed))
    return removed


def _busy(session: Session, content: Content) -> bool:
    ids = [content.id] + list(session.scalars(select(Content.id).where(Content.parent_id == content.id)))
    if session.scalar(select(Job.id).where(Job.content_id.in_(ids), Job.status.in_(JOB_ACTIVE)).limit(1)):
        return True
    for model in MODELS.values():
        q = select(model.id).where(
            or_(model.content_id == content.id, model.thumbnail_content_id == content.id),
            model.status.not_in(PUB_DONE),
        )
        if session.scalar(q.limit(1)):
            return True
    return False


def _clear_keys(session: Session, content: Content) -> None:
    content.video_key = content.audio_key = content.output_key = None
    expire_content_generations(session, [content.id], datetime.now())
    session.execute(
        update(Scene).where(Scene.content_id == content.id).values(preview_key=None, preview_keys=None, output_key=None)
    )


def purge(session: Session, storage: LocalStorage | None = None, now: float | None = None) -> list[str]:
    """Apaga as pastas vencidas. -> uids apagados."""
    storage = storage or LocalStorage()
    base = storage.root / "contents"
    if not base.is_dir():
        return []
    limit = (now or time.time()) - settings.CLEANUP_MAX_AGE_H * 3600
    removed = []
    for d in sorted(base.iterdir()):
        if not d.is_dir() or _newest_mtime(d) > limit:
            continue
        content = session.scalar(select(Content).where(Content.uid == d.name))
        if content is not None:
            if _busy(session, content):
                continue
            _clear_keys(session, content)
        storage.delete_tree(f"contents/{d.name}")
        session.commit()
        removed.append(d.name)
    session.rollback()
    if removed:
        log.info("limpeza do storage: %d conteúdo(s) apagado(s)", len(removed))
    return removed


def tick(session: Session, storage: LocalStorage | None = None) -> None:
    """Roda a limpeza no máximo a cada CLEANUP_INTERVAL_MIN minutos: `purge` (CLEANUP_MAX_AGE_H <= 0 desliga),
    as gerações IA avulsas vencidas (GENERATIONS_TTL_DAYS) e o cache do studio (`prune_studio_cache`)."""
    if time.time() - _last_run[0] < settings.CLEANUP_INTERVAL_MIN * 60:
        return
    _last_run[0] = time.time()
    if settings.CLEANUP_MAX_AGE_H > 0:
        purge(session, storage)
    purge_expired(session, storage or LocalStorage())
    prune_studio_cache()
