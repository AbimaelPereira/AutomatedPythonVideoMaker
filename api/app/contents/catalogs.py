"""Catálogos espelhados do studio (sem importar o studio). Teste: tests/test_transitions.py compara por `ast`."""

# Nomes `xfade` do ffmpeg 4.4 (+ `hblur`); espelha `CATALOG` de studio/studio/fx/transitions.py.
TRANSITION_TYPES = (
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
    "slideup", "slidedown", "circleopen", "smoothleft", "hblur",
)
