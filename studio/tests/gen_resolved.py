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
        "version": 3,
        "output": {"ratio": "9:16", "quality": "low", "width": 360, "height": 640},
        "settings": {
            "tts": {"provider": "edge", "voice": "pt-BR-AntonioNeural"},
            "subtitle": {
                "enabled": True, "font": {"key": FONT}, "font_size": 30, "color": "#FFFFFF",
                "highlight_color": "#FFDD00", "stroke_color": "#000000", "stroke_width": 3,
                "placement": {"anchor": ["center", "bottom"], "region": "90%"},
                "style": "classic", "max_words": 3,
            },
            "transitions": {"type": "fade", "frames": 0, "out_frames": 0, "intro": None, "outro": None},
            "placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
            "background": {"visual": bg},
        },
        "scene": {
            "position": 1, "chapter_position": None, "duration_ms": 3000,
            "narration": {
                "text": " ".join(WORDS), "audio_key": "contents/u1/scenes/01/narration.wav",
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
        "version": 3,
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

    cases.update(text_box_cases())

    # --- V4 filtros (um golden por filtro + lista combinada) e V6 sombra de legenda
    for fname in ["grayscale", "sepia", "vignette", "blur", "contrast", "warm", "cold", "grain"]:
        f = base_video({"type": "image", "key": "assets/images/bg.jpg"})
        f["scene"]["filters"] = [fname]
        cases["filter_" + fname] = f
    f = base_video({"type": "image", "key": "assets/images/bg.jpg"})
    f["scene"]["filters"] = ["sepia", "vignette", "grain"]
    cases["filters_combo"] = f

    shadow = {"color": "#000000", "opacity": 0.6, "blur": 6, "offset": [0, 4]}
    for st in ["classic", "karaoke"]:
        sh = base_video({"type": "color", "color": "#E8E8E8"})
        sh["settings"]["subtitle"]["style"] = st
        sh["settings"]["subtitle"]["shadow"] = shadow
        cases["shadow_" + st] = sh


    # --- transições: intro/outro contra cor (sem legenda; 2 s = 60 quadros, janela 18 quadros)
    for name, edge, val in (("transition_intro_fade", "intro", {"type": "fade", "frames": 18, "color": "black"}),
                            ("transition_outro_fadewhite", "outro",
                             {"type": "fadewhite", "frames": 18, "color": "white"})):
        d = base_video({"type": "image", "key": "assets/images/bg.jpg"})
        d["settings"]["subtitle"]["enabled"] = False
        d["settings"]["transitions"][edge] = val
        d["scene"]["duration_ms"] = 2000
        d["scene"]["narration"] = None
        cases[name] = d

    for name, data in cases.items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


def _tb(**kw):
    el = {
        "type": "text_box", "text": "Olá mundo", "font": {"key": FONT}, "font_size": 40, "color": "#FFFFFF",
        "background_color": None, "padding": 24, "radius": 16, "align": "center",
        "stroke_color": None, "stroke_width": 0, "placement": {"anchor": ["center", "center"]},
    }
    el.update(kw)
    return el


def _tb_video(el):
    b = base_video({"type": "color", "color": "#1B3A5C"})
    b["settings"]["subtitle"]["enabled"] = False
    b["scene"]["visual_elements"] = [el]
    return b


def text_box_cases():
    out = {}
    out["text_box_basic"] = _tb_video(_tb(stroke_color="#000000", stroke_width=2))
    out["text_box_bg_radius"] = _tb_video(_tb(
        text="Caixa com fundo arredondado", background_color="#000000B0", radius=28, padding=20,
        placement={"anchor": ["center", "top"], "width": "80%"}))
    out["text_box_wrap"] = _tb_video(_tb(
        text="Um texto bem comprido que precisa quebrar em várias linhas dentro da área segura sem estourar",
        font_size=44, align="left", background_color="#FFFFFF33", padding=16, color="#FFEE88"))
    out["text_box_image"] = {
        "version": 3,
        "output": {"ratio": "9:16", "quality": "low", "width": 360, "height": 640},
        "settings": {
            "placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
            "background": {"visual": {"type": "color", "color": "#336633"}},
        },
        "scene": {"position": 1, "chapter_position": None, "visual_elements": [_tb(
            text="Cena de imagem", background_color="#202020", align="right",
            placement={"anchor": ["right", "bottom"]})]},
    }
    return out
# ---- V2 (elementos video/directory)
def _vel(key, w, h, **kw):
    return {"type": "video", "source_type": "remote_asset", "key": key, "width": w, "height": h,
            "start": 0.0, "end": None, "placement": {"anchor": ["center", "center"], "width": "80%"},
            "animation": None, **kw}


def v2():
    os.makedirs(OUT, exist_ok=True)
    cases = {}
    a = base_video({"type": "color", "color": "#1B3A5C"})
    a["settings"]["subtitle"]["enabled"] = False
    a["scene"]["visual_elements"] = [_vel("assets/videos/clip.mp4", 320, 568)]
    cases["el_video_opaque"] = a

    b = base_video({"type": "image", "key": "assets/images/bg.jpg"})
    b["settings"]["subtitle"]["enabled"] = False
    b["scene"]["visual_elements"] = [_vel("assets/videos/anim_alpha.mov", 160, 160, source_type="html",
                                          placement={"anchor": ["center", "top"], "width": 200})]
    cases["el_video_alpha"] = b

    c = base_video({"type": "color", "color": "#1B3A5C"})
    c["settings"]["subtitle"]["enabled"] = False
    c["scene"]["duration_ms"] = 3000
    c["scene"]["visual_elements"] = [_vel("assets/videos/clip2.mp4", 320, 568)]
    cases["el_video_short"] = c

    d = base_video({"type": "color", "color": "#1B3A5C"})
    d["settings"]["subtitle"]["enabled"] = False
    d["scene"]["visual_elements"] = [{
        "type": "directory", "source": "assets/videos/",
        "segments": [
            {"key": "assets/videos/clip.mp4", "kind": "video", "start_ms": 0, "duration_ms": 1000,
             "loop": False, "width": 320, "height": 568},
            {"key": "assets/videos/clip2.mp4", "kind": "video", "start_ms": 0, "duration_ms": 1000,
             "loop": False, "width": 320, "height": 568},
        ],
        "start": 0.0, "end": None, "placement": {"anchor": ["center", "center"], "width": "80%"},
        "animation": None,
    }]
    cases["el_directory"] = d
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


# ---- v4: motion por keyframes e counter
def _k(*keys):
    return {"keys": [{"t": t, "v": v, "ease": e} for t, v, e in keys]}


def _v4_el(motion, **kw):
    c = base_video({"type": "color", "color": "#1B3A5C"})
    c["version"] = 4
    c["settings"]["subtitle"]["enabled"] = False
    c["scene"]["duration_ms"] = 3000
    c["scene"]["visual_elements"] = [{
        "type": "image", "source_type": "image", "key": "assets/images/logo.png",
        "width": 200, "height": 120, "placement": {"anchor": ["center", "center"], "width": "60%"},
        "motion": motion, **kw,
    }]
    return c


def v4_cases():
    cases = {}
    cases["motion_scale_back"] = _v4_el({"tracks": {"scale": _k((1.0, 0.5, "out_back"), (2.0, 1.0, "linear"))}})
    cases["motion_rotation"] = _v4_el({"tracks": {"rotation": _k((0, 15, "linear"))}})
    cases["motion_opacity_geq"] = _v4_el({"tracks": {"opacity": _k(
        (0, 0, "in_out_sine"), (1.5, 1, "in_out_sine"), (3.0, 0.2, "linear"))}})
    cases["motion_opacity_fade"] = _v4_el({"tracks": {"opacity": _k((0, 0, "linear"), (2.0, 1, "linear"))}})
    cases["motion_x_pct"] = _v4_el({"tracks": {"x": _k((0, "-30%", "linear"))}})
    cases["motion_zoom"] = _v4_el({"tracks": {"zoom": _k((0, 1, "linear"), (3.0, 1.6, "linear"))}})
    cases["motion_visible"] = _v4_el({"tracks": {}, "visible": {"from": 1.0, "to": 2.0}})
    cases["motion_loop"] = _v4_el({"tracks": {"y": {
        "keys": [{"t": 0, "v": 0, "ease": "in_out_sine"}, {"t": 0.5, "v": "30%", "ease": "in_out_sine"},
                 {"t": 1.0, "v": 0, "ease": "in_out_sine"}],
        "loop": {"period": 1.0, "from": 0, "to": 3.0}}}})
    cases["motion_all"] = _v4_el({"tracks": {
        "x": _k((0, 0, "linear"), (2.5, "10vw", "out_cubic")), "y": _k((0, "5vh", "linear"), (2.5, 0, "out_bounce")),
        "scale": _k((0, 0.6, "out_elastic"), (1.5, 1.2, "linear")), "zoom": _k((0, 1, "linear"), (3, 1.2, "linear")),
        "rotation": _k((0, -10, "in_out_back"), (3, 10, "linear")), "opacity": _k((0, 0.3, "linear"), (1, 1, "linear")),
        "blur": _k((0, 2, "linear"))}, "visible": {"from": 0.2, "to": 2.8}}, start=0.0, end=3.0,
        animation={"in": "fade", "out": "pop", "duration_ms": 300})
    b = base_video({"type": "image", "key": "assets/images/bg.jpg"})
    b["version"] = 4
    b["settings"]["subtitle"]["enabled"] = False
    b["scene"]["duration_ms"] = 3000
    b["scene"]["motion"] = {"tracks": {
        "zoom": _k((0, 1, "linear"), (3, 1.4, "linear")), "x": _k((0, 0, "linear"), (3, "8vw", "linear")),
        "rotation": _k((0, 0, "linear"), (3, 10, "linear"))}}
    cases["motion_bg"] = b
    c = base_video({"type": "color", "color": "#1B3A5C"})
    c["version"] = 4
    c["settings"]["subtitle"]["enabled"] = False
    c["scene"]["duration_ms"] = 3000
    c["scene"]["sfx"] = [{"key": "assets/sfx/hit.wav", "volume": 0.5, "start_ms": 1000, "anchor": "counter"}]
    c["scene"]["visual_elements"] = [{
        "type": "counter",
        "values": [{"t": 1.0, "text": "R$ 300,51"}, {"t": 1.5, "text": "R$ 212,40"}, {"t": 2.0, "text": "R$ 89,90"}],
        "font": {"key": FONT}, "font_size": 80, "color": "#FFFFFF", "background_color": "#000000B0",
        "padding": 24, "radius": 16, "placement": {"anchor": ["center", "center"]}, "start": 0.0, "end": None,
        "animation": None, "motion": None,
    }]
    cases["counter_basic"] = c
    return cases


def main_v4():
    os.makedirs(OUT, exist_ok=True)
    for name, data in v4_cases().items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


# ---- v5: câmera, text_reveal, highlight, reveal_x/y
def _v5(bg=None, **scene):
    c = base_video(bg or {"type": "color", "color": "#1B3A5C"})
    c["version"] = 5
    c["settings"]["subtitle"]["enabled"] = False
    c["scene"]["duration_ms"] = 3000
    c["scene"].update(scene)
    return c


def _reveal(**kw):
    el = {
        "type": "text_reveal", "text": "O segredo do dinheiro", "unit": "letter", "reveal_t": 1.0,
        "font": {"key": FONT}, "font_size": 44, "color": "#FFFFFF", "stagger_frames": 1.0,
        "unit_duration_frames": 4, "blur_from": 8, "rise_px": 24, "ease": "out_cubic",
        "shadow": None, "align": "center", "stroke_color": None, "stroke_width": 0,
        "placement": {"anchor": ["center", "center"]}, "start": 0.0, "end": None, "animation": None, "motion": None,
    }
    el.update(kw)
    return el


WIPE = [0, .11, .30, .49, .65, .79, .89, .96, 1.01, 1.03, 1.04, 1.03, 1.02, 1.01, 1.00]


def _bar(**kw):
    el = {
        "type": "progress_bar", "from": 0.0, "to": 1.0, "start_t": 0.5, "duration": 2.0, "ease": "in_out_cubic",
        "height": 18, "radius": 9, "color": "#0E0D0F", "track_color": "#E6E6E8",
        "percent": {"font": {"key": FONT}, "font_size": 28, "color": "#0E0D0F", "position": "right", "gap": 12},
        "placement": {"anchor": ["center", "center"], "width": "90%"}, "start": 0.0, "end": None,
        "animation": None, "motion": None,
    }
    el.update(kw)
    return el


def v5_cases():
    cases = {}
    cases["text_reveal_letter"] = _v5(visual_elements=[_reveal()])
    cases["text_reveal_word"] = _v5(visual_elements=[_reveal(
        unit="word", stagger_frames=2.0, unit_duration_frames=3, text="O segredo do dinheiro mora aqui",
        shadow={"color": "#000000A0", "blur": 6, "dx": 0, "dy": 4})])
    cases["highlight_wipe"] = _v5(visual_elements=[{
        "type": "highlight", "color": "#FFE600", "padding": 8, "rotation": 0, "softness": 0, "radius": 4,
        "opacity": 1, "placement": {"anchor": ["center", "center"], "width": 200}, "start": 0.0, "end": None,
        "animation": None,
        "motion": {"tracks": {"reveal_x": {"keys": [
            {"t": round(1.0 + i / 30, 4), "v": v, "ease": "linear"} for i, v in enumerate(WIPE)]}}}}])
    h = {"version": 5, "output": {"ratio": "9:16", "quality": "low", "width": 360, "height": 640},
         "settings": {"placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
                      "background": {"visual": {"type": "color", "color": "#336633"}}},
         "scene": {"position": 1, "chapter_position": None, "visual_elements": [{
             "type": "highlight", "color": "#FFE600", "padding": 8, "rotation": -2, "softness": 1.5, "radius": 6,
             "opacity": 1, "placement": {"anchor": ["center", "center"], "width": 220}}]}}
    cases["highlight_text"] = _v5(visual_elements=[{
        "type": "highlight", "color": "#FFE600", "padding": 8, "rotation": 0, "softness": 0, "radius": 4,
        "opacity": 1, "text": "TÍTULO DA CENA", "font": {"key": FONT}, "font_size": 28,
        "placement": {"anchor": ["center", "center"], "width": 100}, "start": 0.0, "end": None, "animation": None,
        "motion": None}])
    cases["highlight_image"] = h
    t = _v5()
    t["settings"]["transitions"] = {"type": "whip_left", "frames": 12, "out_frames": 12, "flash_frames": 1,
                                    "intro": None, "outro": None}
    cases["transition_whip_left"] = t
    cases["progress_bar_percent"] = _v5({"type": "color", "color": "#FFFFFF"}, visual_elements=[_bar()])
    return cases


def main_v5():
    os.makedirs(OUT, exist_ok=True)
    for name, data in v5_cases().items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


# ---- limites de texto + `studio layout` (contrato 2026-12-03-text-limits-layout-report)
LONG = "Um título bem comprido que não cabe em uma linha só de jeito nenhum"


def layout_cases():
    c = _v5()
    c["settings"]["subtitle"]["enabled"] = True
    c["scene"]["visual_elements"] = [
        _tb(text="Cabe", max_lines=2, min_font_size=20, max_height="30%", placement={"anchor": ["center", "top"]}),
        _tb(text=LONG, max_lines=1, min_font_size=30, placement={"anchor": ["center", "20%"]}),
        {"type": "counter", "values": [{"t": 0.5, "text": "R$ 89,90"}, {"t": 1.5, "text": "R$ 1.299,90"}],
         "font": {"key": FONT}, "font_size": 48, "min_font_size": 24, "color": "#FFFFFF",
         "background_color": "#000000B0", "padding": 12, "radius": 8, "placement": {"anchor": ["center", "center"]},
         "start": 0.5, "end": 2.5, "motion": {"tracks": {}, "visible": {"from": 1.0, "to": 3.0}}},
        {"type": "image", "source_type": "image", "key": "assets/images/logo.png", "width": 200, "height": 120,
         "placement": {"anchor": [250, "70%"], "width": 150}},
    ]
    return {"layout_report": c}


def main_layout():
    os.makedirs(OUT, exist_ok=True)
    for name, data in layout_cases().items():
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
    v2()
    main_v3()
    main_v4()
    main_v5()
    main_layout()
