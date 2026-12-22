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
    scratch: str | None = None  # arquivos não-hash desta chamada (ass, ffconcat); None = work_dir
    extra: dict = field(default_factory=dict)

    @property
    def scratch_dir(self) -> str:
        return self.scratch or self.work_dir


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


def italic_extra(requested: bool, fallback: bool) -> dict[str, Any]:
    """`italic` do report: pedido e efetivo (False quando não há variante itálica -> fallback normal)."""
    return {"italic": {"requested": requested, "effective": requested and not fallback}}


def hold_static(fps: int, dur_s: str) -> str:
    """Segura 1 quadro decodificado (imagem estática) por `dur_s`, sem `-loop`: as etapas anteriores
    (format/scale) rodam uma vez só. `settb` + `setpts=N` dão PTS = n/fps, igual ao `-loop 1 -framerate`."""
    return f"loop=loop=-1:size=1,settb=1/{fps},setpts=N,trim=duration={dur_s}"
