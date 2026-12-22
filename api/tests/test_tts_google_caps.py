"""Chirp3-HD: normalização de caixa alta (`normalize_caps`, `keep_caps`) no texto enviado ao Google."""

import pytest
from pydantic import TypeAdapter, ValidationError

from app.contents.schemas import Tts
from app.core.config import settings
from app.core.storage import LocalStorage
from app.generators import media_probe, tts
from app.generators.tts import google

CHIRP = "pt-BR-Chirp3-HD-Puck"
NEURAL = "pt-BR-Neural2-B"


@pytest.mark.parametrize(
    "text, keep, expected",
    [
        ("ELA ESTÁ EM ISAÍAS, CAPÍTULO QUARENTA E UM.", None, "Ela está em isaías, capítulo quarenta e um."),
        ("JESUS INRI", ["INRI"], "Jesus INRI"),
        ("JESUS INRI", None, "Jesus inri"),
        ("Oi EU vou", None, "Oi eu vou"),
        ("Inri chegou", ["INRI"], "Inri chegou"),
        ("Ele disse. EU SOU! SIM? NÃO", None, "Ele disse. Eu sou! Sim? Não"),
        ("EU", None, "Eu"),
        ("E o BR 2024 e 3.5", None, "E o br 2024 e 3.5"),
        ("ÓTIMO\nNOVA LINHA", None, "Ótimo\nnova linha"),
        ("JESUS", [], "Jesus"),
        ("JESUS", ["jesus"], "Jesus"),
        ("", None, ""),
    ],
)
def test_normalize_caps(text, keep, expected):
    assert google.normalize_caps(text, keep) == expected


def test_keep_caps_e_exato_case_sensitive():
    assert google.normalize_caps("BR Br br", ["BR"]) == "BR Br br"


def test_payload_chirp_normaliza_texto():
    p = google.build_payload("ELA ESTÁ EM ISAÍAS", {"voice": CHIRP, "keep_caps": None})
    assert p["input"]["text"] == "Ela está em isaías"


def test_payload_chirp_respeita_keep_caps():
    p = google.build_payload("JESUS INRI", {"voice": CHIRP, "keep_caps": ["INRI"]})
    assert p["input"]["text"] == "Jesus INRI"


def test_payload_chirp_sem_speaking_rate():
    p = google.build_payload("OI", {"voice": CHIRP, "speaking_rate": 1.2, "pitch": 1})
    assert "speakingRate" not in p["audioConfig"] and "pitch" not in p["audioConfig"]
    assert p["input"]["text"] == "Oi"


def test_payload_neural2_nao_normaliza():
    p = google.build_payload("ELA ESTÁ EM ISAÍAS", {"voice": NEURAL, "keep_caps": ["X"]})
    assert p["input"]["text"] == "ELA ESTÁ EM ISAÍAS"


def test_schema_tts_google_aceita_keep_caps():
    t = TypeAdapter(Tts).validate_python(
        {"provider": "google", "voice": CHIRP, "keep_caps": ["INRI", "BR"]}
    )
    assert t.keep_caps == ["INRI", "BR"]


def test_schema_tts_google_keep_caps_default_none():
    t = TypeAdapter(Tts).validate_python({"provider": "google", "voice": CHIRP})
    assert t.keep_caps is None


def test_schema_tts_google_rejeita_campo_desconhecido():
    with pytest.raises(ValidationError):
        TypeAdapter(Tts).validate_python({"provider": "google", "voice": CHIRP, "keep": ["X"]})


@pytest.fixture
def real(monkeypatch, cstorage):
    monkeypatch.setattr(settings, "FAKE_GENERATORS", False)
    return LocalStorage()


def test_narrate_passa_texto_original_ao_route(real, monkeypatch):
    seen = {}
    monkeypatch.setattr(google, "synthesize", lambda text, cfg: (seen.setdefault("synth", text), b"MP3")[1])
    monkeypatch.setattr(media_probe, "duration_ms", lambda p: 1000)

    def fake_route(provider, native, audio_path, text, duration_ms, language, **kw):
        seen["route"] = text
        return [{"word": "JESUS", "start_ms": 0, "end_ms": 900}], "whisper"

    monkeypatch.setattr(tts.timestamps, "route", fake_route)
    cfg = {"provider": "google", "voice": CHIRP, "keep_caps": ["INRI"]}
    tts.narrate("JESUS INRI", cfg, real, "contents/u/scenes/01")
    assert seen["route"] == "JESUS INRI"
    assert seen["synth"] == "JESUS INRI"  # normalização acontece em build_payload, dentro de synthesize
