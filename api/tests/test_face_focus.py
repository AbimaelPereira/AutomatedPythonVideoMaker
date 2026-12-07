"""Detecção de rosto para `focus: face` (`app/generators/face_focus.py`)."""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.generators.face_focus import detect

FIXTURES = Path(__file__).parent / "fixtures"
FACE = FIXTURES / "face.jpg"  # Grace Hopper (foto de domínio público, amostra do matplotlib)


def _png(path: Path, arr: np.ndarray) -> Path:
    import cv2

    cv2.imwrite(str(path), arr)
    return path


def test_imagem_com_rosto_devolve_ponto_normalizado():
    p = detect(FACE)
    assert p is not None
    assert 0 <= p["x"] <= 1 and 0 <= p["y"] <= 1
    # rosto no terço superior central da foto (600x512)
    assert 0.4 < p["x"] < 0.6 and 0.2 < p["y"] < 0.5


def test_imagem_lisa_sem_rosto_devolve_none(tmp_path):
    arr = np.full((480, 360, 3), 128, dtype=np.uint8)
    assert detect(_png(tmp_path / "liso.png", arr)) is None


def test_arquivo_invalido_devolve_none(tmp_path):
    bad = tmp_path / "lixo.jpg"
    bad.write_bytes(b"isso nao e uma imagem")
    assert detect(bad) is None
    assert detect(tmp_path / "nao_existe.png") is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sem ffmpeg")
def test_video_com_rosto_devolve_ponto(tmp_path):
    mp4 = tmp_path / "rosto.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(FACE), "-t", "2", "-r", "25",
         "-pix_fmt", "yuv420p", "-vf", "scale=600:-2", str(mp4)],
        check=True, timeout=120,
    )
    p = detect(mp4)
    assert p is not None
    assert 0.4 < p["x"] < 0.6 and 0.2 < p["y"] < 0.5
