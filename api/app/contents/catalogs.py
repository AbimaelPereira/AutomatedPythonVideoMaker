"""Catálogos espelhados do studio (sem importar o studio). Testes comparam por `ast`."""

# Nomes `xfade` do ffmpeg 4.4 (+ `hblur`); espelha `CATALOG` de studio/studio/fx/transitions.py.
TRANSITION_TYPES = (
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
    "slideup", "slidedown", "circleopen", "smoothleft", "hblur",
)

# Easings (contrato motion-keyframes 3.1): espelha `CATALOG` de studio/studio/fx/easing.py.
EASINGS = (
    "linear",
    "in_sine", "out_sine", "in_out_sine",
    "in_quad", "out_quad", "in_out_quad",
    "in_cubic", "out_cubic", "in_out_cubic",
    "in_quart", "out_quart", "in_out_quart",
    "in_expo", "out_expo", "in_out_expo",
    "in_back", "out_back", "in_out_back",
    "out_elastic", "out_bounce",
)

# Presets de cena `{type, intensity}`: espelha `CATALOG` de studio/studio/fx/motion.py.
SCENE_MOTION_TYPES = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down")

# Propriedades animáveis (tracks). No fundo da cena só `BACKGROUND_MOTION_PROPS`.
MOTION_PROPS = ("x", "y", "scale", "zoom", "rotation", "opacity", "blur")
BACKGROUND_MOTION_PROPS = ("zoom", "x", "y", "rotation")
# Valor de repouso de cada propriedade (usado por `hold: false`).
MOTION_BASE = {"x": 0, "y": 0, "rotation": 0, "blur": 0, "scale": 1, "zoom": 1, "opacity": 1}
MOTION_MAX_KEYS = 24
