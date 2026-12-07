"""Checagem de disco do worker antes de render/concat/mux (contrato 2026-12-07, seção 3.6).
Estimativa grosseira: só evita job que vai encher o storage no meio do caminho."""

import shutil
from pathlib import Path

from app.core.config import settings


class DiskSpaceError(RuntimeError):
    """Storage sem espaço para o próximo passo. Erro não-retentável."""


# bitrate de referência (Mbps) por qualidade, em 1080x1920
MBPS = {"low": 10, "medium": 14, "high": 20}
REF_PIXELS = 1080 * 1920
SAFETY = 1.5  # margem sobre o bitrate
FILES_SAFETY = 1.1


def need_render_bytes(resolved: dict) -> int:
    """Bytes estimados do MP4 de uma cena (duração x bitrate x área relativa x margem)."""
    dur_s = resolved["scene"]["duration_ms"] / 1000
    out = resolved["output"]
    bps = MBPS[out["quality"]] * 1e6
    area = out["width"] * out["height"] / REF_PIXELS
    return int(dur_s * bps / 8 * area * SAFETY)


def need_files_bytes(paths: list[Path]) -> int:
    """Bytes de arquivos de entrada (soma dos tamanhos x margem). Arquivo ausente conta 0."""
    total = sum(p.stat().st_size for p in paths if p.is_file())
    return int(total * FILES_SAFETY)


def ensure_free(root: Path, need: int) -> None:
    """Levanta DiskSpaceError se o livre de `root` < need + WORKER_MIN_FREE_MB."""
    min_free = settings.WORKER_MIN_FREE_MB * 1_000_000
    free = shutil.disk_usage(root).free
    if free < need + min_free:
        mb = 1_000_000
        raise DiskSpaceError(
            f"sem espaço em disco: precisa ~{need // mb} MB (+{settings.WORKER_MIN_FREE_MB} MB reserva), "
            f"livre {free // mb} MB em {root}"
        )
