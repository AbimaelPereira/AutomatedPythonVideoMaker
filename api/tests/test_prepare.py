"""`prepare` real com FAKE_GENERATORS=1 (conftest): resolved válido, chaves no storage, dedupe, falha."""

import copy
import json

import pytest
from sqlalchemy import select

from app.brands.models import Brand
from app.contents.models import Content, Scene
from app.contents.resolved import ResolvedImageScene, ResolvedVideoScene, resolved_keys
from app.jobs.models import Job
from app.remote_assets.models import RemoteAsset, RemoteAssetMedia
from tests.helpers import auth, default_brand, fixture
from worker.loop import drain


def _run(client, session, token, body, only_prepare=True):
    r = client.post("/contents", json=body, headers=auth(token))
    assert r.status_code == 201, r.text
    uid = r.json()["uid"]
    c = session.scalar(select(Content).where(Content.uid == uid))
    if only_prepare:
        # esvazia só os prepare (os demais executores seguem falsos)
        from worker.loop import run_one

        while session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare", Job.status == "pending")):
            run_one(session, content_id=c.id)
    else:
        drain(session, content_id=c.id)
    scenes = list(session.scalars(select(Scene).where(Scene.content_id == c.id).order_by(Scene.position)))
    return c, scenes


def test_video_resolved_valido(client, session, token, cstorage):
    c, scenes = _run(client, session, token, fixture("short_scenes"))
    for s in scenes:
        r = ResolvedVideoScene.model_validate(s.resolved)
        assert r.scene.duration_ms > 0 and r.scene.narration is not None
        for k in resolved_keys(s.resolved):
            assert (cstorage / k).exists(), k
        n = s.resolved["scene"]["narration"]
        assert "timestamps_key" not in n and n["words"]
        assert n["timestamps_source"] == "native"  # edge
        assert n["audio_key"] == f"contents/{c.uid}/scenes/{s.position:02d}/narration.mp3"
        assert not [p for p in (cstorage / f"contents/{c.uid}").rglob("*.json") if "_cache" not in p.parts]
    s1 = scenes[0].resolved
    assert s1["output"] == {"ratio": "9:16", "quality": "medium", "width": 720, "height": 1280}
    assert s1["settings"]["subtitle"]["font_size"] == 70
    assert s1["settings"]["subtitle"]["font"] == {"key": "assets/fonts/Inter/Inter-700.ttf"}
    assert s1["settings"]["background"]["audio"]["key"].startswith("assets/music/inspiration/")
    assert s1["settings"]["background"]["visual"] == {"type": "color", "color": "#F5F4ED", "key": None,
                                                     "width": None, "height": None, "duration_ms": None,
                                                     "source": None, "segments": None}
    bg3 = scenes[2].resolved["settings"]["background"]["visual"]
    assert bg3["type"] == "image" and bg3["key"] == "assets/images/1.png" and bg3["width"] > 0


def test_duracao_vem_do_tts(client, session, token, cstorage):
    _, scenes = _run(client, session, token, fixture("short_scenes"))
    # stub: 350 ms por palavra, mínimo 1000
    assert scenes[0].resolved["scene"]["duration_ms"] == 1000
    words = scenes[0].resolved["scene"]["narration"]["words"]
    assert [w["word"] for w in words] == ["Primeira", "cena."]


def test_timestamps_whisper_para_provedores_sem_nativo(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = b["scenes"][:1]
    b["scenes"][0]["tts"] = {"provider": "kokoro", "voice": "pf_dora"}
    _, scenes = _run(client, session, token, b)
    assert scenes[0].resolved["scene"]["narration"]["timestamps_source"] == "whisper"


def test_sem_narracao_com_duration(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [{"duration": 2.5, "visual_elements": b["scenes"][0]["visual_elements"]}]
    _, scenes = _run(client, session, token, b)
    sc = scenes[0].resolved["scene"]
    assert sc["narration"] is None and sc["duration_ms"] == 2500
    st = scenes[0].resolved["settings"]
    assert st["tts"] is None and st["subtitle"]["enabled"] is False


def test_narracao_com_duration_422(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [{"narration": "uma frase", "duration": 0.5}]
    r = client.post("/contents", json=b, headers=auth(token))
    assert r.status_code == 422 and "narration" in r.text


def test_imagem_sem_campos_de_audio_ou_tempo(client, session, token, cstorage):
    c, scenes = _run(client, session, token, fixture("image_carousel"))
    for s in scenes:
        ResolvedImageScene.model_validate(s.resolved)
        assert set(s.resolved["scene"]) == {"position", "chapter_position", "visual_elements"}
        assert set(s.resolved["settings"]) == {"placement", "background"}
        assert s.resolved["settings"]["background"]["audio"] is None
        for el in s.resolved["scene"]["visual_elements"]:
            assert not {"start", "end", "animation"} & set(el)
    assert scenes[0].resolved["output"]["height"] == 1350


def test_chapter_position(client, session, token, cstorage):
    _, scenes = _run(client, session, token, fixture("chapters"))
    assert {s.resolved["scene"]["chapter_position"] for s in scenes} <= {1, 2}


def _ai_scene(prompt, **kw):
    return {"narration": "oi", "visual_elements": [{"type": "ai", "prompt": prompt, **kw}]}


def test_dedupe_mesmo_prompt_um_arquivo_compartilhado(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("um gato"), _ai_scene("um gato"), _ai_scene("um cachorro")]
    c, scenes = _run(client, session, token, b)
    k1, k2, k3 = (s.resolved["scene"]["visual_elements"][0]["key"] for s in scenes)
    assert k1 == k2 and k1.startswith(f"contents/{c.uid}/assets/") and (cstorage / k1).is_file()
    assert k3 == f"contents/{c.uid}/scenes/03/assets/el_00.png"  # único: pasta da cena
    shared = [p for p in (cstorage / "contents" / c.uid / "assets").iterdir() if p.is_file()]
    assert len(shared) == 1


def test_sem_compartilhado_nao_cria_pasta_assets_do_conteudo(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("a"), _ai_scene("b")]
    c, _ = _run(client, session, token, b)
    assert not (cstorage / "contents" / c.uid / "assets").exists()


def test_ai_video_key_mp4_com_duracao(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("onda", content_type="video")]
    _, scenes = _run(client, session, token, b)
    el = scenes[0].resolved["scene"]["visual_elements"][0]
    assert el["type"] == "video" and el["key"].endswith(".mp4") and el["source_type"] == "ai"


def test_html_icon_e_animated(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = [{"narration": "uma frase de teste", "visual_elements": [
        {"type": "html", "html": "<b>{{ t }}</b>", "data": {"t": "x"}},
        {"type": "icon", "name": "noto:clown-face", "size": 200},
        {"type": "html", "html": "<b>a</b>", "animated": True, "sync": {"fim": "end"}, "transparent": False},
    ]}]
    _, scenes = _run(client, session, token, b)
    e = scenes[0].resolved["scene"]["visual_elements"]
    assert [(x["type"], x["source_type"]) for x in e] == [("image", "html"), ("image", "icon"), ("video", "html")]
    assert e[2]["key"].endswith(".mp4")


def test_remote_asset_background_e_elemento(client, session, token, cstorage):
    a = RemoteAsset(name="s", slug="slug-prep")
    session.add(a)
    session.flush()
    m = RemoteAssetMedia(id_asset=a.id, url="https://x.test/a.png", type="image", extension="png", is_invalid=False)
    session.add(m)
    session.flush()
    b = fixture("short_scenes")
    b["scenes"] = [{"narration": "oi", "background": {"visual": {"type": "remote_asset", "slug": "slug-prep"}},
                    "visual_elements": [{"type": "remote_asset", "slug": "slug-prep"}]}]
    c, scenes = _run(client, session, token, b)
    bg = scenes[0].resolved["settings"]["background"]["visual"]
    el = scenes[0].resolved["scene"]["visual_elements"][0]
    assert bg["type"] == "remote_asset" and (cstorage / bg["key"]).is_file()
    assert bg["key"] == el["key"]  # mesmo spec na mesma cena: gerado uma vez
    assert el["key"].startswith(f"contents/{c.uid}/scenes/01/assets/")  # 1 cena só: pasta da cena
    session.refresh(m)
    assert m.last_used is not None


def _add_media(session, slug, urls):
    a = RemoteAsset(name=slug, slug=slug)
    session.add(a)
    session.flush()
    ms = [RemoteAssetMedia(id_asset=a.id, url=u, type="video", extension="mp4", is_invalid=False) for u in urls]
    session.add_all(ms)
    session.flush()
    return ms


def _media_urls(cstorage, scenes_keys):
    """Fake de vídeo grava `FAKE-REMOTE <url>`: identifica qual mídia foi usada em cada key."""
    return [(cstorage / k).read_bytes().decode().split(" ", 1)[1] for k in scenes_keys]


def test_remote_asset_mesma_cena_tres_usos_tres_midias(client, session, token, cstorage):
    urls = ["https://x.test/m1.mp4", "https://x.test/m2.mp4", "https://x.test/m3.mp4"]
    ms = _add_media(session, "var-cena", urls)
    b = fixture("short_scenes")
    ra = {"type": "remote_asset", "slug": "var-cena"}
    b["scenes"] = [{"narration": "oi", "background": {"visual": ra},
                    "visual_elements": [ra, ra]}]
    _, scenes = _run(client, session, token, b)
    bg = scenes[0].resolved["settings"]["background"]["visual"]
    els = scenes[0].resolved["scene"]["visual_elements"]
    keys = [bg["key"], els[0]["key"], els[1]["key"]]
    assert sorted(_media_urls(cstorage, keys)) == sorted(urls)
    for m in ms:
        session.refresh(m)
        assert m.last_used is not None


def test_remote_asset_cenas_distintas_rodizio(client, session, token, cstorage):
    urls = ["https://x.test/r1.mp4", "https://x.test/r2.mp4", "https://x.test/r3.mp4"]
    ms = _add_media(session, "var-rod", urls)
    b = fixture("short_scenes")
    ra = {"type": "remote_asset", "slug": "var-rod"}
    b["scenes"] = [{"narration": "a", "visual_elements": [ra]},
                   {"narration": "b", "visual_elements": [ra]},
                   {"narration": "c", "visual_elements": [ra]}]
    _, scenes = _run(client, session, token, b)
    keys = [s.resolved["scene"]["visual_elements"][0]["key"] for s in scenes]
    assert sorted(_media_urls(cstorage, keys)) == sorted(urls)
    for m in ms:
        session.refresh(m)
        assert m.last_used is not None


def test_remote_asset_uma_valida_mesma_midia_na_cena(client, session, token, cstorage):
    (m,) = _add_media(session, "var-uma", ["https://x.test/u1.mp4"])
    b = fixture("short_scenes")
    ra = {"type": "remote_asset", "slug": "var-uma"}
    b["scenes"] = [{"narration": "oi", "background": {"visual": ra}, "visual_elements": [ra, ra]}]
    _, scenes = _run(client, session, token, b)
    bg = scenes[0].resolved["settings"]["background"]["visual"]
    els = scenes[0].resolved["scene"]["visual_elements"]
    assert _media_urls(cstorage, [bg["key"], els[0]["key"], els[1]["key"]]) == ["https://x.test/u1.mp4"] * 3
    assert bg["key"] == els[0]["key"] == els[1]["key"]


def test_falha_do_gerador_falha_o_job_sem_resolved_parcial(client, session, token, cstorage, monkeypatch):
    from app.generators import ai_image

    def boom(spec, storage, stem):
        raise RuntimeError("provedor fora do ar")

    monkeypatch.setattr(ai_image, "generate", boom)
    b = fixture("short_scenes")
    b["scenes"] = [_ai_scene("x")]
    c, scenes = _run(client, session, token, b)
    assert scenes[0].resolved is None
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    assert job.status == "failed" and "provedor fora do ar" in job.error
    assert not (cstorage / f"contents/{c.uid}/scenes/01/resolved.json").exists()


def test_redo_regrava_e_brand_defaults_nao_altera_resolved(client, session, token, cstorage):
    b = fixture("short_scenes")
    b["scenes"] = b["scenes"][:1]
    c, (s,) = _run(client, session, token, b)
    before = copy.deepcopy(s.resolved)

    brand: Brand = default_brand(session)
    d = copy.deepcopy(brand.defaults)
    d["subtitle"]["font_size"] = 99
    brand.defaults = d
    session.flush()
    session.refresh(s)
    assert s.resolved == before  # congelado

    r = client.put(f"/contents/{c.uid}/scenes/1", json={"request": None, "force": True}, headers=auth(token))
    assert r.status_code == 200
    drain(session, content_id=c.id)
    session.refresh(s)
    assert s.resolved["settings"]["subtitle"]["font_size"] == 70  # content.settings é da criação, também congelado
    assert s.resolved == before


def test_chave_inexistente_no_resolved_falha(client, session, token, cstorage, monkeypatch):
    from app.contents import prepare

    monkeypatch.setattr(prepare, "resolved_keys", lambda d: ["contents/x/nao-existe.png"])
    b = fixture("short_scenes")
    b["scenes"] = b["scenes"][:1]
    c, (s,) = _run(client, session, token, b)
    assert s.resolved is None
    assert "inexistentes" in session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare")).error


@pytest.mark.parametrize("slug", ["inspiration"])
def test_background_directory_deterministico(client, session, token, cstorage, slug):
    b = fixture("short_scenes")
    b["scenes"] = b["scenes"][:1]
    _, (s1,) = _run(client, session, token, b)
    k = s1.resolved["settings"]["background"]["audio"]["key"]
    assert k.startswith(f"assets/music/{slug}/") and (cstorage / k).is_file()


@pytest.fixture
def independent_remote(monkeypatch):
    """Dados do remote_asset commitados numa conexão própria (como em produção, onde o commit do
    `mark_invalid`/`touch` é independente da transação do job). Limpa no fim."""
    from sqlalchemy import delete
    from sqlalchemy.orm import Session

    from app.contents import prepare, service
    from app.core.db import engine
    from app.remote_assets.service import SqlRemoteAssets

    ids: list[int] = []
    own = Session(bind=engine)

    def make(slug, urls):
        a = RemoteAsset(name=slug, slug=slug)
        own.add(a)
        own.flush()
        ms = [RemoteAssetMedia(id_asset=a.id, url=u, type="image", extension="png", is_invalid=False) for u in urls]
        own.add_all(ms)
        own.commit()
        ids.append(a.id)
        return ms

    monkeypatch.setattr(service, "find_missing_slugs", lambda *a, **k: [])
    monkeypatch.setattr(prepare, "remote_repo", lambda session: SqlRemoteAssets(own))
    yield make, own
    own.rollback()
    for i in ids:
        own.execute(delete(RemoteAssetMedia).where(RemoteAssetMedia.id_asset == i))
        own.execute(delete(RemoteAsset).where(RemoteAsset.id == i))
    own.commit()
    own.close()


def _real_http(monkeypatch, fail):
    from app.core.config import settings
    from app.generators import media_probe, remote_asset

    monkeypatch.setattr(settings, "FAKE_GENERATORS", False)
    monkeypatch.setattr(media_probe, "probe", lambda p: media_probe.Probe(10, 20))

    def fake_get(url, **kw):
        import httpx

        if fail(url):
            raise httpx.ConnectError("quebrada")
        return httpx.Response(200, content=b"\x89PNG\r\n\x1a\n", request=httpx.Request("GET", url))

    monkeypatch.setattr(remote_asset.http, "get", fake_get)


def test_is_invalid_persiste_quando_o_prepare_falha(client, session, token, cstorage, monkeypatch, independent_remote):
    make, own = independent_remote
    (m,) = make("so-quebrada", ["https://x.test/bad.png"])
    _real_http(monkeypatch, lambda u: True)
    b = fixture("short_scenes")
    b["scenes"] = [{"duration": 2, "visual_elements": [{"type": "remote_asset", "slug": "so-quebrada"}]}]
    c, (s,) = _run(client, session, token, b)
    job = session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare"))
    assert job.status == "failed" and s.resolved is None
    own.rollback()  # novo snapshot
    assert own.get(RemoteAssetMedia, m.id).is_invalid is True  # sobreviveu ao rollback do worker


def test_touch_persiste_mesmo_com_falha_posterior(client, session, token, cstorage, monkeypatch, independent_remote):
    make, own = independent_remote
    (m,) = make("boa", ["https://x.test/ok.png"])
    _real_http(monkeypatch, lambda u: False)
    from app.generators import ai_image

    monkeypatch.setattr(ai_image, "generate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ia fora")))
    b = fixture("short_scenes")
    b["scenes"] = [{"duration": 2, "visual_elements": [{"type": "remote_asset", "slug": "boa"},
                                                      {"type": "ai", "prompt": "x"}]}]
    c, _ = _run(client, session, token, b)
    assert session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare")).status == "failed"
    own.rollback()  # novo snapshot
    assert own.get(RemoteAssetMedia, m.id).last_used is not None


@pytest.mark.parametrize("animated,kind,ext", [(False, "image", ".png"), (True, "video", ".mp4")])
def test_background_html(client, session, token, cstorage, animated, kind, ext):
    b = fixture("short_scenes")
    visual = {"type": "html", "html": "<b>{{ t }}</b>", "data": {"t": "x"}, "animated": animated}
    b["scenes"] = [{"narration": "uma frase de teste", "background": {"visual": visual}}]
    _, scenes = _run(client, session, token, b)
    bg = scenes[0].resolved["settings"]["background"]["visual"]
    assert bg["type"] == kind and bg["key"].endswith(ext)


@pytest.mark.parametrize("visual", [{"type": "html"}, {"type": "color", "color": "red", "html": "<b/>"}])
def test_background_html_invalido_422(client, token, visual):
    b = fixture("short_scenes")
    b["scenes"] = [{"narration": "frase", "background": {"visual": visual}}]
    assert client.post("/contents", json=b, headers=auth(token)).status_code == 422


def _face_body(b, focus="face"):
    b = copy.deepcopy(b)
    b["scenes"] = b["scenes"][2:3]  # cena com background image (assets/images/1.png)
    b["scenes"][0]["background"] = {"visual": {"type": "image", "source": "assets/images/1.png", "focus": focus}}
    return b


def test_focus_face_com_rosto_grava_no_resolved(client, session, token, cstorage, monkeypatch):
    from app.generators import face_focus

    calls = []

    def fake(path):
        calls.append(path)
        return {"x": 0.48, "y": 0.22}

    monkeypatch.setattr(face_focus, "detect", fake)
    _, scenes = _run(client, session, token, _face_body(fixture("short_scenes")))
    vis = scenes[0].resolved["settings"]["background"]["visual"]
    assert vis["focus"] == {"x": 0.48, "y": 0.22}
    assert calls and calls[0].name == "1.png"


def test_focus_face_sem_rosto_nao_grava_focus(client, session, token, cstorage, monkeypatch):
    from app.generators import face_focus

    monkeypatch.setattr(face_focus, "detect", lambda path: None)
    _, scenes = _run(client, session, token, _face_body(fixture("short_scenes")))
    vis = scenes[0].resolved["settings"]["background"]["visual"]
    assert "focus" not in vis


def test_sem_focus_nao_detecta(client, session, token, cstorage, monkeypatch):
    from app.generators import face_focus

    def boom(path):
        raise AssertionError("não deve detectar sem focus=face")

    monkeypatch.setattr(face_focus, "detect", boom)
    _, scenes = _run(client, session, token, _face_body(fixture("short_scenes"), focus="center"))
    assert "focus" not in scenes[0].resolved["settings"]["background"]["visual"]
