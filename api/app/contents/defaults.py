"""Defaults do sistema (1ª camada do merge) e geometria do `output`."""

import copy
from typing import Any

# Duração (s) de cena de vídeo sem narração e sem `duration`.
DEFAULT_SCENE_DURATION = 5.0

# Resolução pelo lado menor, conforme `output.quality`.
_SHORT_SIDE = {"low": 480, "medium": 720, "high": 1080}

# safe_area (px, na resolução `high`) por ratio.
SAFE_AREA = {
    "9:16": {"top": 120, "bottom": 240, "side": 60},
    "16:9": {"top": 40, "bottom": 40, "side": 60},
    "1:1": {"top": 60, "bottom": 60, "side": 60},
    "4:5": {"top": 80, "bottom": 120, "side": 60},
    "2:3": {"top": 100, "bottom": 160, "side": 60},
}

# Defaults de TTS por provedor (a voz nunca tem default: vem da marca/pedido).
TTS_DEFAULTS: dict[str, dict[str, Any]] = {
    "edge": {"provider": "edge", "rate": "+15%", "pitch": "+0Hz"},
    "google": {"provider": "google", "language_code": "pt-BR", "speaking_rate": 1.15, "pitch": 0.0},
    "polly": {"provider": "polly", "engine": "neural"},
    "kokoro": {"provider": "kokoro", "speed": 1.0},
    "local_file": {"provider": "local_file"},
}
DEFAULT_TTS_PROVIDER = "edge"

# Remoção de silêncio da narração (`narration_fx.silence_removal`): preset -> parâmetros.
SILENCE_PRESETS: dict[str, dict[str, Any]] = {
    "tight": {"threshold_db": -45.0, "min_silence_ms": 600, "keep_silence_ms": 80},
    "normal": {"threshold_db": -50.0, "min_silence_ms": 900, "keep_silence_ms": 110},
    "relaxed": {"threshold_db": -55.0, "min_silence_ms": 1500, "keep_silence_ms": 140},
}
DEFAULT_SILENCE_PRESET = "normal"

# Compressor da voz (`narration_fx.voice_fx.compressor`): defaults dos campos omitidos.
COMPRESSOR_DEFAULTS: dict[str, Any] = {
    "threshold_db": -18.0, "ratio": 4.0, "attack_ms": 20.0, "release_ms": 250.0, "makeup_db": 0.0,
}

# Camadas de voz (`narration_fx.voice_fx.layers`): máximo de cópias da narração mixadas à principal.
VOICE_LAYERS_MAX = 4

SUBTITLE = {
    "enabled": False,
    "font": "assets/fonts/Inter/Inter-700.ttf",
    "font_size": 64,
    "color": "#FFFFFF",
    "highlight_color": "#FFD400",
    "stroke_color": "#000000",
    "stroke_width": 4,
    "style": "classic",
    "max_words": 3,
    "placement": {"anchor": ["center", "70%"], "region": "90%"},
    "italic": False,
}

# Sombra da legenda: completa campos omitidos quando `subtitle.shadow` existe (sem shadow = sem sombra).
SUBTITLE_SHADOW = {"color": "#000000", "opacity": 0.6, "blur": 6, "offset": [0, 4]}

# text_box: font/font_size/color vêm da legenda; background_color default = null (sem fundo).
TEXT_BOX = {"padding": 24, "radius": 16, "align": "center", "stroke_color": None, "stroke_width": 0,
            "background_color": None}

# text_reveal: defaults por `unit` e comuns (font/font_size/color vêm da legenda, como o text_box).
TEXT_REVEAL = {
    "letter": {"stagger_frames": 1.0, "unit_duration_frames": 4},
    "word": {"stagger_frames": 2.0, "unit_duration_frames": 3},
    "blur_from": 6, "rise_px": 20, "ease": "out_cubic",
    "shadow": {"color": "#00000080", "blur": 6, "dx": 0, "dy": 4},
}

# highlight: defaults dos campos omitidos.
HIGHLIGHT = {"padding": 8, "rotation": 0, "softness": 1, "radius": 0, "opacity": 1}

# progress_bar: `radius` null = height/2; porcentagem: fonte da legenda, `font_size` = round(1.6*height), `color` = `color`.
PROGRESS_BAR = {"duration": 2.2, "ease": "in_out_cubic", "height": 18, "color": "#0E0D0F", "track_color": "#E6E6E8"}
PROGRESS_PERCENT = {"position": "right", "gap": 12, "font_size_ratio": 1.6}

# animation de elemento
ANIMATION_DURATION_MS = 400
MOTION_INTENSITY = 0.1

# Transições: `duration` 0 = mistura entre cenas desligada (T = round(duration * TRANSITION_FPS) frames);
# `flash_frames` (0..2) = quadros brancos no centro das transições de câmera;
# `intro`/`outro` = xfade contra cor no início da 1ª cena / fim da última (duration 0 = desligado).
TRANSITIONS = {
    "type": "fade",
    "duration": 0,
    "flash_frames": 0,
    "intro": {"type": "fade", "duration": 0, "color": "black"},
    "outro": {"type": "fade", "duration": 0, "color": "black"},
}
TRANSITION_FPS = 30

AUDIO = {
    "ducking": {"enabled": False, "amount_db": 10, "attack_ms": 150, "release_ms": 400, "merge_gap_ms": 300},
    "music_crossfade_ms": 500,
}
SFX_VOLUME_DEFAULT = 1.0  # fallback do volume de SFX quando nem o SFX nem `audio.sfx_volume` definem

# `fill` de directory visual
FILL = {"strategy": "prefer_single", "no_repeat_window": 20, "image_duration_ms": 4000, "max_clips": None}


def output_size(ratio: str, quality: str) -> tuple[int, int]:
    """(width, height) em px, pares (yuv420p)."""
    a, b = (int(x) for x in ratio.split(":"))
    short = _SHORT_SIDE[quality]
    long_ = round(short * max(a, b) / min(a, b) / 2) * 2
    if a < b:
        return short, long_
    if a > b:
        return long_, short
    return short, short


def system_defaults(output: dict[str, Any], content_type: str = "video") -> dict[str, Any]:
    """Settings base. Em `type=image` não há tts/subtitle/transitions/audio (proibidos no pedido)."""
    d: dict[str, Any] = {"placement": {"safe_area": copy.deepcopy(SAFE_AREA[output.get("ratio", "9:16")])}}
    if content_type != "image":
        d["tts"] = copy.deepcopy(TTS_DEFAULTS[DEFAULT_TTS_PROVIDER])
        d["subtitle"] = copy.deepcopy(SUBTITLE)
        d["transitions"] = copy.deepcopy(TRANSITIONS)
        d["audio"] = copy.deepcopy(AUDIO)
    return d
