"""Tipos compartilhados entre `graph.py`, `elements/` e `fx/` (sem import de schema: evita ciclo)."""

from dataclasses import dataclass, field
from typing import Any

from .layout import Rect


@dataclass
class Ctx:
    storage_root: str
    work_dir: str
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    out_scale: float = 1.0  # só mode="frame": reduz o PNG final
    extra: dict = field(default_factory=dict)


@dataclass
class SceneEnv:
    """Dados da cena que builders de elemento e efeitos precisam (somente leitura)."""

    ctx: Ctx
    mode: str  # "frame" | "video"
    W: int
    H: int
    fps: int
    dur_ms: int  # duração da cena
    safe: Rect  # área segura
    is_video: bool
    t_ms: int | None = None  # só mode="frame": instante pedido (ms da cena)

    @property
    def D(self) -> float:  # duração em segundos
        return self.dur_ms / 1000


@dataclass
class ElementCtx:
    """Contexto de um elemento. `index` = posição em visual_elements; `first_input` = índice do
    primeiro `-i` que o builder adicionar; `prefix` = prefixo único para rótulos intermediários."""

    env: SceneEnv
    index: int
    first_input: int
    strict: bool = True  # False (`studio layout`): texto que não cabe não aborta

    @property
    def prefix(self) -> str:
        return f"e{self.index}"

    @property
    def label(self) -> str:  # rótulo final que o builder deve produzir
        return f"e{self.index}"


@dataclass
class ElementOut:
    """Saída de um builder. `inputs`: grupos de args (opções + -i), na ordem; nos `chains` o input j
    é `ec.first_input + j`. `chains`: trechos de filter_complex; o último produz `[ec.label]`
    (RGBA, já no tamanho de `rect`). `rect`: posição/tamanho finais na cena. Elementos de texto põem em
    `extra`: font_size (efetivo), lines, fits, violations, max_height_px (`text_extra`)."""

    inputs: list[list[str]]
    chains: list[str]
    rect: Rect
    extra: dict[str, Any] = field(default_factory=dict)


def text_extra(font_size: int, lines: int, fits: bool = True, violations: list[str] | None = None,
               max_height_px: int | None = None) -> dict[str, Any]:
    return {"font_size": font_size, "lines": lines, "fits": fits, "violations": list(violations or []),
            "max_height_px": max_height_px}
