"""Viewer web somente leitura (viewer/server.py, ver viewer/README.md).

Dados criados na transação de teste (rollback no fim). Marca `default` (seed)."""

import importlib.util
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.brands.models import Brand
from app.contents.models import Content, Scene
from app.jobs.models import Job
from app.publications.models import YoutubeAccount, YoutubePublication

_SPEC = importlib.util.spec_from_file_location(
    "viewer_server", Path(__file__).resolve().parents[2] / "viewer" / "server.py"
)
viewer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(viewer)

UID = "TESTVIEWER00000000000001"
SECRET_KEYS = [
    "access_token", "refresh_token", "token_expires_at", "token_refreshed_at", "upload_session_url",
    "remote_id", "media_urls", "external_id", "ig_user_id", "channel_id", "password", "token_hash",
    "request_hash", "prefix",
]


@pytest.fixture
def vclient(session):
    viewer.app.dependency_overrides[viewer.get_session] = lambda: session
    yield TestClient(viewer.app)
    viewer.app.dependency_overrides.clear()


def _default_brand(session) -> Brand:
    return session.scalar(select(Brand).where(Brand.slug == "default"))


def _content(session, brand, *, uid=UID, status="rendering", title="Viewer teste"):
    c = Content(brand_id=brand.id, uid=uid, title=title, type="video", preview_mode="none", status=status,
                request={"narration": "oi"}, settings={})
    session.add(c)
    session.flush()
    return c


def _scene(session, content, *, position=1, output_key=None):
    s = Scene(content_id=content.id, position=position, request={}, status="rendering", output_key=output_key,
              resolved={
                  "version": 5,
                  "output": {"ratio": "9:16", "quality": "high", "width": 1080, "height": 1920},
                  "settings": {"subtitle": {"enabled": True, "style": "karaoke", "max_words": 3}},
                  "scene": {"duration_ms": 4000,
                            "narration": {"text": "oi", "audio_key": f"contents/{UID}/scenes/01/narration.wav",
                                          "timestamps_source": "native",
                                          "words": [{"word": "oi", "start_ms": 0, "end_ms": 400}]}},
              })
    session.add(s)
    session.flush()
    return s


def test_sanitize_oculta_segredos_e_corta():
    s = "Bearer abc.def access_token=xyz&x=1 ya29.ABC EAA123 " + "a" * 3000
    out = viewer.sanitize(s)
    assert "abc.def" not in out and "xyz" not in out and "ya29.ABC" not in out and "EAA123" not in out
    assert "[oculto]" in out
    assert len(out) <= 2000
    assert viewer.sanitize(None) is None


def test_fusos_utc_e_local():
    naive = datetime(2026, 12, 14, 16, 40, 0, 120000)
    assert viewer.iso_utc(naive) == "2026-12-14T16:40:00.120Z"
    local = viewer.iso_local(naive)
    assert local == naive.astimezone().isoformat(timespec="milliseconds")
    assert not local.endswith("Z")


def test_sessao_read_only(session):
    with viewer.SessionLocal() as s:
        assert s.execute(text("SELECT @@SESSION.transaction_read_only")).scalar() == 1


def test_marcas_default_por_ultimo_e_sem_segredos(vclient):
    r = vclient.get("/api/brands")
    assert r.status_code == 200
    body = r.json()
    assert body[-1]["slug"] == "default" and body[-1]["is_test"] is True
    assert all(b["is_test"] is False for b in body[:-1])
    for b in body:
        assert set(b) == {"slug", "name", "description", "is_test", "colors", "logo"}
        assert not set(SECRET_KEYS) & set(b)


def test_marca_inexistente_404(vclient):
    r = vclient.get("/api/brands/nao-existe/contents")
    assert r.status_code == 404 and "detail" in r.json()


def test_metodos_nao_get_405(vclient):
    for method in ("post", "put", "patch", "delete"):
        assert getattr(vclient, method)("/api/brands").status_code == 405
        assert getattr(vclient, method)("/storage/contents/x/video.mp4").status_code == 405


@pytest.mark.parametrize("path", [
    "/storage/../api/.env",
    "/storage/%2e%2e/api/.env",
    "/storage/contents/../../api/.env",
    "/storage/tmp/x",
    "/storage/contents/" + UID + "/assets/.meta/x.json",
    "/storage/contents/" + UID + "/.env",
    "/storage/contents/" + UID,
    "/storage/",
    "/api/nao-existe",
])
def test_storage_traversal_e_prefixos_404(vclient, cstorage, path):
    assert vclient.get(path).status_code == 404


def test_storage_arquivo_e_range(vclient, cstorage):
    (cstorage / "contents" / UID).mkdir(parents=True)
    (cstorage / "contents" / UID / "video.mp4").write_bytes(b"0123456789")
    r = vclient.get(f"/storage/contents/{UID}/video.mp4")
    assert r.status_code == 200 and r.content == b"0123456789"
    assert r.headers["cache-control"] == "no-cache"
    r = vclient.get(f"/storage/contents/{UID}/video.mp4", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.content == b"0123"
    assert r.headers["accept-ranges"] == "bytes"


def test_detalhe_lista_json_narracao_assets(vclient, session, cstorage):
    brand = _default_brand(session)
    (cstorage / "contents" / UID).mkdir(parents=True)
    (cstorage / "contents" / UID / "output.mp4").write_bytes(b"mp4")
    c = _content(session, brand)
    c.output_key = f"contents/{UID}/output.mp4"
    s = _scene(session, c, output_key=f"contents/{UID}/scenes/01/output.mp4")
    session.add(Job(content_id=c.id, scene_id=s.id, type="render_video", status="running", attempts=1,
                    error="Bearer segredo-123 token=abc", started_at=datetime(2026, 12, 14, 10, 52, 0)))
    session.flush()

    lst = vclient.get("/api/brands/default/contents", params={"q": UID}).json()
    assert lst["total"] == 1 and lst["any_in_progress"] is True
    item = lst["items"][0]
    assert item["in_progress"] is True and item["duration_ms"] == 4000 and item["scene_count"] == 1
    assert item["progress"] == {"done": 0, "total": 1}

    d = vclient.get(f"/api/brands/default/contents/{UID}").json()
    assert d["in_progress"] is True and d["video_url"] is None
    assert d["output_url"] == f"/storage/contents/{UID}/output.mp4"
    assert d["scenes"][0]["in_progress"] is True
    assert d["jobs"][0]["started_at"] == viewer.iso_local(datetime(2026, 12, 14, 10, 52, 0))
    assert "[oculto]" in d["jobs"][0]["error"] and "segredo-123" not in d["jobs"][0]["error"]

    j = vclient.get(f"/api/brands/default/contents/{UID}/json").json()
    assert set(j) == {"request", "settings", "scenes"}

    n = vclient.get(f"/api/brands/default/contents/{UID}/narration").json()
    assert n["scenes"][0]["text"] == "oi" and n["scenes"][0]["words"][0]["word"] == "oi"
    assert n["subtitle"] == {"enabled": True, "style": "karaoke", "max_words": 3}

    a = vclient.get(f"/api/brands/default/contents/{UID}/assets").json()
    assert a["files"] == []  # sem arquivos em contents/<uid>/assets nem chaves de asset no resolved

    raw = " ".join([lst.__repr__(), d.__repr__(), j.__repr__(), n.__repr__(), a.__repr__()])
    for key in SECRET_KEYS:
        assert f"'{key}'" not in raw


def test_capa_cai_no_video_sem_imagem(vclient, session, cstorage):
    (cstorage / "contents" / UID).mkdir(parents=True)
    (cstorage / "contents" / UID / "video.mp4").write_bytes(b"mp4")
    c = _content(session, _default_brand(session))
    c.video_key = f"contents/{UID}/video.mp4"
    session.flush()
    item = vclient.get("/api/brands/default/contents", params={"q": UID}).json()["items"][0]
    assert item["cover_url"] == f"/storage/contents/{UID}/video.mp4"


def test_conteudo_de_outra_marca_404(vclient, session):
    _content(session, _default_brand(session))
    assert vclient.get(f"/api/brands/lojao-preco-caido/contents/{UID}").status_code == 404
    assert vclient.get(f"/api/brands/default/contents/{UID}").status_code == 200


def test_publicacoes_formato_e_sem_segredos(vclient, session):
    brand = _default_brand(session)
    c = _content(session, brand)
    acc = YoutubeAccount(brand_id=brand.id, channel_id="UC_TESTE_VIEWER", channel_title="Canal Teste",
                         access_token="enc", refresh_token="enc")
    session.add(acc)
    session.flush()
    session.add(YoutubePublication(uid="TESTPUBVIEWER0000000001", content_id=c.id, account_id=acc.id,
                                   title="Titulo", description="Desc", privacy="private", status="queued",
                                   scheduled_at=datetime(2026, 12, 15, 0, 34, 0), external_id="ext-1",
                                   tags=["a"]))
    session.flush()
    r = vclient.get("/api/brands/default/publications", params={"network": "youtube", "status": "queued"})
    body = r.json()
    assert r.status_code == 200 and body["total"] >= 1
    item = next(i for i in body["items"] if i["uid"] == "TESTPUBVIEWER0000000001")
    assert set(item) == {
        "network", "uid", "brand_slug", "status", "in_progress", "approval", "imported", "account", "content_uid",
        "content_title", "title", "text", "tags", "privacy", "made_for_kids", "media_type", "scheduled_at",
        "published_at", "created_at", "external_url", "thumb_url", "attempts", "next_attempt_at", "error",
    }
    assert item["account"] == "Canal Teste" and item["in_progress"] is True
    assert item["scheduled_at"] == "2026-12-15T00:34:00.000Z" and item["imported"] is False
    assert "enc" not in repr(item) and "ext-1" not in repr(item)
    assert vclient.get("/api/brands/default/publications", params={"network": "x"}).status_code == 422


def test_spa_sem_dist_e_fora_do_prefixo(vclient, monkeypatch, tmp_path):
    monkeypatch.setattr(viewer, "DIST", tmp_path / "nao-existe")
    r = vclient.get("/m/default")
    assert r.status_code == 200 and "npm run build" in r.text
    assert vclient.get("/api/qualquer").status_code == 404
    assert vclient.get("/storage/qualquer.mp4").status_code == 404
    assert vclient.get("/.env").status_code == 404


def test_spa_com_dist(vclient, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "a.js").write_text("x")
    (tmp_path / "segredo.txt").write_text("fora")
    monkeypatch.setattr(viewer, "DIST", dist)
    assert vclient.get("/").text == "<html>app</html>"
    assert vclient.get("/m/default/c/x/video").text == "<html>app</html>"
    assert vclient.get("/assets/a.js").text == "x"
    assert "fora" not in vclient.get("/../segredo.txt").text
    assert vclient.get("/%2e%2e/segredo.txt").status_code == 404


# ---------- proxy /api/remote-assets (viewer -> API), httpx mockado ----------


def _ra_api(monkeypatch, handler):
    """Troca o cliente do proxy por um que responde com `handler` (sem API real)."""
    monkeypatch.setattr(
        viewer, "_ra_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api.test"),
    )


def test_remote_assets_post_repassa_json_e_devolve_201(vclient, monkeypatch):
    seen = {}

    def handler(req):
        seen.update(method=req.method, path=req.url.path, ctype=req.headers.get("content-type"),
                    body=json.loads(req.content))
        return httpx.Response(201, json={"slug": "qa_teste", "media": []})

    _ra_api(monkeypatch, handler)
    r = vclient.post("/api/remote-assets", json={"slug": "qa_teste", "name": "QA"})
    assert r.status_code == 201 and r.json() == {"slug": "qa_teste", "media": []}
    assert seen == {"method": "POST", "path": "/remote-assets", "ctype": "application/json",
                    "body": {"slug": "qa_teste", "name": "QA"}}


def test_remote_assets_get_lista_repassa_q(vclient, monkeypatch):
    seen = {}

    def handler(req):
        seen.update(path=req.url.path, query=parse_qs(req.url.query.decode()))
        return httpx.Response(200, json=[])

    _ra_api(monkeypatch, handler)
    assert vclient.get("/api/remote-assets", params={"q": "qa b"}).json() == []
    assert seen == {"path": "/remote-assets", "query": {"q": ["qa b"]}}


def test_remote_assets_media_patch_e_delete_204_sem_corpo(vclient, monkeypatch):
    seen = []

    def handler(req):
        seen.append((req.method, req.url.path, req.headers.get("content-type")))
        if req.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json={"id": 12, "is_invalid": True})

    _ra_api(monkeypatch, handler)
    r = vclient.patch("/api/remote-assets/qa_teste/media/12", json={"is_invalid": True})
    assert r.status_code == 200 and r.json()["is_invalid"] is True
    r = vclient.delete("/api/remote-assets/qa_teste/media/12")
    assert r.status_code == 204 and r.content == b""
    assert seen == [("PATCH", "/remote-assets/qa_teste/media/12", "application/json"),
                    ("DELETE", "/remote-assets/qa_teste/media/12", None)]


def test_remote_assets_repassa_409_e_422(vclient, monkeypatch):
    _ra_api(monkeypatch, lambda req: httpx.Response(409, json={"detail": "Slug já existe"}))
    r = vclient.post("/api/remote-assets", json={"slug": "qa_teste", "name": "QA"})
    assert r.status_code == 409 and r.json() == {"detail": "Slug já existe"}

    _ra_api(monkeypatch, lambda req: httpx.Response(422, json={"detail": [{"loc": ["body", "slug"], "msg": "x"}]}))
    r = vclient.post("/api/remote-assets", json={"slug": "Qa-Teste", "name": "QA"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "slug"]


def test_remote_assets_fora_da_allowlist_404_sem_chamar_api(vclient, monkeypatch):
    calls = []
    _ra_api(monkeypatch, lambda req: calls.append(req) or httpx.Response(200, json={}))
    for path in ("/api/remote-assets/Qa-Teste", "/api/remote-assets/qa_teste/media/abc",
                 "/api/remote-assets/qa_teste/media/1",
                 "/api/remote-assets/qa_teste/outra", "/api/remote-assets-x", "/api/remote-assets/%2e%2e/brands"):
        assert vclient.get(path).status_code == 404, path
        if path.endswith("/media/1"):
            continue  # DELETE de mídia é permitido; só o GET é bloqueado
        assert vclient.delete(path).status_code in (404, 405), path
    assert calls == []


def test_remote_assets_escrita_sem_json_415(vclient, monkeypatch):
    calls = []
    _ra_api(monkeypatch, lambda req: calls.append(req) or httpx.Response(201, json={}))
    r = vclient.post("/api/remote-assets", content=b"slug=qa_teste",
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415
    r = vclient.patch("/api/remote-assets/qa_teste", content=b"name=x")
    assert r.status_code == 415
    assert calls == []


def test_remote_assets_api_fora_do_ar_502(vclient, monkeypatch):
    def handler(req):
        raise httpx.ConnectError("recusado", request=req)

    _ra_api(monkeypatch, handler)
    r = vclient.get("/api/remote-assets")
    assert r.status_code == 502
    assert r.json() == {"detail": "API de remote assets indisponível"}


def test_remote_assets_metodos_fora_do_proxy_405(vclient):
    assert vclient.post("/api/brands").status_code == 405
    assert vclient.put("/api/remote-assets", json={}).status_code == 405
