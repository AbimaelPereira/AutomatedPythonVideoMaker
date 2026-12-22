"""Testes rodam no banco da branch (schemas do database/flyway.toml), dentro de uma
transação que é desfeita no fim de cada teste: nada fica gravado."""

import os
import re
from pathlib import Path

_toml = (Path(__file__).resolve().parents[2] / "database" / "flyway.toml").read_text()
os.environ["FAKE_GENERATORS"] = "1"  # geradores com stubs determinísticos (sem rede/credencial)
os.environ["FAKE_STUDIO"] = "1"  # executores de render com marcadores (o teste `studio` desliga)
os.environ["FAKE_PUBLISHERS"] = "1"  # Google/Meta/R2/publisher falsos
os.environ["APP_SECRET_KEY"] = "dGVzdGUtdGVzdGUtdGVzdGUtdGVzdGUtdGVzdGUtMTI="  # chaves só de teste
os.environ["PUBLISHER_TOKEN_KEY"] = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
os.environ["PUBLISHER_WINDOW_DAYS"] = "7"
import tempfile  # noqa: E402

os.environ["STUDIO_CACHE_DIR"] = tempfile.mkdtemp(prefix="studio-cache-test-")  # cache do studio fora do storage real
os.environ["CLEANUP_MAX_AGE_H"] = "0"  # limpeza do storage desligada (test_cleanup chama purge direto)
os.environ["MYSQL_DBNAME"] = re.search(r'schemas\s*=\s*\[\s*"([^"]+)"', _toml).group(1)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.db import engine, get_session  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def session():
    conn = engine.connect()
    trans = conn.begin()
    s = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield s
    finally:
        s.close()
        trans.rollback()
        conn.close()


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def cstorage(tmp_path, monkeypatch):
    """Storage temporário com `assets/` apontando para os assets reais (só leitura)."""
    from tests.helpers import REAL_ASSETS

    (tmp_path / "assets").symlink_to(REAL_ASSETS)
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    monkeypatch.delenv("FAKE_FAIL_JOB_TYPES", raising=False)
    return tmp_path


@pytest.fixture
def token(session):
    from tests.helpers import token_for

    return token_for(session)
