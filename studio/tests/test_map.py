"""Elemento `map` / `studio.geo`: pacote, busca de regiões, câmera, oclusão, efeitos e render.

Usa um pacote sintético (quadrados em lat/lon) montado por `tools/geo_pack.py`, sem dados reais.
"""

import copy
import importlib.util
import json
import math
import os

import numpy as np
import pytest

from conftest import FIXTURES, resolved_path
from studio.errors import InvalidInput
from studio.geo.camera import CameraPath, uvec
from studio.geo.globe import GlobeRenderer, region_alpha
from studio.geo.pack import Pack
from studio.geo.spec import MapRegion, MapSpec
from studio.schema import check_supported, parse_resolved

HERE = os.path.dirname(os.path.abspath(__file__))
spec_ = importlib.util.spec_from_file_location("geo_pack", os.path.join(HERE, "..", "tools", "geo_pack.py"))
geo_pack = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(geo_pack)


def square(lat, lon, half):
    r = [[lon - half, lat - half], [lon + half, lat - half], [lon + half, lat + half],
         [lon - half, lat + half], [lon - half, lat - half]]
    return np.asarray(r, float)


def feat(fid, name, lat, lon, half, kind=0, parent="", a2=""):
    return {"id": fid, "a2": a2, "name": name, "parent": parent, "kind": kind, "label": (lat, lon),
            "rings": [square(lat, lon, half)]}


@pytest.fixture(scope="module")
def storage(tmp_path_factory):
    root = tmp_path_factory.mktemp("geo")
    os.makedirs(root / "assets" / "geo")
    feats = [
        feat("AAA", "Terra Alfa", 0, 0, 20, a2="AA"),
        feat("AA-01", "São Beta", 5, 5, 6, kind=1, parent="AAA"),
        feat("AA-02", "Gama", -8, -8, 5, kind=1, parent="AAA"),
        feat("ZZZ", "Lado Oculto", 0, 180, 15),
    ]
    geo_pack.pack(feats, str(root / "assets" / "geo" / "world.npz"))
    return str(root)


@pytest.fixture(scope="module")
def pack(storage):
    return Pack(os.path.join(storage, "assets", "geo", "world.npz"))


def spec(**kw):
    base = {"width": 360, "height": 640, "fps": 10, "duration": 2.0,
            "camera": [{"t": 0, "lat": 0, "lon": 0, "zoom": 1.0}], "style": {"stars": False, "shading": False}}
    base.update(kw)
    return MapSpec.model_validate(base)


def test_find_ids_names_wildcard(pack):
    ids = lambda key: [pack.ids[i] for i in pack.find(key)]  # noqa: E731
    assert ids("AAA") == ["AAA"] and ids("aa") == ["AAA"]
    assert ids("sao beta") == ["AA-01"] and ids("São Beta") == ["AA-01"]
    assert sorted(ids("AA-*")) == ["AA-01", "AA-02"]
    with pytest.raises(InvalidInput):
        pack.find("XXX")


def test_fit_centers_region_and_zoom_maps_distance(pack):
    cam = CameraPath(spec(camera=[{"t": 0, "fit": ["AA-01"], "padding": 0.1}]).camera, pack, 360, 640).at(0)
    assert float(cam.c @ uvec(5, 5)) > 0.999
    assert cam.D < 2.0  # região pequena -> câmera perto
    far = CameraPath(spec(camera=[{"t": 0, "lat": 0, "lon": 0, "zoom": 1}]).camera, pack, 360, 640).at(0)
    assert far.D == pytest.approx(3.0)


def test_hop_rises_between_far_keys(pack):
    keys = spec(camera=[{"t": 0, "lat": 0, "lon": -60, "zoom": 4}, {"t": 2, "lat": 0, "lon": 60, "zoom": 4}]).camera
    path = CameraPath(keys, pack, 360, 640)
    assert path.at(1.0).D > path.at(0).D + 0.5
    assert path.at(2.0).D == pytest.approx(path.at(0).D)


def test_region_alpha_effects():
    blink = MapRegion(ids=["AAA"], color="#ff0000", start=1, effect="blink", count=2, period=0.5, opacity=1)
    assert region_alpha(blink, 0.5) == 0
    assert region_alpha(blink, 1.25) == pytest.approx(1)  # meio da 1a piscada
    assert region_alpha(blink, 1.5) == pytest.approx(0, abs=1e-6)  # fim da 1a
    assert region_alpha(blink, 5) == pytest.approx(1)  # fixa depois de piscar
    fade = MapRegion(ids=["AAA"], color="#ff0000", start=0, end=1, fade=0.5, opacity=0.8)
    assert region_alpha(fade, 0.25) == pytest.approx(0.4)
    assert region_alpha(fade, 1.25) == pytest.approx(0.4)
    assert region_alpha(fade, 2) == 0


def _red(img):
    b, g, r = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
    return (r > 200) & (g < 60) & (b < 60)


def test_region_drawn_only_on_visible_side(pack):
    s = spec(regions=[{"ids": ["AA-01"], "color": "#ff0000", "effect": "solid", "opacity": 1},
                      {"ids": ["ZZZ"], "color": "#ff0000", "effect": "solid", "opacity": 1}])
    r = GlobeRenderer(s, pack)
    img = r.frame(0.5)
    red = _red(img)
    ys, xs = np.nonzero(red)
    assert red.sum() > 200
    # tudo o que é vermelho é a AA-01 (nordeste do centro), nada do lado oculto
    assert xs.min() > 170 and ys.max() < 330


def test_state_borders_only_for_listed_countries(pack):
    on = GlobeRenderer(spec(style={"stars": False, "shading": False, "state_borders": ["AAA"]}), pack).frame(0)
    off = GlobeRenderer(spec(style={"stars": False, "shading": False, "state_borders": []}), pack).frame(0)
    assert (on != off).any()


def test_route_occlusion_behind_globe(pack):
    s = spec(routes=[{"points": [[0, 90], [0, 170]], "start": 0, "duration": 0.1}])
    r = GlobeRenderer(s, pack)
    _, P, _ = r.routes[0]
    cam = r.camera.at(0)
    _, _, vis = r._cam_xy(P, cam.basis(), cam.D, 180, 320)
    assert not vis[-1]  # lon 170 fica atrás do globo visto de lon 0


def test_unknown_region_is_invalid_input(pack):
    with pytest.raises(InvalidInput):
        GlobeRenderer(spec(regions=[{"ids": ["NOPE"], "color": "#ffffff"}]), pack)


def test_spec_validation():
    with pytest.raises(ValueError):
        spec(camera=[{"t": 0, "zoom": 2}])  # primeiro keyframe sem centro
    with pytest.raises(ValueError):
        spec(regions=[{"ids": ["AAA"], "color": "red"}])


def map_resolved(storage_root):
    d = json.load(open(resolved_path("text_box_basic")))
    d["scene"]["narration"] = None
    d["scene"]["duration_ms"] = 1000
    d["scene"]["visual_elements"] = [{"type": "map", "map": {
        "camera": [{"t": 0, "lat": 0, "lon": 0, "zoom": 1}, {"t": 0.8, "fit": ["AAA"]}],
        "regions": [{"ids": ["AA-*"], "color": "#ff0000", "effect": "solid", "opacity": 1}],
        "style": {"stars": False}}}]
    return d


def test_resolved_accepts_map_element(storage):
    r = parse_resolved(map_resolved(storage))
    check_supported(r)
    bad = copy.deepcopy(map_resolved(storage))
    bad["scene"]["visual_elements"][0]["map"]["camera"][0]["ease"] = "nope"
    bad["scene"]["visual_elements"][0]["map"]["camera"][1]["ease"] = "nope"
    with pytest.raises(Exception):
        check_supported(parse_resolved(bad))


@pytest.mark.needs_ffmpeg
def test_render_scene_with_map(storage, tmp_path, run_studio):
    font_dir = os.path.join(storage, "assets", "fonts", "Inter")
    os.makedirs(font_dir, exist_ok=True)
    src = os.path.join(FIXTURES, "assets", "fonts", "Inter", "Inter-700.ttf")
    dst = os.path.join(font_dir, "Inter-700.ttf")
    if not os.path.exists(dst):
        with open(src, "rb") as a, open(dst, "wb") as b:
            b.write(a.read())
    inp = tmp_path / "r.json"
    inp.write_text(json.dumps(map_resolved(storage)))
    code, res = run_studio("render-scene", "--input", inp, "--storage-root", storage, "--out", tmp_path / "o.mp4")
    assert code == 0, res
    assert res["probe"]["frames"] == 30
    code, res = run_studio("frame", "--input", inp, "--storage-root", storage, "--out", tmp_path / "f.png",
                           "--t-ms", 900)
    assert code == 0, res
    from PIL import Image

    img = np.asarray(Image.open(tmp_path / "f.png").convert("RGB"))[..., ::-1]
    assert _red(img).sum() > 500


@pytest.mark.needs_ffmpeg
def test_cli_map_mp4_and_png(storage, tmp_path, run_studio):
    inp = tmp_path / "m.json"
    inp.write_text(json.dumps({"duration": 1.0, "fps": 10, "width": 320, "height": 568,
                               "camera": [{"t": 0, "fit": ["AAA"]}],
                               "routes": [{"points": ["AA-02", "AA-01"], "duration": 0.6}],
                               "markers": [{"at": "AA-01", "label": "Beta"}]}))
    code, res = run_studio("map", "--input", inp, "--storage-root", storage, "--out", tmp_path / "m.mp4")
    assert code == 0, res
    assert res["probe"]["frames"] == 10 and res["probe"]["width"] == 320
    code, res = run_studio("map", "--input", inp, "--storage-root", storage, "--out", tmp_path / "m.png", "--t", 0.5)
    assert code == 0 and os.path.exists(tmp_path / "m.png")
    assert math.isfinite(res["elapsed_ms"])
