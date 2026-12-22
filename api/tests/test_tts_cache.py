"""Cache de TTS/Whisper dentro do conteúdo (`contents/<uid>/_cache`): reuso no mesmo conteúdo, nunca entre conteúdos."""

import pytest

from app.core.config import settings
from app.generators import tts
from app.generators.timestamps import whisper
from app.core.storage import LocalStorage

CFG = {"provider": "google", "voice": "pt-BR-Test", "language_code": "pt-BR"}
FX = None


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(settings, "FAKE_GENERATORS", True)
    return LocalStorage()


@pytest.fixture
def sintese(monkeypatch):
    """Conta as sínteses reais (o provedor é substituído por um contador; a saída é determinística)."""
    calls = []
    real = tts._synth

    def contado(text, cfg, storage):
        calls.append(text)
        return real(text, cfg, storage)

    monkeypatch.setattr(tts, "_synth", contado)
    return calls


def test_mesmo_conteudo_reaproveita_sintese(st, sintese):
    a = tts.narrate("olá mundo", CFG, st, "contents/u1/scenes/01", fx=FX, cache_dir="contents/u1/_cache")
    b = tts.narrate("olá mundo", CFG, st, "contents/u1/scenes/01", fx=FX, cache_dir="contents/u1/_cache")
    assert len(sintese) == 1
    assert a["words"] == b["words"] and a["duration_ms"] == b["duration_ms"]
    assert st.get(b["audio_key"]) == st.get(a["audio_key"])


def test_outro_conteudo_nao_reaproveita(st, sintese):
    tts.narrate("olá mundo", CFG, st, "contents/u1/scenes/01", fx=FX, cache_dir="contents/u1/_cache")
    tts.narrate("olá mundo", CFG, st, "contents/u2/scenes/01", fx=FX, cache_dir="contents/u2/_cache")
    assert len(sintese) == 2


def test_config_ou_texto_diferente_nao_reaproveita(st, sintese):
    tts.narrate("olá", CFG, st, "contents/u1/scenes/01", cache_dir="contents/u1/_cache")
    tts.narrate("olá", {**CFG, "voice": "outra"}, st, "contents/u1/scenes/01", cache_dir="contents/u1/_cache")
    tts.narrate("tchau", CFG, st, "contents/u1/scenes/01", cache_dir="contents/u1/_cache")
    assert len(sintese) == 3


def test_sem_cache_dir_nao_grava_nada(st, sintese, tmp_path):
    tts.narrate("olá", CFG, st, "contents/u1/scenes/01")
    tts.narrate("olá", CFG, st, "contents/u1/scenes/01")
    assert len(sintese) == 2
    assert not (tmp_path / "contents" / "u1" / "_cache").exists()


def test_whisper_cache_por_audio_modelo_idioma(st, monkeypatch, tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"AUDIO")
    chamadas = []

    def fake_runner(mode, params, timeout=1800):
        chamadas.append(params)
        return {"words": [{"word": "oi", "start_ms": 0, "end_ms": 300}]}

    monkeypatch.setattr(whisper, "run_runner", fake_runner)
    d = tmp_path / "wc"
    w1 = whisper.transcribe(audio, language="pt", cache_dir=d)
    w2 = whisper.transcribe(audio, language="pt", cache_dir=d)
    assert w1 == w2 and len(chamadas) == 1
    whisper.transcribe(audio, language="en", cache_dir=d)  # idioma diferente: outra chave
    assert len(chamadas) == 2
    assert len(list(d.glob("*.json"))) == 2
