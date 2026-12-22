"""Cache persistente do studio (`--work-dir`), resolução do binário (venv x uv) e limpeza (`prune_studio_cache`)."""

import os
import shlex
import shutil
import sys
import time
from pathlib import Path

import pytest

from app.core.config import settings
from worker import cleanup as cleanup_mod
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


def test_race_scratch_some_no_meio_da_passada(cache_dir, monkeypatch):
    """Scratch some entre a listagem e a checagem (studio terminou/limpou): a passada segue, sem exceção."""
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    corrida = _scratch(cache_dir, "corrida", 7 * 3600, now)
    velho = _touch(cache_dir / "velho.png", 8 * 86400, now)
    real = cleanup_mod._newest_mtime

    def some_antes_do_stat(d):
        shutil.rmtree(d)  # outro processo apaga logo antes
        return real(d)

    monkeypatch.setattr(cleanup_mod, "_newest_mtime", some_antes_do_stat)
    removed = prune_studio_cache(cache_dir, now=now)
    assert removed == ["velho.png"] and not velho.exists() and not corrida.exists()


def test_race_arquivo_some_antes_do_unlink(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    a = _touch(cache_dir / "a.png", 8 * 86400, now)
    b = _touch(cache_dir / "b.png", 8 * 86400, now)
    real_lstat = cleanup_mod.os.lstat
    sumido = {"n": 0}

    def lstat_com_race(path, *args, **kw):
        if str(path).endswith("a.png") and sumido["n"] == 0:
            sumido["n"] += 1
            a.unlink()  # sumiu depois da listagem
        return real_lstat(path, *args, **kw)

    monkeypatch.setattr(cleanup_mod.os, "lstat", lstat_com_race)
    removed = prune_studio_cache(cache_dir, now=now)
    assert removed == ["b.png"] and not b.exists()


def test_erro_de_permissao_no_unlink_nao_aborta(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    travado = _touch(cache_dir / "a_travado.png", 8 * 86400, now)
    ok = _touch(cache_dir / "b.png", 8 * 86400, now)
    real_unlink = Path.unlink

    def unlink_negado(self, *a, **kw):
        if self.name == "a_travado.png":
            raise PermissionError("negado")
        return real_unlink(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", unlink_negado)
    removed = prune_studio_cache(cache_dir, now=now)
    assert removed == ["b.png"] and travado.exists() and not ok.exists()


def test_symlink_nao_e_apagado_nem_contado(tmp_path, cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 0)
    now = time.time()
    fora = tmp_path / "fora"
    alvo = _scratch(fora.parent, "fora_alvo", 7 * 3600, now, size=5000)  # scratch "real" fora do cache
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{SCRATCH_PREFIX}link").symlink_to(alvo, target_is_directory=True)
    link_arq = cache_dir / "arq_link.png"
    link_arq.symlink_to(fora.parent / "x.png") if False else None
    real_arq = tmp_path / "real.png"
    _touch(real_arq, 8 * 86400, now, size=10)
    link_arq.symlink_to(real_arq)
    prune_studio_cache(cache_dir, now=now)
    assert alvo.exists()  # scratch apontado por symlink intocado
    assert real_arq.exists()  # arquivo alvo de symlink intocado
    assert (cache_dir / f"{SCRATCH_PREFIX}link").is_symlink()
    assert link_arq.is_symlink()


@pytest.fixture
def pasta_ilegivel():
    """Pastas com chmod restrito: restauradas no teardown para o tmp_path poder ser limpo."""
    alterados: list[Path] = []

    def travar(p: Path, modo: int) -> None:
        alterados.append(p)
        os.chmod(p, modo)

    yield travar
    for p in alterados:
        os.chmod(p, 0o755)


def test_subpasta_ilegivel_no_scratch_nao_aborta_nem_apaga(cache_dir, monkeypatch, pasta_ilegivel):
    """Scratch órfão (>6h) com subpasta sem permissão de leitura e arquivo recente dentro: não é removido,
    a passada segue e os demais itens são processados."""
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 1)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    x = _scratch(cache_dir, "x", 7 * 3600, now)
    sub = x / "sub"
    _touch(sub / "recente.wav", 10, now)
    pasta_ilegivel(sub, 0o311)  # wx--x--x: não lista, o arquivo recente fica invisível
    os.utime(sub, (now - 7 * 3600, now - 7 * 3600))  # sub também órfão: só o erro de listagem salva o scratch
    os.utime(x, (now - 7 * 3600, now - 7 * 3600))  # criar sub mexeu no mtime do scratch: volta ao órfão
    outro = _scratch(cache_dir, "outro", 7 * 3600, now)
    velho = _touch(cache_dir / "velho.png", 8 * 86400, now)
    removed = prune_studio_cache(cache_dir, now=now)
    assert sorted(removed) == sorted(["velho.png", f"{SCRATCH_PREFIX}outro"])
    assert x.exists() and (x / "mix.wav").exists() and not outro.exists() and not velho.exists()


def test_erro_de_lstat_em_newest_mtime_devolve_inf(cache_dir, monkeypatch):
    now = time.time()
    d = _scratch(cache_dir, "lstat", 7 * 3600, now)
    real_lstat = cleanup_mod.os.lstat

    def lstat_negado(path, *a, **kw):
        if str(path).endswith("mix.wav"):
            raise PermissionError("negado")
        return real_lstat(path, *a, **kw)

    monkeypatch.setattr(cleanup_mod.os, "lstat", lstat_negado)
    assert cleanup_mod._newest_mtime(d) == float("inf")


def test_listagem_com_erro_em_newest_mtime_devolve_inf(cache_dir, pasta_ilegivel):
    now = time.time()
    d = _scratch(cache_dir, "listagem", 7 * 3600, now)
    sub = d / "sub"
    _touch(sub / "a.wav", 10, now)
    pasta_ilegivel(sub, 0o311)
    os.utime(d, (now - 7 * 3600, now - 7 * 3600))
    assert cleanup_mod._newest_mtime(d) == float("inf")


def test_removed_so_lista_o_que_saiu(cache_dir, monkeypatch):
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_AGE_D", 0)
    monkeypatch.setattr(settings, "STUDIO_CACHE_MAX_MB", 2048)
    now = time.time()
    _scratch(cache_dir, "ativo", 10, now)  # recente: fica
    assert prune_studio_cache(cache_dir, now=now) == []
