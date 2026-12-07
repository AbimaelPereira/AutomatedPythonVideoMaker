import copy

import pytest
from pydantic import ValidationError

from app.contents.resolved import ResolvedImageScene, ResolvedVideoScene

VIDEO = {
    "version": 5,
    "output": {"ratio": "9:16", "quality": "high", "width": 1080, "height": 1920},
    "settings": {
        "tts": {"provider": "edge", "voice": "pt-BR-AntonioNeural", "rate": "+15%", "pitch": "+0Hz"},
        "subtitle": {"enabled": False, "font": {"key": "assets/fonts/a.ttf"}, "font_size": 64, "color": "#FFFFFF",
                     "highlight_color": "#FFD400", "stroke_color": "#000000", "stroke_width": 4, "style": "classic", "max_words": 3,
                     "placement": {"anchor": ["center", "70%"], "region": "90%"}},
        "transitions": {"type": "fade", "frames": 0, "out_frames": 0},
        "placement": {"safe_area": {"top": 0, "bottom": 0, "side": 0}},
        "background": {"audio": {"key": "assets/music/a.mp3", "volume": 0.2, "scope": "content", "group": "content",
                                 "strategy": "loop"},
                       "visual": {"type": "color", "color": "#000000"}},
        "audio": {"ducking": {"enabled": False, "amount_db": 10, "attack_ms": 150, "release_ms": 400,
                              "merge_gap_ms": 300}, "music_crossfade_ms": 500},
    },
    "scene": {
        "position": 1, "chapter_position": None, "duration_ms": 5230,
        "narration": {"text": "Essa cena", "audio_key": "contents/u/scenes/01/narration.mp3",
                      "timestamps_source": "native",
                      "words": [{"word": "Essa", "start_ms": 0, "end_ms": 310}]},
        "visual_elements": [
            {"type": "image", "source_type": "ai", "key": "contents/u/scenes/01/assets/el_00.png",
             "width": 10, "height": 10, "placement": {"anchor": ["center", "center"], "width": "80%"},
             "start": 0.0, "end": None, "animation": None},
            {"type": "text_box", "text": "oi", "font": {"key": "assets/fonts/a.ttf"}},
        ],
        "motion": {"type": "zoom_in", "intensity": 0.5},
    },
}
IMAGE = {
    "version": 5,
    "output": {"ratio": "4:5", "quality": "high", "width": 1080, "height": 1350},
    "settings": {"placement": {"safe_area": {"top": 0, "bottom": 0, "side": 0}},
                 "background": {"audio": None, "visual": {"type": "image", "key": "assets/images/1.png",
                                                          "width": 1, "height": 1}}},
    "scene": {"position": 1, "chapter_position": None,
              "visual_elements": [{"type": "text_box", "text": "Slide"}]},
}


def _bad(base, mutate):
    d = copy.deepcopy(base)
    mutate(d)
    return d


def test_video_valido():
    ResolvedVideoScene.model_validate(VIDEO)


def test_imagem_valida():
    ResolvedImageScene.model_validate(IMAGE)


@pytest.mark.parametrize("mutate", [
    lambda d: d["scene"].update(extra=1),
    lambda d: d["scene"].pop("duration_ms"),
    lambda d: d["scene"].update(duration_ms=0),
    lambda d: d["scene"]["narration"].pop("audio_key"),
    lambda d: d["scene"]["narration"].update(timestamps_source="x"),
    lambda d: d["scene"]["visual_elements"][0].pop("key"),
    lambda d: d["scene"]["visual_elements"][1].update(key="k"),  # text_box não tem key
    lambda d: d["settings"]["background"]["audio"].pop("key"),
    lambda d: d["settings"]["background"]["visual"].update(type="image"),  # sem key
    lambda d: d["settings"].pop("subtitle"),
    lambda d: d["settings"]["subtitle"].update(font_size=None),
    lambda d: d["output"].pop("width"),
    lambda d: d.update(version=1),
])
def test_video_invalido(mutate):
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(_bad(VIDEO, mutate))


@pytest.mark.parametrize("mutate", [
    lambda d: d["scene"].update(duration_ms=1000),
    lambda d: d["scene"].update(narration=None),
    lambda d: d["settings"].update(tts=None),
    lambda d: d["settings"].update(subtitle={}),
    lambda d: d["settings"].update(transitions={}),
    lambda d: d["settings"]["background"].update(audio={"key": "k", "volume": 0.1}),
    lambda d: d["scene"]["visual_elements"][0].update(start=0.0),
])
def test_imagem_invalida(mutate):
    with pytest.raises(ValidationError):
        ResolvedImageScene.model_validate(_bad(IMAGE, mutate))


def test_focus_fora_do_intervalo_erro():
    d = copy.deepcopy(VIDEO)
    d["settings"]["background"]["visual"] = {"type": "image", "key": "assets/images/1.png", "width": 1080,
                                             "height": 1920, "focus": {"x": 1.2, "y": 0.5}}
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(d)


def test_focus_ausente_ok():
    d = copy.deepcopy(VIDEO)
    d["settings"]["background"]["visual"] = {"type": "image", "key": "assets/images/1.png", "width": 1080,
                                             "height": 1920}
    ResolvedVideoScene.model_validate(d)


def test_focus_em_segmento_de_directory():
    d = copy.deepcopy(VIDEO)
    seg = {"key": "assets/videos/a.mp4", "kind": "video", "start_ms": 0, "duration_ms": 5230,
           "loop": False, "width": 1080, "height": 1920, "focus": {"x": 0.5, "y": 2}}
    d["settings"]["background"]["visual"] = {"type": "directory", "source": "assets/videos", "segments": [seg]}
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(d)
    seg["focus"] = {"x": 0.5, "y": 0.25}
    ResolvedVideoScene.model_validate(d)
