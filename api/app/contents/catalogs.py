"""Catálogos espelhados do studio (sem importar o studio). Testes comparam por `ast`."""

# fps por `output.quality`: espelha `QUALITY[...]["fps"]` de studio/studio/quality.py.
STUDIO_FPS = {"low": 30, "medium": 30, "high": 30}

# Nomes `xfade` do ffmpeg 4.4 (+ `hblur`); espelha `EDGE_CATALOG` de studio/studio/fx/transitions.py.
# Intro/outro aceitam só estes.
TRANSITION_EDGE_TYPES = (
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
    "slideup", "slidedown", "circleopen", "smoothleft", "hblur",
)

# Transições de câmera (composição por quadro no studio, contrato whip-text-reveal).
TRANSITION_CAMERA_TYPES = (
    "whip_up", "whip_down", "whip_left", "whip_right", "zoom_in_through", "zoom_out", "diagonal",
)

# Entre cenas: xfade + câmera; espelha `CATALOG` de studio/studio/fx/transitions.py.
TRANSITION_TYPES = (
    "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
    "slideup", "slidedown", "circleopen", "smoothleft", "hblur",
    "whip_up", "whip_down", "whip_left", "whip_right", "zoom_in_through", "zoom_out", "diagonal",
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
MOTION_PROPS = ("x", "y", "scale", "zoom", "rotation", "opacity", "blur", "reveal_x", "reveal_y")
# `reveal_*`: fração da caixa do elemento (0..REVEAL_MAX, sem unidade); >= 1 mostra tudo.
REVEAL_PROPS = ("reveal_x", "reveal_y")
REVEAL_MAX = 1.2
BACKGROUND_MOTION_PROPS = ("zoom", "x", "y", "rotation")
# Valor de repouso de cada propriedade (usado por `hold: false`).
MOTION_BASE = {"x": 0, "y": 0, "rotation": 0, "blur": 0, "scale": 1, "zoom": 1, "opacity": 1, "reveal_x": 1, "reveal_y": 1}
MOTION_MAX_KEYS = 24
