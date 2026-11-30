"""Pós-processamento da narração (contrato 2026-11-30-narration-postprocess.md)."""

import copy
import json
import shutil
import subprocess

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.contents.defaults import SILENCE_PRESETS
from app.contents.models import Content
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from app.contents.settings import deep_merge, effective
from app.generators import media_probe, narration_fx as nfx
from tests.helpers import fixture
from tests.test_prepare import _run

# ---------- remap (função pura) ----------

KEPT = [(0, 1000, 0), (3000, 5000, 1000)]  # corte de 2000 ms; final = 3000


def _w(s, e, w="x"):
    return {"word": w, "start_ms": s, "end_ms": e}


def test_remap_cortes_no_meio():
    out = nfx.remap_words([_w(500, 900), _w(3100, 3500)], KEPT, 3000)
    assert [(w["start_ms"], w["end_ms"]) for w in out] == [(500, 900), (1100, 1500)]


def test_remap_palavra_atravessa_corte():
    out = nfx.remap_words([_w(800, 3200)], KEPT, 3000)
    assert (out[0]["start_ms"], out[0]["end_ms"]) == (800, 1200)


def test_remap_palavra_dentro_do_corte():
    out = nfx.remap_words([_w(1500, 2500)], KEPT, 3000)
    assert out[0]["start_ms"] == 1000 and out[0]["end_ms"] == 1001


def test_remap_bordas_e_garantias():
    words = [_w(0, 0), _w(4900, 6000), _w(6000, 7000), _w(7000, 7000)]
    out = nfx.remap_words(words, KEPT, 3000)
    starts = [w["start_ms"] for w in out]
    assert starts == sorted(starts)
    assert all(w["end_ms"] >= w["start_ms"] + 1 and w["end_ms"] <= 3000 for w in out)


def test_remap_preserva_outros_campos():
    assert nfx.remap_words([{**_w(0, 10), "k": 1}], KEPT, 3000)[0]["k"] == 1


def test_remap_sem_fala_kept_inteiro():
    out = nfx.remap_words([_w(100, 200)], [(0, 1000, 0)], 1000)
    assert (out[0]["start_ms"], out[0]["end_ms"]) == (100, 200)


def test_speech_intervals():
    # silêncio 1.0-2.0 s e 4.5 s ate o fim (5 s); keep 100 ms
    got = nfx.speech_intervals([(1.0, 2.0), (4.5, 5.0)], 5000, 100)
    assert got == [(0, 1100), (1900, 4600)]
    assert nfx.speech_intervals([(0.0, 5.0)], 5000, 0) == []  # sem fala
    assert nfx.speech_intervals([], 5000, 100) == [(0, 5000)]
    # keep grande une trechos
    assert nfx.speech_intervals([(1.0, 1.1)], 3000, 200) == [(0, 3000)]


def test_filtros():
    assert "asetrate=48000*0.950000" in nfx.pitch_filter(0.95)
    assert "atempo=1.052632" in nfx.pitch_filter(0.95)
    assert nfx.pitch_filter(0.5).count("atempo") == 1
    c = nfx.resolve({"voice_fx": {"compressor": 4}})["compressor"]
    assert c["ratio"] == 4 and c["threshold_db"] == -18.0
    assert "acompressor=threshold=-18.0dB:ratio=4:" in nfx.compressor_filter(c) or "ratio=4" in nfx.compressor_filter(c)


# ---------- presets / schema / merge ----------


def test_presets_e_override():
    assert nfx.resolve(None) == {"silence": None, "pitch": None, "compressor": None}
    assert nfx.resolve({"silence_removal": {}})["silence"] == SILENCE_PRESETS["normal"]
    assert nfx.resolve({"silence_removal": {"preset": "tight"}})["silence"] == SILENCE_PRESETS["tight"]
    s = nfx.resolve({"silence_removal": {"preset": "relaxed", "min_silence_ms": 400}})["silence"]
    assert s == {**SILENCE_PRESETS["relaxed"], "min_silence_ms": 400}
    assert SILENCE_PRESETS["tight"] == {"threshold_db": -45.0, "min_silence_ms": 600, "keep_silence_ms": 80}
    assert nfx.resolve({"voice_fx": {"pitch_shift": 1.0}})["pitch"] is None
    assert nfx.resolve({"voice_fx": {}}) == {"silence": None, "pitch": None, "compressor": None}


def _req(fx):
    b = fixture("short_scenes")
    b["settings"]["narration_fx"] = fx
    return b


@pytest.mark.parametrize("fx", [
    {"silence_removal": {"preset": "tight"}, "voice_fx": {"pitch_shift": 0.95, "compressor": 4}},
    {"voice_fx": {"compressor": {"ratio": 3, "makeup_db": 2}}},
    None,
])
def test_schema_valido(fx):
    ContentRequest.model_validate(_req(fx))


@pytest.mark.parametrize("fx", [
    {"silence_removal": {"preset": "x"}},
    {"silence_removal": {"threshold_db": 5}},
    {"silence_removal": {"min_silence_ms": 50}},
    {"voice_fx": {"pitch_shift": 3}},
    {"voice_fx": {"compressor": 50}},
    {"voice_fx": {"compressor": {"nope": 1}}},
    {"outro": 1},
])
def test_schema_invalido(fx):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_req(fx))


def test_image_recusa_narration_fx():
    d = fixture("image_carousel")
    d["settings"] = {**(d.get("settings") or {}), "narration_fx": {"voice_fx": {"pitch_shift": 0.9}}}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_merge_marca_para_cena():
    brand = {"narration_fx": {"silence_removal": {"preset": "tight"}, "voice_fx": {"pitch_shift": 0.9}}}
    st, _, _ = effective(brand, {"ratio": "9:16", "quality": "medium"}, {"narration_fx": {"voice_fx": {"compressor": 4}}},
                         {"narration_fx": {"silence_removal": {"keep_silence_ms": 50}}})
    assert st["narration_fx"] == {"silence_removal": {"preset": "tight", "keep_silence_ms": 50},
                                  "voice_fx": {"pitch_shift": 0.9, "compressor": 4}}
    off, _, _ = effective(brand, {"ratio": "9:16", "quality": "medium"}, None, {"narration_fx": None})
    assert "narration_fx" not in off
    off2, _, _ = effective(brand, {"ratio": "9:16", "quality": "medium"}, None,
                           {"narration_fx": {"silence_removal": None}})
    assert "silence_removal" not in off2["narration_fx"]
    assert deep_merge(brand, {"narration_fx": None}) == {}


def test_sem_narration_fx_nao_aparece_no_effective():
    st, _, _ = effective({}, {"ratio": "9:16", "quality": "medium"}, None, None)
    assert "narration_fx" not in st


# ---------- prepare FAKE ----------

FX = {"silence_removal": {"preset": "tight"}, "voice_fx": {"pitch_shift": 0.95, "compressor": 4}}


def _first_scene(client, session, token, body):
    body["scenes"] = body["scenes"][:2]
    c, scenes = _run(client, session, token, body)
    return c, scenes[0]


def test_prepare_fake_corta_e_remapeia(client, session, token, cstorage):
    _, base = _first_scene(client, session, token, fixture("short_scenes"))
    c, sc = _first_scene(client, session, token, _req(FX))
    r = sc.resolved
    ResolvedVideoScene.model_validate(r)
    sdir = f"contents/{c.uid}/scenes/{sc.position:02d}"
    n = r["scene"]["narration"]
    assert n["audio_key"] == f"{sdir}/narration.wav"
    assert (cstorage / f"{sdir}/narration.raw.mp3").is_file()
    assert (cstorage / n["audio_key"]).is_file()
    assert r["scene"]["duration_ms"] == base.resolved["scene"]["duration_ms"] - nfx.FAKE_CUT_MS
    words = n["words"]
    assert words[-1]["end_ms"] <= 800 and [w["start_ms"] for w in words] == sorted(w["start_ms"] for w in words)
    assert json.loads((cstorage / n["timestamps_key"]).read_text()) == words
    assert "narration_fx" not in json.dumps(r)
    assert n["timestamps_source"] == "native"


def test_prepare_sem_fx_identico(client, session, token, cstorage):
    c, sc = _first_scene(client, session, token, fixture("short_scenes"))
    sdir = f"contents/{c.uid}/scenes/{sc.position:02d}"
    assert sc.resolved["scene"]["narration"]["audio_key"] == f"{sdir}/narration.mp3"
    assert not (cstorage / f"{sdir}/narration.raw.mp3").exists()
    assert not (cstorage / f"{sdir}/narration.wav").exists()


def test_prepare_cena_null_desliga(client, session, token, cstorage):
    b = _req(FX)
    b["scenes"][0]["narration_fx"] = None
    c, sc = _first_scene(client, session, token, b)
    assert sc.resolved["scene"]["narration"]["audio_key"].endswith("narration.mp3")


def test_prepare_so_voice_fx_nao_corta(client, session, token, cstorage):
    _, base = _first_scene(client, session, token, fixture("short_scenes"))
    c, sc = _first_scene(client, session, token, _req({"voice_fx": {"pitch_shift": 0.9}}))
    assert sc.resolved["scene"]["duration_ms"] == base.resolved["scene"]["duration_ms"]
    assert sc.resolved["scene"]["narration"]["audio_key"].endswith("narration.wav")


def test_prepare_whisper_roda_no_audio_final(client, session, token, cstorage):
    b = _req({"silence_removal": {}})
    b["scenes"][0]["tts"] = {"provider": "kokoro", "voice": "pf_dora"}
    _, sc = _first_scene(client, session, token, b)
    n = sc.resolved["scene"]["narration"]
    assert n["timestamps_source"] == "whisper" and n["audio_key"].endswith("narration.wav")
    assert n["words"][-1]["end_ms"] <= sc.resolved["scene"]["duration_ms"]


# ---------- ffmpeg real ----------

pytestmark_ff = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sem ffmpeg")


@pytestmark_ff
def test_ffmpeg_real_corta_silencio(tmp_path):
    src = tmp_path / "in.wav"
    # 1 s tom, 2 s silêncio, 1 s tom
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=440:d=1",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2", "-f", "lavfi", "-i", "sine=f=440:d=1",
         "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1[o]", "-map", "[o]", "-ar", "48000", "-ac", "1", str(src)],
        check=True)
    dur = media_probe.duration_ms(src)
    cfg = nfx.resolve({"silence_removal": {"preset": "tight"}, "voice_fx": {"pitch_shift": 0.95, "compressor": 4}})
    data, final, kept = nfx.process(src, dur, cfg, fake=False)
    assert kept is not None and len(kept) == 2
    assert 2000 < final < 2500 and final < dur - 1000
    out = tmp_path / "out.wav"
    out.write_bytes(data)
    assert abs(media_probe.duration_ms(out) - final) < 5
    words = nfx.remap_words([_w(500, 900), _w(3200, 3800)], kept, final)
    assert words[1]["start_ms"] < 1500 and words[1]["end_ms"] <= final


@pytestmark_ff
def test_local_file_com_fx_nao_sobrescreve_original(cstorage):
    from app.generators import tts
    from app.core.storage import LocalStorage

    storage = LocalStorage()
    src = cstorage / "assets/narrations/user.wav"
    src.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=1", str(src)], check=True)
    before = src.read_bytes()
    out = tts.narrate("oi", {"provider": "local_file", "audio_file": "assets/narrations/user.wav"},
                      storage, "contents/x/scenes/01", fx={"silence_removal": {"preset": "tight"}})
    assert src.read_bytes() == before
    assert out["raw_audio_key"] == "assets/narrations/user.wav"
    assert out["audio_key"] == "contents/x/scenes/01/narration.wav"


def test_so_voice_fx_limita_words_a_duracao_final():
    words = [{"word": "a", "start_ms": 0, "end_ms": 500}, {"word": "b", "start_ms": 500, "end_ms": 1000}]
    out = nfx.remap_words(words, [(0, 1000, 0)], 990)
    assert out[-1]["end_ms"] == 990 and out[0] == words[0]
