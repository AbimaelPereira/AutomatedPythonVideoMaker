"""Registro de tipos de `visual_elements`: `type -> ElementSpec`.

Para adicionar um tipo (V1 text_box, V2 video/directory): criar `elements/<tipo>.py` com
`build(el, ec: ElementCtx) -> ElementOut` (e `check(el)` opcional, levanta `Unsupported`) e acrescentar
UMA linha em `REGISTRY`. `check_supported` e `graph.py` só consultam este registro.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import counter, directory, highlight, image, map, progress_bar, text_box, text_reveal, video


@dataclass(frozen=True)
class ElementSpec:
    build: Callable[[Any, Any], Any]  # (el, ElementCtx) -> ElementOut
    check: Callable[[Any], None] | None = None  # (el) -> None | raise Unsupported


REGISTRY: dict[str, ElementSpec] = {
    "image": ElementSpec(image.build, image.check),
    "text_box": ElementSpec(text_box.build, text_box.check),
    "video": ElementSpec(video.build, video.check),
    "directory": ElementSpec(directory.build, directory.check),
    "counter": ElementSpec(counter.build, counter.check),
    "text_reveal": ElementSpec(text_reveal.build, text_reveal.check),
    "highlight": ElementSpec(highlight.build, highlight.check),
    "progress_bar": ElementSpec(progress_bar.build, progress_bar.check),
    "map": ElementSpec(map.build, map.check),
}
