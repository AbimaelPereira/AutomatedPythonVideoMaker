"""CRUD de `/remote-assets` (sem auth, sem marca). Tudo roda na transação desfeita do conftest."""

import uuid

from sqlalchemy import func, select, text

from app.remote_assets.models import RemoteAssetMedia


def _slug() -> str:
    return f"t_{uuid.uuid4().hex[:10]}"


def _asset(client, slug=None, name="Teste", description=None):
    r = client.post("/remote-assets", json={"slug": slug or _slug(), "name": name, "description": description})
    assert r.status_code == 201, r.text
    return r.json()


def _media(client, slug, url="https://exemplo.test/a.jpg", **extra):
    r = client.post(f"/remote-assets/{slug}/media", json={"url": url, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_get_asset(client):
    slug = _slug()
    r = client.post("/remote-assets", json={"slug": slug, "name": "Lula", "description": None})
    assert r.status_code == 201
    body = r.json()
    assert body["slug"] == slug and body["name"] == "Lula" and body["description"] is None
    assert body["media_count"] == 0 and body["media_valid"] == 0 and body["media"] == []
    assert body["created_at"] and body["updated_at"]

    r = client.get(f"/remote-assets/{slug}")
    assert r.status_code == 200 and r.json()["id"] == body["id"]


def test_get_asset_404(client):
    assert client.get("/remote-assets/nao_existe_xyz").status_code == 404


def test_list_and_search(client):
    a = _asset(client, name="Alfa Teste")
    b = _asset(client, name="Beta Outro")
    r = client.get("/remote-assets")
    assert r.status_code == 200
    slugs = {x["slug"] for x in r.json()}
    assert {a["slug"], b["slug"]} <= slugs
    assert all({"media_count", "media_valid"} <= set(x) for x in r.json())
    assert "media" not in r.json()[0]

    found = client.get("/remote-assets", params={"q": "Alfa Teste"}).json()
    assert [x["slug"] for x in found] == [a["slug"]]
    found = client.get("/remote-assets", params={"q": a["slug"]}).json()
    assert [x["slug"] for x in found] == [a["slug"]]


def test_slug_duplicado_409(client):
    slug = _slug()
    _asset(client, slug=slug)
    assert client.post("/remote-assets", json={"slug": slug, "name": "X"}).status_code == 409


def test_slug_invalido_422(client):
    for bad in ["Lula", "com espaco", "a-b", "_x", "x__y", "", "a" * 256]:
        assert client.post("/remote-assets", json={"slug": bad, "name": "X"}).status_code == 422, bad


def test_name_obrigatorio_422(client):
    assert client.post("/remote-assets", json={"slug": _slug()}).status_code == 422
    assert client.post("/remote-assets", json={"slug": _slug(), "name": ""}).status_code == 422


def test_patch_asset(client):
    a = _asset(client, description="antiga")
    r = client.patch(f"/remote-assets/{a['slug']}", json={"name": "Nova", "description": None})
    assert r.status_code == 200
    assert r.json()["name"] == "Nova" and r.json()["description"] is None
    assert client.patch(f"/remote-assets/{a['slug']}", json={"name": None}).status_code == 422
    assert client.patch(f"/remote-assets/{a['slug']}", json={"name": ""}).status_code == 422


def test_patch_asset_slug_422(client):
    a = _asset(client)
    r = client.patch(f"/remote-assets/{a['slug']}", json={"slug": "outro"})
    assert r.status_code == 422
    assert client.get(f"/remote-assets/{a['slug']}").status_code == 200


def test_patch_asset_404(client):
    assert client.patch("/remote-assets/nao_existe_xyz", json={"name": "X"}).status_code == 404


def test_delete_asset_removes_media(client, session):
    a = _asset(client)
    m1 = _media(client, a["slug"])
    m2 = _media(client, a["slug"], url="https://exemplo.test/b.jpg")
    assert client.delete(f"/remote-assets/{a['slug']}").status_code == 204
    assert client.get(f"/remote-assets/{a['slug']}").status_code == 404
    left = session.scalar(
        select(func.count()).select_from(RemoteAssetMedia).where(RemoteAssetMedia.id.in_([m1["id"], m2["id"]]))
    )
    assert left == 0


def test_delete_asset_404(client):
    assert client.delete("/remote-assets/nao_existe_xyz").status_code == 404


def test_create_media_defaults(client):
    a = _asset(client)
    r = client.post(f"/remote-assets/{a['slug']}/media", json={"url": "https://exemplo.test/a.jpg"})
    assert r.status_code == 201
    m = r.json()
    assert m["asset_slug"] == a["slug"]
    assert m["type"] == "image" and m["extension"] is None
    assert m["is_invalid"] is False and m["last_used"] is None and m["created_at"]


def test_media_extension_lowercased(client):
    a = _asset(client)
    m = _media(client, a["slug"], extension="JPG")
    assert m["extension"] == "jpg"
    assert client.post(f"/remote-assets/{a['slug']}/media", json={"url": "https://x.test/a", "extension": "jpg?w=1"}).status_code == 422


def test_media_url_invalida_422(client):
    a = _asset(client)
    for bad in ["ftp://x.test/a.jpg", "exemplo.test/a.jpg", "", "https://" + "a" * 2000]:
        r = client.post(f"/remote-assets/{a['slug']}/media", json={"url": bad})
        assert r.status_code == 422, bad


def test_media_type_invalido_422(client):
    a = _asset(client)
    assert client.post(f"/remote-assets/{a['slug']}/media", json={"url": "https://x.test/a", "type": "audio"}).status_code == 422
    assert _media(client, a["slug"], type="video")["type"] == "video"


def test_list_get_media(client):
    a = _asset(client)
    m = _media(client, a["slug"])
    listed = client.get(f"/remote-assets/{a['slug']}/media").json()
    assert [x["id"] for x in listed] == [m["id"]]
    got = client.get(f"/remote-assets/{a['slug']}/media/{m['id']}")
    assert got.status_code == 200 and got.json()["url"] == m["url"]
    assert client.get(f"/remote-assets/{a['slug']}/media/999999999").status_code == 404
    assert client.get("/remote-assets/nao_existe_xyz/media").status_code == 404


def test_media_de_outro_asset_404(client):
    a = _asset(client)
    b = _asset(client)
    m = _media(client, a["slug"])
    assert client.get(f"/remote-assets/{b['slug']}/media/{m['id']}").status_code == 404
    assert client.patch(f"/remote-assets/{b['slug']}/media/{m['id']}", json={"is_invalid": True}).status_code == 404
    assert client.delete(f"/remote-assets/{b['slug']}/media/{m['id']}").status_code == 404
    assert client.get(f"/remote-assets/{a['slug']}/media/{m['id']}").status_code == 200


def test_patch_media_and_is_invalid_reset(client):
    a = _asset(client)
    m = _media(client, a["slug"])
    base = f"/remote-assets/{a['slug']}/media/{m['id']}"
    r = client.patch(base, json={"is_invalid": True})
    assert r.status_code == 200 and r.json()["is_invalid"] is True
    detail = client.get(f"/remote-assets/{a['slug']}").json()
    assert detail["media_count"] == 1 and detail["media_valid"] == 0

    r = client.patch(base, json={"is_invalid": False, "extension": "PNG", "type": "video", "url": "https://x.test/v.mp4"})
    assert r.status_code == 200
    out = r.json()
    assert out["is_invalid"] is False and out["extension"] == "png" and out["type"] == "video"
    assert out["url"] == "https://x.test/v.mp4"
    assert client.patch(base, json={"url": "ftp://x"}).status_code == 422
    assert client.patch(base, json={"type": "audio"}).status_code == 422
    assert client.patch(base, json={"url": None}).status_code == 422
    assert client.patch(base, json={"is_invalid": None}).status_code == 422
    assert client.patch(base, json={"last_used": "2026-01-01T00:00:00"}).status_code == 422


def test_delete_media(client):
    a = _asset(client)
    m = _media(client, a["slug"])
    assert client.delete(f"/remote-assets/{a['slug']}/media/{m['id']}").status_code == 204
    assert client.get(f"/remote-assets/{a['slug']}/media/{m['id']}").status_code == 404
    assert client.delete(f"/remote-assets/{a['slug']}/media/{m['id']}").status_code == 404


def test_asset_updated_at_muda_com_midia(client, session):
    a = _asset(client)
    session.execute(text("UPDATE app_remote_assets SET updated_at = '2000-01-01 00:00:00' WHERE slug = :s"), {"s": a["slug"]})
    before = client.get(f"/remote-assets/{a['slug']}").json()["updated_at"]
    assert before.startswith("2000-01-01")

    m = _media(client, a["slug"])
    after_create = client.get(f"/remote-assets/{a['slug']}").json()["updated_at"]
    assert after_create > before

    session.execute(text("UPDATE app_remote_assets SET updated_at = '2000-01-01 00:00:00' WHERE slug = :s"), {"s": a["slug"]})
    client.patch(f"/remote-assets/{a['slug']}/media/{m['id']}", json={"is_invalid": True})
    after_patch = client.get(f"/remote-assets/{a['slug']}").json()["updated_at"]
    assert after_patch > before

    session.execute(text("UPDATE app_remote_assets SET updated_at = '2000-01-01 00:00:00' WHERE slug = :s"), {"s": a["slug"]})
    client.delete(f"/remote-assets/{a['slug']}/media/{m['id']}")
    assert client.get(f"/remote-assets/{a['slug']}").json()["updated_at"] > before


def test_media_counts_in_detail(client):
    a = _asset(client)
    m1 = _media(client, a["slug"])
    _media(client, a["slug"], url="https://x.test/b.jpg")
    client.patch(f"/remote-assets/{a['slug']}/media/{m1['id']}", json={"is_invalid": True})
    detail = client.get(f"/remote-assets/{a['slug']}").json()
    assert detail["media_count"] == 2 and detail["media_valid"] == 1
    assert [x["is_invalid"] for x in detail["media"]] == [True, False]
    assert all(x["asset_slug"] == a["slug"] for x in detail["media"])
