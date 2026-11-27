"""Gera tests/fixtures/resolved/*.json (rodar uma vez; resultado versionado)."""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fixtures", "resolved")
FONT = "assets/fonts/Inter/Inter-700.ttf"
WORDS = "Isto é um teste de legenda com várias palavras para quebrar linhas.".split()


def base_video(bg, **scene):
    words = [{"word": x, "start_ms": 200 + i * 220, "end_ms": 200 + i * 220 + 200} for i, x in enumerate(WORDS)]
    return {
        "version": 2,
        "output": {"ratio": "9:16", "quality": "low", "width": 360, "height": 640},
        "settings": {
            "tts": {"provider": "edge", "voice": "pt-BR-AntonioNeural"},
            "subtitle": {
                "enabled": True, "font": {"key": FONT}, "font_size": 30, "color": "#FFFFFF",
                "highlight_color": "#FFDD00", "stroke_color": "#000000", "stroke_width": 3,
                "placement": {"anchor": ["center", "bottom"], "region": "90%"},
                "style": "classic", "max_words": 3,
            },
            "transitions": {"enabled": False, "type": "fade", "duration": 0.5},
            "placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
            "background": {"visual": bg},
        },
        "scene": {
            "position": 1, "chapter_position": None, "duration_ms": 3000,
            "narration": {
                "text": " ".join(WORDS), "audio_key": "contents/u1/scenes/01/narration.wav",
                "timestamps_key": "contents/u1/scenes/01/narration.json",
                "timestamps_source": "native", "words": words,
            },
            "visual_elements": [], "motion": None, "filters": None, "sfx": [],
            **scene,
        },
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    cases = {}
    cases["color_classic"] = base_video({"type": "color", "color": "#1B3A5C"})

    k = base_video({"type": "image", "key": "assets/images/bg.jpg"})
    k["settings"]["subtitle"]["style"] = "karaoke"
    k["settings"]["subtitle"]["max_words"] = 4
    k["settings"]["subtitle"]["placement"] = {"anchor": ["center", "bottom"], "region": "80%"}
    k["scene"]["duration_ms"] = 2600
    k["scene"]["visual_elements"] = [{
        "type": "image", "source_type": "image", "key": "assets/images/logo.png",
        "width": 200, "height": 120, "start": 0.5, "end": 2.0,
        "placement": {"anchor": ["center", "top"], "width": "50%"}, "animation": None,
    }]
    cases["image_karaoke_element"] = k

    v = base_video({
        "type": "directory", "source": "assets/videos/",
        "segments": [
            {"key": "assets/videos/clip.mp4", "kind": "video", "start_ms": 500, "duration_ms": 1000,
             "loop": False, "width": 320, "height": 568},
            {"key": "assets/videos/clip.mp4", "kind": "video", "start_ms": 1000, "duration_ms": 2500,
             "loop": True, "width": 320, "height": 568},
        ],
    })
    v["settings"]["subtitle"]["enabled"] = False
    v["scene"]["duration_ms"] = 3500
    v["scene"]["motion"] = {"type": "zoom_in", "intensity": 0.2}
    cases["video_segments_zoom"] = v

    cases["image_scene"] = {
        "version": 2,
        "output": {"ratio": "9:16", "quality": "low", "width": 360, "height": 640},
        "settings": {
            "placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
            "background": {"visual": {"type": "color", "color": "#336633"}},
        },
        "scene": {"position": 1, "chapter_position": None, "visual_elements": [{
            "type": "image", "source_type": "image", "key": "assets/images/logo.png",
            "width": 200, "height": 120, "placement": {"anchor": ["right", "bottom"], "width": 150},
        }]},
    }

    for name, data in cases.items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


# ---- V3: animation de entrada/saída e motion de elemento
def v3_cases():
    cases = {}
    for name in ("fade", "slide_up", "zoom", "pop"):
        c = base_video({"type": "color", "color": "#1B3A5C"})
        c["settings"]["subtitle"]["enabled"] = False
        c["scene"]["duration_ms"] = 3000
        c["scene"]["visual_elements"] = [{
            "type": "image", "source_type": "image", "key": "assets/images/logo.png",
            "width": 200, "height": 120, "start": 0.5, "end": 2.5,
            "placement": {"anchor": ["center", "center"], "width": "60%"},
            "animation": {"in": name, "out": name, "duration_ms": 500},
        }]
        cases[f"anim_{name}"] = c
    c = base_video({"type": "color", "color": "#1B3A5C"})
    c["settings"]["subtitle"]["enabled"] = False
    c["scene"]["duration_ms"] = 3000
    c["scene"]["visual_elements"] = [{
        "type": "image", "source_type": "image", "key": "assets/images/logo.png",
        "width": 200, "height": 120,
        "placement": {"anchor": ["center", "center"], "width": "60%"},
        "motion": {"type": "zoom_in", "intensity": 0.5},
    }]
    cases["element_motion_zoom_in"] = c
    return cases


def main_v3():
    os.makedirs(OUT, exist_ok=True)
    for name, data in v3_cases().items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
    main_v3()
