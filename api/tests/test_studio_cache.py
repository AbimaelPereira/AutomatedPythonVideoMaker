"""Cache persistente do studio (`--work-dir`), resolução do binário (venv x uv) e limpeza (`prune_studio_cache`)."""

import os
import shlex
import sys
import time

import pytest

from app.core.config import settings
from worker import studio as studio_mod
from worker.cleanup import SCRATCH_PREFIX, prune_studio_cache
from worker.studio import run_studio, studio_argv

ARGV_BIN = """
import json, sys
print(json.dumps({"ok": True, "command": sys.argv[1], "out": "/x", "elapsed_ms": 1, "argv": sys.argv[1:]}))
"""


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    d = tmp_path / "_studio_cache"
    monkeypatch.setattr(settings, "STUDIO_CACHE_DIR", d)
    return d


def test_run_studio_passa_work_dir(tmp_path, monkeypatch, cache_dir):
    w = tmp_path / "argv.py"
    w.write_text(ARGV_BIN)
    monkeypatch.setattr(settings, "STUDIO_BIN", f"{shlex.quote(sys.executable)} {shlex.quote(str(w))}")
    out = run_studio("frame", ["--input", "-"])
    assert out["argv"] == ["frame", "--work-dir", str(cache_dir), "--input", "-"]
    assert cache_dir.is_dir()


def test_studio_bin_explicito_sem_fallback(tmp_path, monkeypatch):
    venv = tmp_path / "studio" / ".venv" / "bin" / "studio"
    venv.parent.mkdir(parents=True)
    venv.write_text("")
    monkeypatch.setattr(studio_mod, "STUDIO_PROJECT", tmp_path / "studio")
    monkeypatch.setattr(settings, "STUDIO_BIN", "/opt/studio/bin/studio --x")
    assert studio_argv() == ["/opt/studio/bin/studio", "--x"]


def test_default_usa_venv_quando_existe(tmp_path, monkeypatch):
    venv = tmp_path / ".venv" / "bin" / "studio"
    venv.parent.mkdir(parents=True)
    venv.write_text("")
    monkeypatch.setattr(studio_mod, "STUDIO_PROJECT", tmp_path)
    monkeypatch.setattr(settings, "STUDIO_BIN", None)
    assert studio_argv() == [str(venv)]


def test_default_sem_venv_usa_uv(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_mod, "STUDIO_PROJECT", tmp_path)  # sem .venv
    monkeypatch.setattr(settings, "STUDIO_BIN", None)
    assert studio_argv() == ["uv", "run", "--quiet", "--project", str(tmp_path), "studio"]


def _touch(path, age_s: float, now: float, size: int = 10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (now - age_s, now - age_s))
    return path


def test_prune_remove_so_o_vencido(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 7)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    old = _touch(cache_dir / "textbox_a.png", 8 * 86400, now)
    fresh = _touch(cache_dir / "textbox_b.png", 2 * 86400, now)
    assert prune_studio_cache(cache_dir, now=now) == ["textbox_a.png"]
    assert not old.exists() and fresh.exists()


def test_prune_respeita_limite_de_mb_lru(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 0)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 1)
    now = time.time()
    big = 400 * 1024
    a = _touch(cache_dir / "a.png", 3 * 3600, now, size=big)
    b = _touch(cache_dir / "b.png", 2 * 3600, now, size=big)
    c = _touch(cache_dir / "c.png", 1 * 3600, now, size=big)  # 1,2 MB no total: passa de 1 MB
    removed = prune_studio_cache(cache_dir, now=now)
    assert removed == ["a.png"] and not a.exists() and b.exists() and c.exists()


def _scratch(cache_dir, name, age_s: float, now: float, size: int = 10):
    d = cache_dir / f"{SCRATCH_PREFIX}{name}"
    _touch(d / "mix.wav", age_s, now, size=size)
    os.utime(d, (now - age_s, now - age_s))
    return d


def test_prune_remove_scratch_orfao_com_mais_de_6h(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 0)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    orfao = _scratch(cache_dir, "morto", 7 * 3600, now)
    removed = prune_studio_cache(cache_dir, now=now)
    assert "call-morto" in removed and not orfao.exists()


def test_prune_mantem_scratch_recente_mesmo_sem_limite(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 0)  # força LRU: o recente ainda fica
    now = time.time()
    ativo = _scratch(cache_dir, "ativo", 30, now)  # tocado há 30 s
    meio = _scratch(cache_dir, "meio", 2 * 3600, now)  # 2 h: não é órfão ainda
    assert prune_studio_cache(cache_dir, now=now) == []
    assert ativo.exists() and meio.exists()


def test_scratch_ativo_conta_no_limite_de_mb(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 0)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 1)
    now = time.time()
    big = 900 * 1024
    scratch = _scratch(cache_dir, "meio", 2 * 3600, now, size=big)  # ~0,9 MB ativo, não sai
    old = _touch(cache_dir / "antigo.png", 3 * 3600, now, size=big)  # soma passa de 1 MB: este sai
    removed = prune_studio_cache(cache_dir, now=now)
    assert removed == ["antigo.png"] and not old.exists() and scratch.exists()


def test_prune_pasta_inexistente(tmp_path):
    assert prune_studio_cache(tmp_path / "nao_existe") == []
