"""Regra de voz/duration, slug de remote_asset e content_type de ai no POST."""

import copy

import pytest

from app.brands.models import Brand
from app.remote_assets.models import RemoteAsset, RemoteAssetMedia
from tests.helpers import auth, default_brand, fixture


def _post(client, token, body):
    return client.post("/contents", json=body, headers=auth(token))


def _no_voice(session):
    """Marca `default` sem voz (rollback no fim do teste)."""
    brand: Brand = default_brand(session)
    d = copy.deepcopy(brand.defaults)
    d.pop("tts")
    brand.defaults = d
    session.flush()


def _body():
    b = fixture("short_scenes")
    b["scenes"] = b["scenes"][:2]
    return b


def test_sem_voz_e_sem_duration_422(client, session, token, cstorage):
    _no_voice(session)
    r = _post(client, token, _body())
    assert r.status_code == 422
    assert r.json()["detail"] == "scene 1: cena de vídeo precisa de tts.voice ou duration"


def test_sem_voz_com_duration_201(client, session, token, cstorage):
    _no_voice(session)
    b = _body()
    for s in b["scenes"]:
        s.pop("narration", None)
        s["duration"] = 3
    assert _post(client, token, b).status_code == 201


def test_voz_na_cena_basta(client, session, token, cstorage):
    _no_voice(session)
    b = _body()
    b["scenes"][0].pop("narration", None)
    b["scenes"][0]["duration"] = 2
    b["scenes"][1]["tts"] = {"provider": "edge", "voice": "pt-BR-AntonioNeural"}
    assert _post(client, token, b).status_code == 201


def test_422_cita_a_cena_do_capitulo(client, session, token, cstorage):
    _no_voice(session)
    b = fixture("chapters")
    r = _post(client, token, b)
    assert r.status_code == 422 and r.json()["detail"].startswith("scene 1:")


def test_image_nao_exige_voz(client, session, token, cstorage):
    _no_voice(session)
    assert _post(client, token, fixture("image_carousel")).status_code == 201


def _remote(session, slug="slug-teste", invalid=False):
    a = RemoteAsset(name=slug, slug=slug)
    session.add(a)
    session.flush()
    session.add(RemoteAssetMedia(id_asset=a.id, url="https://x.test/a.png", type="image", extension="png",
                                 is_invalid=invalid))
    session.flush()


def _with_remote(slug):
    b = _body()
    b["scenes"][0]["visual_elements"] = [{"type": "remote_asset", "slug": slug}]
    return b


def test_remote_asset_slug_valido(client, session, token, cstorage):
    _remote(session)
    assert _post(client, token, _with_remote("slug-teste")).status_code == 201


def test_remote_asset_slug_inexistente_422(client, token, cstorage):
    r = _post(client, token, _with_remote("nao-existe"))
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "slug"


def test_remote_asset_slug_sem_midia_valida_422(client, session, token, cstorage):
    _remote(session, "so-invalida", invalid=True)
    assert _post(client, token, _with_remote("so-invalida")).status_code == 422


def test_remote_asset_query_removido_422(client, token, cstorage):
    b = _body()
    b["scenes"][0]["visual_elements"] = [{"type": "remote_asset", "query": "gato"}]
    assert _post(client, token, b).status_code == 422
    b = _body()
    b["scenes"][0]["background"] = {"visual": {"type": "remote_asset", "query": "gato"}}
    assert _post(client, token, b).status_code == 422


@pytest.mark.parametrize("ct,ok", [("image", True), ("video", True), ("audio", False)])
def test_ai_content_type(client, token, cstorage, ct, ok):
    b = _body()
    b["scenes"][0]["visual_elements"] = [{"type": "ai", "prompt": "um gato", "content_type": ct}]
    assert (_post(client, token, b).status_code == 201) is ok


def test_ai_provider_invalido_para_o_tipo(client, token, cstorage):
    b = _body()
    b["scenes"][0]["visual_elements"] = [{"type": "ai", "prompt": "x", "content_type": "video",
                                          "provider": "modelscope"}]
    assert _post(client, token, b).status_code == 422


def test_ai_video_proibido_em_type_image(client, token, cstorage):
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [{"type": "ai", "prompt": "x", "content_type": "video"}]
    assert _post(client, token, b).status_code == 422
    b = fixture("image_carousel")
    b["settings"]["background"]["visual"] = {"type": "ai", "prompt": "x", "content_type": "video"}
    assert _post(client, token, b).status_code == 422


def test_html_animated_proibido_em_image(client, token, cstorage):
    b = fixture("image_carousel")
    b["scenes"][0]["visual_elements"] = [{"type": "html", "html": "<b>x</b>", "animated": True}]
    assert _post(client, token, b).status_code == 422
