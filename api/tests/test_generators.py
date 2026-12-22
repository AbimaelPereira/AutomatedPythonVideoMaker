"""Cada gerador isolado, com stub de rede/binários (modo real, sem credencial)."""

import base64
import json

import httpx
import pytest

from app.core.config import settings
from app.core.storage import LocalStorage
from app.generators import common, dedupe, http, media_probe, pick, remote_asset, timestamps
from app.generators.ai_image import gemini, modelscope, pollinations
from app.generators.timestamps.sanitize import sanitize
from app.generators.tts import polly
from app.remote_assets.service import Media


@pytest.fixture
def real(monkeypatch, cstorage):
    monkeypatch.setattr(settings, "FAKE_GENERATORS", False)
    return LocalStorage()


PNG = common.tiny_png()


def _resp(status=200, **kw):
    return httpx.Response(status, request=httpx.Request("GET", "https://x.test"), **kw)


# ---------- http ----------


def test_http_retry_429_depois_ok():
    seq = [_resp(429), _resp(503), _resp(200, content=b"ok")]
    client = httpx.Client(transport=httpx.MockTransport(lambda req: seq.pop(0)))
    sleeps = []
    r = http.get("https://x.test", client=client, sleep=sleeps.append)
    assert r.content == b"ok" and len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_http_400_nao_tenta_de_novo():
    calls = []
    client = httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(1) or _resp(404)))
    with pytest.raises(httpx.HTTPStatusError):
        http.get("https://x.test", client=client, sleep=lambda s: None)
    assert len(calls) == 1


def test_http_esgota_retries():
    client = httpx.Client(transport=httpx.MockTransport(lambda req: _resp(500)))
    with pytest.raises(httpx.HTTPStatusError):
        http.get("https://x.test", client=client, retries=2, sleep=lambda s: None)


# ---------- timestamps ----------


def test_sanitize_remove_alucinacao_do_fim():
    words = [{"word": "Olá", "start_ms": 0, "end_ms": 300}, {"word": "mundo", "start_ms": 300, "end_ms": 700},
             {"word": "Olá", "start_ms": 700, "end_ms": 900}]
    out = sanitize(words, "Olá, mundo", 800)
    assert [w["word"] for w in out] == ["Olá,", "mundo"]


def test_sanitize_overlap_empurra_start():
    words = [{"word": "a", "start_ms": 0, "end_ms": 500}, {"word": "b", "start_ms": 400, "end_ms": 900}]
    out = sanitize(words, "a b", 1000)
    assert out[1]["start_ms"] == 500


def test_route_nativo_usa_words_do_provedor():
    w = [{"word": "a", "start_ms": 0, "end_ms": 1}]
    assert timestamps.route("edge", w, audio_path="x", text="a", duration_ms=1) == (w, "native")
    assert timestamps.route("polly", w, audio_path="x", text="a", duration_ms=1)[1] == "native"


@pytest.mark.parametrize("provider", ["google", "kokoro", "local_file"])
def test_route_demais_passam_pelo_whisper(provider, monkeypatch):
    monkeypatch.setattr(settings, "FAKE_GENERATORS", False)
    monkeypatch.setattr(timestamps.whisper, "transcribe",
                        lambda p, language="pt", **kw: [{"word": "oi", "start_ms": 0, "end_ms": 400}])
    words, src = timestamps.route(provider, None, audio_path="x.mp3", text="oi", duration_ms=500)
    assert src == "whisper" and words == [{"word": "oi", "start_ms": 0, "end_ms": 400}]


def test_whisper_sem_venv_erro_claro(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "WHISPER_PYTHON", tmp_path / "nao-existe")
    with pytest.raises(RuntimeError, match="venv do Whisper"):
        timestamps.whisper.transcribe("x.mp3")


# ---------- tts ----------


def test_polly_marks_para_words():
    marks = [{"time": 0, "value": "Oi"}, {"time": 300, "value": "mundo"}, {"time": 700, "value": " "}]
    assert polly.marks_to_words(marks) == [
        {"word": "Oi", "start_ms": 0, "end_ms": 299}, {"word": "mundo", "start_ms": 300, "end_ms": 700}]


def test_polly_synthesize_com_cliente_stub():
    class Stream:
        def __init__(self, b):
            self.b = b

        def read(self):
            return self.b

    class Client:
        def synthesize_speech(self, **kw):
            if kw["OutputFormat"] == "mp3":
                return {"AudioStream": Stream(b"MP3")}
            return {"AudioStream": Stream(b'{"time":0,"type":"word","value":"Oi"}\n{"type":"sentence"}\n')}

    audio, words = polly.synthesize("Oi", {"voice": "Camila", "engine": "neural"}, client=Client())
    assert audio == b"MP3" and words[0]["word"] == "Oi"


def test_edge_retry_ate_conseguir(monkeypatch):
    from app.generators.tts import edge

    calls = []

    async def fake(text, cfg):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("NoAudioReceived")
        return b"A", [{"word": "x", "start_ms": 0, "end_ms": 1}]

    monkeypatch.setattr(edge, "_synth", fake)
    audio, words = edge.synthesize("x", {"voice": "v"}, sleep=lambda s: None)
    assert audio == b"A" and len(calls) == 3


def test_google_payload_chirp_ignora_rate_pitch():
    from app.generators.tts import google

    p = google.build_payload("oi", {"voice": "pt-BR-Chirp3-HD-Charon", "speaking_rate": 1.2, "pitch": 1})
    assert p["audioConfig"] == {"audioEncoding": "MP3"}
    p = google.build_payload("oi", {"voice": "pt-BR-Neural2-B", "speaking_rate": 1.2, "pitch": 1})
    assert p["audioConfig"]["speakingRate"] == 1.2


def test_google_synthesize_decodifica(monkeypatch):
    from app.generators.tts import google

    monkeypatch.setattr(google.http, "post",
                        lambda url, **kw: _resp(200, json={"audioContent": base64.b64encode(b"MP3").decode()}))
    assert google.synthesize("oi", {"voice": "pt-BR-Neural2-B"}, token="t") == b"MP3"


def test_local_file_le_do_storage(real):
    from app.generators.tts import local_file

    real.put("assets/narrations/n.wav", b"RIFF")
    assert local_file.read({"audio_file": "assets/narrations/n.wav"}, real) == (b"RIFF", "wav")
    with pytest.raises(FileNotFoundError):
        local_file.read({"audio_file": "assets/narrations/x.wav"}, real)


def test_narrate_real_com_edge_stub(real, monkeypatch):
    from app.generators import tts
    from app.generators.tts import edge

    monkeypatch.setattr(edge, "synthesize", lambda text, cfg: (b"MP3", [{"word": "oi", "start_ms": 0, "end_ms": 400}]))
    monkeypatch.setattr(media_probe, "duration_ms", lambda p: 1234)
    out = tts.narrate("oi", {"provider": "edge", "voice": "v"}, real, "contents/u/scenes/01")
    assert out["duration_ms"] == 1234 and out["timestamps_source"] == "native"
    assert "timestamps_key" not in out and not real.exists("contents/u/scenes/01/timestamps.json")


# ---------- IA ----------


def test_pollinations_fallback_de_modelo(monkeypatch):
    seen = []

    def fake_get(url, params=None, **kw):
        seen.append(params["model"])
        if params["model"] == "flux":
            raise RuntimeError("fora")
        return _resp(200, content=PNG, headers={"content-type": "image/png"})

    monkeypatch.setattr(pollinations.http, "get", fake_get)
    data, ct, model = pollinations.generate({"prompt": "gato", "width": 8, "height": 8})
    assert seen == ["flux", "zimage"] and data == PNG and model == "zimage"


def test_pollinations_sem_fallback(monkeypatch):
    monkeypatch.setattr(pollinations.http, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        pollinations.generate({"prompt": "g", "width": 8, "height": 8, "params": {"enable_fallback": False}})


def test_gemini_extrai_imagem(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    body = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png",
                                                                   "data": base64.b64encode(PNG).decode()}}]}}]}
    sent = {}

    def fake_post(url, json=None, **kw):
        sent.update(json)
        return _resp(200, json=body)

    monkeypatch.setattr(gemini.http, "post", fake_post)
    data, ct, model = gemini.generate({"prompt": "g", "width": 1080, "height": 1920})
    assert data == PNG and sent["generationConfig"]["imageConfig"]["aspectRatio"] == "9:16"


def test_gemini_sem_chave(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        gemini.generate({"prompt": "g", "width": 1, "height": 1})


def test_modelscope_post_e_poll(monkeypatch):
    monkeypatch.setattr(settings, "MODELSCOPE_TOKEN", "t")
    states = iter([{"task_status": "RUNNING"}, {"task_status": "SUCCEED", "output_images": ["https://img.test/a"]}])
    monkeypatch.setattr(modelscope.http, "post", lambda *a, **k: _resp(200, json={"task_id": "1"}))

    def fake_get(url, **kw):
        if url.startswith("https://img.test"):
            return _resp(200, content=PNG, headers={"content-type": "image/png"})
        return _resp(200, json=next(states))

    monkeypatch.setattr(modelscope.http, "get", fake_get)
    data, _, _ = modelscope.generate({"prompt": "g", "width": 8, "height": 8}, sleep=lambda s: None, poll_interval=0)
    assert data == PNG


def test_ai_image_grava_e_mede(real, monkeypatch):
    from app.generators import ai_image

    monkeypatch.setitem(ai_image.PROVIDERS, "pollinations", lambda spec: (PNG, "image/png", "flux"))
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(32, 64))
    out = ai_image.generate({"provider": "pollinations", "prompt": "g", "width": 30, "height": 60}, real, "contents/u/a")
    assert out == {"key": "contents/u/a.png", "width": 32, "height": 64, "model": "flux"} and real.exists(out["key"])


def test_ai_image_provider_desconhecido(real):
    from app.generators import ai_image

    with pytest.raises(ValueError):
        ai_image.generate({"provider": "dalle", "prompt": "g", "width": 1, "height": 1}, real, "x/a")


def test_ai_video_grava_com_duracao(real, monkeypatch):
    from app.generators import ai_video

    monkeypatch.setitem(ai_video.PROVIDERS, "gemini", lambda spec: (b"\x00\x00\x00\x18ftypmp42", "video/mp4", "veo-x"))
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(720, 1280, 8000))
    out = ai_video.generate({"provider": "gemini", "prompt": "g", "width": 720, "height": 1280}, real, "contents/u/v")
    assert out == {"key": "contents/u/v.mp4", "width": 720, "height": 1280, "duration_ms": 8000, "model": "veo-x"}


def test_pollinations_video_exige_content_type_de_video(monkeypatch):
    from app.generators.ai_video import pollinations as pv

    monkeypatch.setattr(pv.http, "get", lambda *a, **k: _resp(200, content=b"x", headers={"content-type": "text/html"}))
    with pytest.raises(RuntimeError):
        pv.generate({"prompt": "g", "width": 1, "height": 1, "params": {"enable_fallback": False}})


# ---------- remote_asset ----------


class Repo:
    def __init__(self, medias):
        self.medias, self.invalid, self.used = medias, [], []

    def candidates(self, slug, exclude=frozenset()):
        ok = [m for m in self.medias if m.id not in self.invalid]
        return [m for m in ok if m.id not in exclude] + [m for m in ok if m.id in exclude]

    def mark_invalid(self, i):
        self.invalid.append(i)

    def touch(self, i):
        self.used.append(i)


def test_remote_asset_falha_marca_invalid_e_tenta_a_proxima(real, monkeypatch):
    repo = Repo([Media(1, "https://x.test/bad.png", "image", "png"), Media(2, "https://x.test/ok.png", "image", "png")])

    def fake_get(url, **kw):
        if "bad" in url:
            raise httpx.ConnectError("x")
        return _resp(200, content=PNG, headers={"content-type": "image/png"})

    monkeypatch.setattr(remote_asset.http, "get", fake_get)
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(10, 20))
    out = remote_asset.fetch("s", repo, real, "contents/u/r")
    assert repo.invalid == [1] and repo.used == [2]
    assert out["key"] == "contents/u/r.png" and out["type"] == "image" and (out["width"], out["height"]) == (10, 20)


def test_remote_asset_todas_falham(real, monkeypatch):
    repo = Repo([Media(1, "https://x.test/a.png", "image", "png")])
    monkeypatch.setattr(remote_asset.http, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("x")))
    with pytest.raises(RuntimeError, match="todas as mídias falharam"):
        remote_asset.fetch("s", repo, real, "contents/u/r")
    assert repo.invalid == [1]


def _ok_get(monkeypatch, fail=lambda u: False):
    def fake_get(url, **kw):
        if fail(url):
            raise httpx.ConnectError("x")
        return _resp(200, content=PNG, headers={"content-type": "image/png"})

    monkeypatch.setattr(remote_asset.http, "get", fake_get)
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(10, 20))


def _three(): return [Media(i, f"https://x.test/{i}.png", "image", "png") for i in (1, 2, 3)]


def test_remote_asset_usos_na_mesma_escopo_escolhem_midias_distintas(real, monkeypatch):
    _ok_get(monkeypatch)
    repo = Repo(_three())
    have: dict[int, dict] = {}
    ids = []
    for slot in ("bg", "el_00", "el_01"):
        meta = remote_asset.fetch("s", repo, real, f"contents/u/{slot}", have=have)
        ids.append(meta["media_id"])
        have[meta.pop("media_id")] = meta
    assert sorted(ids) == [1, 2, 3]
    assert len({have[i]["key"] for i in have}) == 3


def test_remote_asset_uma_valida_repete_mesma_key(real, monkeypatch):
    _ok_get(monkeypatch)
    repo = Repo([Media(1, "https://x.test/1.png", "image", "png")])
    have: dict[int, dict] = {}
    first = remote_asset.fetch("s", repo, real, "contents/u/bg", have=have)
    have[first.pop("media_id")] = first
    second = remote_asset.fetch("s", repo, real, "contents/u/el", have=have)
    assert second["media_id"] == 1 and second["key"] == first["key"]


def test_remote_asset_duas_validas_tres_usos_repete_so_uma(real, monkeypatch):
    _ok_get(monkeypatch)
    repo = Repo(_three()[:2])
    have: dict[int, dict] = {}
    ids = []
    for slot in ("a", "b", "c"):
        meta = remote_asset.fetch("s", repo, real, f"contents/u/{slot}", have=have)
        ids.append(meta["media_id"])
        have[meta.pop("media_id")] = meta
    assert sorted(ids[:2]) == [1, 2] and ids[2] in (1, 2)


def test_remote_asset_falha_na_escolhida_vai_para_proxima_distinta(real, monkeypatch):
    _ok_get(monkeypatch, fail=lambda u: "/2.png" in u)
    repo = Repo(_three()[:2])
    have = {1: {"key": "contents/u/a.png", "type": "image", "width": 10, "height": 20, "duration_ms": None}}
    meta = remote_asset.fetch("s", repo, real, "contents/u/b", have=have)
    assert repo.invalid == [2] and meta["media_id"] == 1 and meta["key"] == "contents/u/a.png"
    repo2 = Repo(_three())
    meta2 = remote_asset.fetch("s", repo2, real, "contents/u/c", have=have)
    assert meta2["media_id"] == 3 and repo2.invalid == [2]


def test_remote_asset_sem_midia(real):
    with pytest.raises(LookupError):
        remote_asset.fetch("s", Repo([]), real, "contents/u/r")


def test_remote_asset_menos_usada_vem_primeiro(client, session):
    from datetime import datetime

    from app.remote_assets.models import RemoteAsset, RemoteAssetMedia
    from app.remote_assets.service import SqlRemoteAssets

    a = RemoteAsset(name="s", slug="slug-ord")
    session.add(a)
    session.flush()
    new = RemoteAssetMedia(id_asset=a.id, url="u1", type="image", is_invalid=False, last_used=datetime(2026, 1, 2))
    old = RemoteAssetMedia(id_asset=a.id, url="u2", type="image", is_invalid=False, last_used=datetime(2026, 1, 1))
    bad = RemoteAssetMedia(id_asset=a.id, url="u3", type="image", is_invalid=True)
    session.add_all([new, old, bad])
    session.flush()
    repo = SqlRemoteAssets(session)
    assert [m.url for m in repo.candidates("slug-ord")] == ["u2", "u1"]
    repo.mark_invalid(old.id)
    assert [m.url for m in repo.candidates("slug-ord")] == ["u1"]


# ---------- pick / dedupe ----------


def test_pick_deterministico(cstorage):
    a = pick.pick_file("assets/music/inspiration", seed="u|1|x", exts=pick.AUDIO_EXT)
    assert a == pick.pick_file("assets/music/inspiration", seed="u|1|x", exts=pick.AUDIO_EXT)
    seeds = {pick.pick_file("assets/music/classico", seed=f"u|{i}|x", exts=pick.AUDIO_EXT) for i in range(30)}
    assert len(seeds) > 1


def test_pick_pasta_inexistente_ou_fora(cstorage):
    with pytest.raises(FileNotFoundError):
        pick.pick_file("assets/nao-existe", seed="x")
    with pytest.raises(FileNotFoundError):
        pick.pick_file("assets/../contents", seed="x")


def test_dedupe_hash_estavel_e_shared():
    assert dedupe.spec_hash({"a": 1, "b": 2}) == dedupe.spec_hash({"b": 2, "a": 1})
    assert dedupe.shared_hashes([["h1", "h2", "h1"], ["h1"], ["h3"]]) == {"h1"}  # h1: 2 cenas; repetição na mesma cena não conta
    assert len(dedupe.lock_name("0" * 26, "f" * 64)) <= 64


def test_dedupe_materialize_gera_uma_vez_com_lock(session, real):
    calls = []

    def gen(stem):
        calls.append(stem)
        return {"key": real.put(f"{stem}.png", PNG)}

    kw = dict(uid="U" * 26, h="ab" * 32, shared=True, scene_dir="contents/U/scenes/01", slot="el_00", generate=gen)
    m1 = dedupe.materialize(session, real, **kw)
    m2 = dedupe.materialize(session, real, **kw)
    assert m1 == m2 and len(calls) == 1 and m1["key"] == f"contents/{'U' * 26}/assets/{'ab' * 32}.png"


def test_named_lock_exclusivo_entre_conexoes(session):
    from app.core.db import engine

    with dedupe.named_lock(session, "dedupe:teste-lock", timeout=1):
        with engine.connect() as other:
            from sqlalchemy import text

            assert other.execute(text("SELECT GET_LOCK('dedupe:teste-lock', 0)")).scalar() == 0
    with engine.connect() as other:
        from sqlalchemy import text

        assert other.execute(text("SELECT GET_LOCK('dedupe:teste-lock', 0)")).scalar() == 1
        other.execute(text("SELECT RELEASE_LOCK('dedupe:teste-lock')"))


# ---------- gráficos ----------


def test_graphics_html_document(real):
    pytest.importorskip("jinja2")
    from app.generators import graphics

    doc = graphics.html_document({"type": "html", "html": "<b>{{ t }}</b>", "data": {"t": "oi"}}, real)
    assert "<b>oi</b>" in doc and 'id="__root"' in doc


def test_graphics_template_do_storage(real):
    pytest.importorskip("jinja2")
    from app.generators import graphics

    real.put("assets/templates/html/card.html", b"<html><body><i>{{ x }}</i></body></html>")
    doc = graphics.html_document({"type": "html", "template": "card", "data": {"x": 1}}, real)
    assert "<i>1</i>" in doc and 'id="__root"' in doc
    with pytest.raises(FileNotFoundError):
        graphics.html_document({"type": "html", "template": "nao"}, real)


def test_graphics_icon_invalido(monkeypatch):
    from app.generators import graphics

    with pytest.raises(ValueError):
        graphics.fetch_icon_svg("semprefixo", None)
    monkeypatch.setattr(graphics.http, "get", lambda *a, **k: _resp(200, text="<svg/>"))
    assert graphics.fetch_icon_svg("noto:x", "#fff") == "<svg/>"


def test_graphics_render_usa_screenshot(real, monkeypatch):
    pytest.importorskip("jinja2")
    from app.generators import graphics

    monkeypatch.setattr(graphics, "screenshot", lambda doc, w, h=400: PNG)
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(100, 50))
    out = graphics.render({"type": "html", "html": "<b>x</b>"}, real, "contents/u/g")
    assert out == {"key": "contents/u/g.png", "width": 100, "height": 50}


# ---------- animated ----------


def test_animated_resolve_sync():
    from app.generators import animated

    words = [{"word": "Oi,", "start_ms": 500, "end_ms": 800}, {"word": "oitenta", "start_ms": 1200, "end_ms": 1700}]
    out = animated.resolve_sync(
        {"a": "end", "b": "50%", "c": 1.5, "d": {"word": "Oitenta"}, "e": {"word": "nada"}, "f": "start"}, words, 4.0)
    assert out == {"a": 4.0, "b": 2.0, "c": 1.5, "d": 1.2, "e": 0.0, "f": 0.0}


def test_animated_inject():
    from app.generators import animated

    doc = animated.inject("<html><head></head></html>", {"x": 1.0}, 2.0, [{"word": "a", "start_ms": 0, "end_ms": 100}])
    assert "--x:1.0s" in doc and "window.DURATION=2.0" in doc and '"w": "a"' in doc


def test_animated_fake_duracao_igual_a_da_narracao(cstorage):
    from app.generators import animated

    out = animated.render({"html": "<b>x</b>", "transparent": False}, [], 4321, LocalStorage(), "contents/u/a")
    assert out["duration_ms"] == 4321 and out["key"].endswith(".mp4")
