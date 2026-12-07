"""Crop com ponto focal (`focus {x,y}`, contrato 2026-12-07-render-paralelo-foco-disco 3.3)."""

import json
import os
import shutil

import numpy as np
import pytest
from PIL import Image

from studio.context import Ctx
from studio.segments import Seg, segments_chain

from conftest import FIXTURES

pytestmark = pytest.mark.needs_ffmpeg
FONT = "assets/fonts/Inter/Inter-700.ttf"


def _image_scene(path_key: str, focus=None) -> dict:
    visual = {"type": "image", "key": path_key}
    if focus is not None:
        visual["focus"] = focus
    return {
        "version": 5,
        "output": {"ratio": "9:16", "quality": "low", "width": 1080, "height": 1920},
        "settings": {
            "subtitle": {"enabled": False, "font": {"key": FONT}, "font_size": 30, "color": "#FFFFFF",
                         "highlight_color": "#FFDD00", "stroke_color": "#000000", "stroke_width": 3,
                         "placement": {"anchor": ["center", "bottom"], "region": "90%"}},
            "transitions": {"type": "fade", "frames": 0, "out_frames": 0, "intro": None, "outro": None},
            "placement": {"safe_area": {"top": 40, "bottom": 120, "side": 20}},
            "background": {"visual": visual},
        },
        "scene": {"position": 1, "chapter_position": None, "duration_ms": 3000,
                  "visual_elements": [], "motion": None, "filters": None, "sfx": []},
    }


@pytest.fixture
def storage(tmp_path):
    """Raiz de storage mínima: imagem 2000x1000 escura com quadrado branco à esquerda."""
    root = tmp_path / "storage"
    (root / "assets" / "images").mkdir(parents=True)
    shutil.copytree(os.path.join(FIXTURES, "assets", "fonts"), root / "assets" / "fonts")
    img = np.full((1000, 2000, 3), 30, dtype=np.uint8)
    img[400:600, 50:250] = 255
    Image.fromarray(img).save(root / "assets" / "images" / "left_square.png")
    return root


def test_segments_chain_focus_zero(storage, tmp_path):
    ctx = Ctx(storage_root=str(storage), work_dir=str(tmp_path))
    seg = Seg("assets/images/left_square.png", "image", 0, 1000, False, (0.0, 0.0))
    chains = segments_chain([seg], ctx, 30, (1080, 1920), lambda args: 0, "out")
    text = " ".join(chains)
    assert "crop=1080:1920:x='clip(0*in_w-1080/2,0,in_w-1080)'" in text
    assert "y='clip(0*in_h-1920/2,0,in_h-1920)'" in text
    assert "setsar=1" in text


def test_segments_chain_without_focus_is_centered_crop(storage, tmp_path):
    ctx = Ctx(storage_root=str(storage), work_dir=str(tmp_path))
    seg = Seg("assets/images/left_square.png", "image", 0, 1000, False)
    chains = segments_chain([seg], ctx, 30, (1080, 1920), lambda args: 0, "out")
    text = " ".join(chains)
    assert "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1" in text
    assert "clip(" not in text


def _white_columns(png) -> np.ndarray:
    px = np.asarray(Image.open(png).convert("RGB"))
    return np.where((px > 240).all(axis=2).any(axis=0))[0]


def test_frame_focus_keeps_face_side(storage, tmp_path, run_studio):
    scene = tmp_path / "focus.json"
    scene.write_text(json.dumps(
        _image_scene("assets/images/left_square.png", {"x": 0.1, "y": 0.5})))
    out = tmp_path / "focus.png"
    code, res = run_studio("frame", "--input", scene, "--storage-root", storage, "--out", out)
    assert code == 0 and res["ok"] is True, res
    assert (res["probe"]["width"], res["probe"]["height"]) == (1080, 1920)
    cols = _white_columns(out)
    assert cols.size > 0 and cols.min() < 540  # quadrado (lado esquerdo da foto) visível


def test_frame_without_focus_is_centered(storage, tmp_path, run_studio):
    scene = tmp_path / "nofocus.json"
    scene.write_text(json.dumps(_image_scene("assets/images/left_square.png")))
    out = tmp_path / "nofocus.png"
    code, res = run_studio("frame", "--input", scene, "--storage-root", storage, "--out", out)
    assert code == 0 and res["ok"] is True, res
    assert _white_columns(out).size == 0  # crop central não alcança x=50..250 da foto


def test_validate_focus_out_of_range(tmp_path, run_studio):
    scene = tmp_path / "bad.json"
    scene.write_text(json.dumps(
        _image_scene("assets/images/left_square.png", {"x": 2, "y": 0.5})))
    code, res = run_studio("validate", "--input", scene)
    assert code == 2, res
