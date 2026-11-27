import pytest

from app.assets import service
from app.core.config import settings
from tests.test_auth import _token


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    (tmp_path / "assets/fonts/Inter").mkdir(parents=True)
    (tmp_path / "assets/fonts/Inter/Inter-Bold.ttf").write_bytes(b"x" * 10)
    (tmp_path / "assets/music/calm").mkdir(parents=True)
    (tmp_path / "assets/music/calm/a.mp3").write_bytes(b"y")
    (tmp_path / "assets/music/.gitkeep").write_bytes(b"")
    (tmp_path / "contents").mkdir()
    return tmp_path


def _auth(session):
    return {"Authorization": f"Bearer {_token(session)}"}


def test_sem_token(client, storage):
    assert client.get("/assets").status_code == 401


def test_lista_tudo(client, session, storage):
    r = client.get("/assets", headers=_auth(session))
    assert r.status_code == 200
    assert r.json() == [
        {"key": "assets/fonts/Inter/Inter-Bold.ttf", "kind": "fonts", "size_bytes": 10},
        {"key": "assets/music/calm/a.mp3", "kind": "music", "size_bytes": 1},
    ]


def test_filtra(client, session, storage):
    h = _auth(session)
    assert [a["key"] for a in client.get("/assets?kind=music", headers=h).json()] == ["assets/music/calm/a.mp3"]
    assert [a["key"] for a in client.get("/assets?q=inter", headers=h).json()] == ["assets/fonts/Inter/Inter-Bold.ttf"]
    assert client.get("/assets?kind=nada", headers=h).status_code == 422


def test_resolve_key(storage):
    assert service.resolve_key("assets/fonts/Inter/Inter-Bold.ttf") is not None
    assert service.resolve_key("assets/music/calm") is not None  # pasta (type: directory)
    assert service.resolve_key("assets/fonts/nao.ttf") is None
    assert service.resolve_key("assets/../contents") is None
    assert service.resolve_key("assets") is None
