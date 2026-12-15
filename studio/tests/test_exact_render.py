"""Igualdade exata (md5 por quadro do grafo, sem encode) contra o baseline gerado antes da otimização
(imagem estática sem `-loop`, trim da janela visível, `enable` nos `geq`). Modo `frame` em T0 antes/dentro/borda/depois
da janela e fps 25/30. Regenerar só com saída aprovada: `python tests/exact.py`."""

import json

import pytest

import exact

pytestmark = pytest.mark.needs_ffmpeg

BASE = json.load(open(exact.BASELINE))
EDGE = json.load(open(exact.EDGE_BASELINE))
BASE.update(EDGE)  # chaves de borda: baseline do código atual (ver test_geq_off_differs_only_on_border)
CASES = exact.all_cases()


def _id(k):
    return k


@pytest.mark.parametrize("key", sorted(k for k in BASE if k.startswith(("video/", "image/"))
                                       and k.split("/")[1] in ("motion_visible", "win_start_end", "win_fade_anim",
                                                               "geq_reveal_x", "geq_opacity_one", "geq_opacity_win", "geq_opacity_jpeg", "geq_opacity_jpeg_zoom",
                                                               "geq_opacity_jpeg_rotblur", "geq_reveal_jpeg_zoom",
                                                               "text_reveal_word", "progress_bar_percent",
                                                               "counter_basic", "el_directory", "el_video_opaque",
                                                               "video_segments_zoom", "image_scene")), ids=_id)
def test_video_exact(key):
    _, name, *rest = key.split("/")
    fps = int(rest[0]) if rest else None
    got = exact.digest(exact.md5_frames(CASES[name], "video", None, fps)) if key.startswith("video/") \
        else exact.digest(exact.md5_frames(CASES[name], "frame"))
    assert got == BASE[key]


@pytest.mark.parametrize("key", sorted(k for k in BASE if k.startswith("frame/") and k.endswith("/30")), ids=_id)
def test_frame_exact_around_window(key):
    _, name, t, fps = key.split("/")
    assert exact.digest(exact.md5_frames(CASES[name], "frame", int(t), int(fps))) == BASE[key]


def test_frame_25fps_sample():
    for key in [k for k in BASE if k.startswith("frame/win_start_end/") and k.endswith("/25")]:
        _, name, t, fps = key.split("/")
        assert exact.digest(exact.md5_frames(CASES[name], "frame", int(t), 25)) == BASE[key], key


@pytest.mark.parametrize("name", ["geq_opacity_jpeg", "geq_opacity_jpeg_zoom", "geq_reveal_jpeg_zoom",
                                  "geq_opacity_jpeg_rotblur", "geq_opacity_win", "geq_opacity_one", "geq_reveal_x"])
def test_geq_off_differs_only_on_border(name):
    """Com o `enable` o geq desliga depois da animação e passa o quadro sem processar. Contra o geq sempre ligado
    (= HEAD) a saída é idêntica, exceto na última linha/coluna do raster do elemento (o geq do ffmpeg 4.4 replica a
    vizinha ali; sem ele o pixel fica fiel à fonte). Tolerância de 3 px por causa do chroma 4:2:0 -> rgb."""
    import numpy as np

    a = exact.raw_frames(CASES[name], False)
    b = exact.raw_frames(CASES[name], True)
    d = (a != b).any(3)
    if not d.any():
        return
    ys, xs = np.nonzero(d.any(0))
    inside = (xs < xs.max() - 3) & (ys < ys.max() - 3)
    assert not inside.any(), f"{name}: diferença fora da borda ({int(inside.sum())} px)"
    # nenhuma diferença antes do enable desligar: os primeiros quadros (animação) são idênticos
    assert not d[0].any()


def test_graph_has_no_loop_and_trims_window():
    from studio.cli import parse_resolved
    from studio.context import Ctx
    from studio.graph import build_scene_graph
    import copy
    import tempfile

    r = parse_resolved(copy.deepcopy(CASES["win_start_end"]))
    with tempfile.TemporaryDirectory() as wd:
        inputs, fc, _ = build_scene_graph(r, "video", Ctx(exact.FIXTURES, wd))
    flat = [x for g in inputs for x in g]
    assert "-loop" not in flat and "loop=loop=-1:size=1,settb=1/30,setpts=N" in fc
    assert "trim=start=0.983333:end=2.033333" in fc and "eof_action=pass" in fc
