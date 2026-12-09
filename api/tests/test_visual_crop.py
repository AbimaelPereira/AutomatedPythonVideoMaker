"""Recorte de elementos por `aspect`/`focus` (`app/contents/crop.py`) e validação no schema."""

import copy
import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.assets import service as assets_service
from app.contents import crop
from app.contents.schemas import ContentRequest
from app.core.config import settings
from app.core.storage import LocalStorage
from tests.helpers import fixture
from tests.test_prepare import _run

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sem ffmpeg")


def _png(path: Path, w: int, h: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={w}x{h}",
         "-frames:v", "1", str(path)],
        check=True, timeout=60,
    )
    return path


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def work(cstorage):
    """Pasta de trabalho única em `assets/images/` (o `assets/` de teste aponta para o real).
    Os arquivos gerados são removidos no fim do teste. Devolve a chave relativa da pasta."""
    rel = f"assets/images/_test_crop_{uuid.uuid4().hex[:8]}"
    yield rel
    shutil.rmtree(settings.STORAGE_DIR / rel, ignore_errors=True)


# ---------- geometria ----------


def test_geometria_centro_paisagem_para_4_5():
    assert crop.geometry(1920, 1080, 4, 5) == (864, 1080, 528, 0)


def test_geometria_retrato_para_16_9():
    w, h, x, y = crop.geometry(1080, 1920, 16, 9)
    assert (w, h) == (1080, 606) and x == 0 and 0 <= y <= 1920 - 606


def test_geometria_foco_no_rosto_clampa_na_borda():
    # rosto à direita: x é limitado a sw - w
    assert crop.geometry(1920, 1080, 4, 5, 0.95, 0.5)[2] == 1920 - 864


def test_geometria_dimensoes_pares():
    w, h, _, _ = crop.geometry(1001, 999, 1, 1)
    assert w % 2 == 0 and h % 2 == 0 and w <= 1001 and h <= 999


def test_aspect_invalido():
    with pytest.raises(ValueError):
        crop.parse_aspect("4/5")
    with pytest.raises(ValueError):
        crop.parse_aspect("0:5")


def test_chave_do_recorte():
    assert crop.crop_key("assets/images/hacker/foto.jpg", 4, 5, "face") == \
        "assets/images/hacker/foto.crop_4x5_face.jpg"
    assert crop.crop_key("contents/u1/scenes/01/assets/el_00.png", 1, 1, "center") == \
        "contents/u1/scenes/01/assets/el_00.crop_1x1_center.png"


# ---------- ensure (ffmpeg) ----------


@needs_ffmpeg
def test_ensure_gera_recorte_sem_mexer_no_original(work):
    src = _png(settings.STORAGE_DIR / work / "foto.png", 1920, 1080)
    before = _sha(src)
    st = LocalStorage()
    out = crop.ensure(st, f"{work}/foto.png", "4:5")
    assert out == {"key": f"{work}/foto.crop_4x5_center.png", "width": 864, "height": 1080}
    assert st.exists(out["key"])
    assert _sha(src) == before


@needs_ffmpeg
def test_ensure_reaproveita_recorte_existente(work):
    _png(settings.STORAGE_DIR / work / "foto.png", 1920, 1080)
    st = LocalStorage()
    first = crop.ensure(st, f"{work}/foto.png", "4:5")
    dest = st.local_path(first["key"])
    mtime = dest.stat().st_mtime_ns
    again = crop.ensure(st, f"{work}/foto.png", "4:5")
    assert again == first and dest.stat().st_mtime_ns == mtime


@needs_ffmpeg
def test_ensure_face_sem_rosto_cai_no_centro(work, monkeypatch):
    _png(settings.STORAGE_DIR / work / "foto.png", 1920, 1080)
    monkeypatch.setattr(crop.face_focus, "detect", lambda p: None)
    out = crop.ensure(LocalStorage(), f"{work}/foto.png", "4:5", "face")
    assert out["key"].endswith(".crop_4x5_face.png") and out["width"] == 864


@needs_ffmpeg
def test_ensure_face_usa_ponto_do_rosto(work, monkeypatch):
    _png(settings.STORAGE_DIR / work / "foto.png", 1920, 1080)
    monkeypatch.setattr(crop.face_focus, "detect", lambda p: {"x": 0.95, "y": 0.5})
    out = crop.ensure(LocalStorage(), f"{work}/foto.png", "4:5", "face")
    # rosto à direita: recorte encostado na borda (x = sw - w), não no centro
    assert out["width"] == 864 and out["height"] == 1080


def test_ensure_video_recusa(work):
    p = settings.STORAGE_DIR / work / "clip.mp4"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    with pytest.raises(ValueError):
        crop.ensure(LocalStorage(), f"{work}/clip.mp4", "4:5")


# ---------- list_assets ----------


def test_list_assets_oculta_recortes(work):
    d = settings.STORAGE_DIR / work
    d.mkdir(parents=True, exist_ok=True)
    (d / "foto.jpg").write_bytes(b"x")
    (d / "foto.crop_4x5_face.jpg").write_bytes(b"x")
    keys = [a.key for a in assets_service.list_assets(q=work)]
    assert f"{work}/foto.jpg" in keys
    assert not any(".crop_" in k for k in keys)


# ---------- schema ----------


def _body_with(el: dict) -> dict:
    d = copy.deepcopy(fixture("short_scenes"))
    d["scenes"][0]["visual_elements"].append(el)
    return d


@pytest.mark.parametrize("el", [
    {"type": "image", "source": "assets/images/1.png", "aspect": "4:5"},
    {"type": "image", "source": "assets/images/1.png", "aspect": "4:5", "focus": "face"},
    {"type": "image", "source": "assets/images/1.png", "aspect": "1:1", "focus": "center"},
    {"type": "ai", "prompt": "x", "aspect": "9:16", "focus": "face"},
    {"type": "remote_asset", "slug": "x", "aspect": "4:5"},
])
def test_schema_aceita(el):
    ContentRequest.model_validate(_body_with(el))


@pytest.mark.parametrize("el", [
    {"type": "image", "source": "assets/images/1.png", "focus": "face"},  # focus sem aspect
    {"type": "image", "source": "assets/images/1.png", "aspect": "4/5"},
    {"type": "image", "source": "assets/images/1.png", "aspect": "0:5"},
    {"type": "image", "source": "assets/images/1.png", "aspect": "4:5", "focus": "top"},
    {"type": "ai", "prompt": "x", "content_type": "video", "aspect": "9:16"},
    {"type": "html", "html": "<p>x</p>", "aspect": "4:5"},
    {"type": "icon", "name": "mdi:home", "aspect": "1:1"},
])
def test_schema_recusa(el):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body_with(el))


# ---------- prepare ----------


def _body(elements: list[dict]) -> dict:
    b = copy.deepcopy(fixture("short_scenes"))
    b["scenes"] = [{"narration": "oi", "visual_elements": elements}]
    return b


@needs_ffmpeg
def test_prepare_image_com_aspect_grava_recorte(client, session, token, work):
    src = _png(settings.STORAGE_DIR / work / "foto.png", 1920, 1080)
    before = _sha(src)
    _, scenes = _run(client, session, token, _body([{"type": "image", "source": f"{work}/foto.png", "aspect": "4:5"}]))
    el = scenes[0].resolved["scene"]["visual_elements"][0]
    assert el["key"] == f"{work}/foto.crop_4x5_center.png"
    assert (el["width"], el["height"]) == (864, 1080)
    assert _sha(src) == before  # original intacto
    assert LocalStorage().exists(el["key"])


@needs_ffmpeg
def test_prepare_ai_com_aspect_grava_recorte(client, session, token, cstorage, monkeypatch):
    from app.generators import ai_image

    def fake_ai(spec, storage, stem):  # o stub de teste devolve 1x1; aqui um quadro 1024x1024 real
        key = f"{stem}.png"
        _png(storage.local_path(key), 1024, 1024)
        return {"key": key, "type": "image", "width": 1024, "height": 1024, "duration_ms": None}

    monkeypatch.setattr(ai_image, "generate", fake_ai)
    _, scenes = _run(client, session, token, _body([{"type": "ai", "prompt": "hacker", "aspect": "4:5"}]))
    el = scenes[0].resolved["scene"]["visual_elements"][0]
    assert ".crop_4x5_center." in el["key"]
    assert abs(el["width"] / el["height"] - 0.8) < 0.01


def test_prepare_sem_aspect_nao_recorta(client, session, token, cstorage):
    _, scenes = _run(client, session, token, _body([{"type": "ai", "prompt": "hacker"}]))
    assert ".crop_" not in scenes[0].resolved["scene"]["visual_elements"][0]["key"]
