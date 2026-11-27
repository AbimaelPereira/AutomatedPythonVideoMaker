"""Plano de preenchimento de `directory` visual (segments): build_plan, prepare, anti-repetição. Marca `default`."""

import copy
import shutil
import subprocess

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.contents.resolved import ResolvedVideoScene, resolved_keys
from app.contents.schemas import ContentRequest
from app.core.config import settings
from app.generators import pick
from app.jobs.models import Job
from tests.helpers import REAL_ASSETS, auth, fixture
from tests.test_prepare import _run
from worker.loop import run_one

OUT = {"ratio": "9:16", "quality": "low"}


def _mp4(path, seconds):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=64x64:rate=10:duration={seconds}",
         "-pix_fmt", "yuv420p", str(path)], check=True)


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("bg")
    for d, files in {"long": [8, 9, 10], "short": [1, 1.5, 2], "clip": [1.2], "one": [8]}.items():
        (root / d).mkdir()
        for i, sec in enumerate(files):
            _mp4(root / d / f"v{i}.mp4", sec)
    shutil.copy(REAL_ASSETS / "images" / "1.png", root / "short" / "img.png")
    (root / "imgs").mkdir()
    for n in ("1.png", "2.png"):
        shutil.copy(REAL_ASSETS / "images" / n, root / "imgs" / n)
    return root


@pytest.fixture
def dstorage(tmp_path, monkeypatch, media_dir):
    """Storage temporário com `assets/` próprio (cópia das fontes) + `assets/bg` com as mídias de teste.
    Sem symlinks para fora de `assets/`: o POST resolve chaves seguindo links."""
    for f in ("Inter", "LibreBaskerville"):  # fontes do default da marca e dos fixtures
        shutil.copytree(REAL_ASSETS / "fonts" / f, tmp_path / "assets" / "fonts" / f)
    shutil.copytree(media_dir, tmp_path / "assets" / "bg")
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    monkeypatch.delenv("FAKE_FAIL_JOB_TYPES", raising=False)
    return tmp_path


def _total(plan):
    return sum(s["duration_ms"] for s in plan)


# ---------- build_plan ----------


def test_prefer_single_cobre_com_um_segmento(dstorage):
    plan = pick.build_plan("assets/bg/long", 3000, seed="u|s1|bg")
    assert len(plan) == 1 and plan[0]["duration_ms"] == 3000 and plan[0]["loop"] is False
    assert 0 <= plan[0]["start_ms"] <= 8000 - 3000 and plan[0]["kind"] == "video"
    assert plan[0]["width"] == 64 and plan[0]["height"] == 64


def test_prefer_single_sem_cobertura_vira_concat(dstorage):
    plan = pick.build_plan("assets/bg/short", 5000, seed="u|s1|bg")
    assert len(plan) > 1 and _total(plan) == 5000


def test_single_curto_loop(dstorage):
    plan = pick.build_plan("assets/bg/clip", 4000, seed="u|s1|bg", strategy="single")
    assert plan == [{"key": "assets/bg/clip/v0.mp4", "kind": "video", "start_ms": 0, "duration_ms": 4000,
                     "loop": True, "width": 64, "height": 64}]


def test_single_longo_corta_trecho(dstorage):
    plan = pick.build_plan("assets/bg/one", 2000, seed="u|s1|bg", strategy="single")
    assert len(plan) == 1 and plan[0]["loop"] is False and plan[0]["duration_ms"] == 2000


def test_imagem_conta_image_duration(dstorage):
    plan = pick.build_plan("assets/bg/imgs", 9000, seed="u|s1|bg", strategy="concat")
    assert [s["duration_ms"] for s in plan] == [4000, 4000, 1000] and all(s["kind"] == "image" for s in plan)
    assert all(s["start_ms"] == 0 for s in plan)
    one = pick.build_plan("assets/bg/imgs", 3000, seed="u|s1|bg", image_duration_ms=5000)
    assert len(one) == 1 and one[0]["duration_ms"] == 3000


@pytest.mark.parametrize("strategy", ["prefer_single", "concat", "single"])
@pytest.mark.parametrize("target", [500, 1700, 4000, 9500, 23000])
@pytest.mark.parametrize("directory", ["long", "short", "clip", "one", "imgs"])
def test_soma_das_duracoes_igual_ao_alvo(dstorage, strategy, target, directory):
    for seed in ("a", "b"):
        plan = pick.build_plan(f"assets/bg/{directory}", target, seed=seed, strategy=strategy)
        assert _total(plan) == target and all(s["duration_ms"] > 0 for s in plan)


def test_concat_nova_volta_quando_a_pasta_nao_basta(dstorage):
    plan = pick.build_plan("assets/bg/clip", 5000, seed="s", strategy="concat")
    assert [s["duration_ms"] for s in plan] == [1200, 1200, 1200, 1200, 200]


def test_concat_nao_repete_na_passada(dstorage):
    plan = pick.build_plan("assets/bg/long", 20000, seed="s", strategy="concat")
    keys = [s["key"] for s in plan]
    assert len(plan) == 3 and len(set(keys)) == 3  # 8s + 9s + trecho do 3º (sobra)


def test_max_clips_estica_o_ultimo(dstorage):
    plan = pick.build_plan("assets/bg/short", 20000, seed="s", strategy="concat", max_clips=2)
    assert len(plan) == 2 and _total(plan) == 20000
    assert plan[-1]["loop"] is True and plan[-1]["start_ms"] == 0


def test_determinismo_e_avoid(dstorage):
    a = pick.build_plan("assets/bg/long", 3000, seed="x")
    assert a == pick.build_plan("assets/bg/long", 3000, seed="x")
    b = pick.build_plan("assets/bg/long", 3000, seed="x", avoid=[a[0]["key"]])
    assert b[0]["key"] != a[0]["key"]
    # pasta toda evitada: volta o bolo inteiro sem erro
    keys = ["assets/bg/one/v0.mp4"]
    assert pick.build_plan("assets/bg/one", 3000, seed="x", avoid=keys)[0]["key"] == keys[0]


# ---------- prepare ----------


def _body(scenes, **settings_):
    return {"title": "t", "type": "video", "preview": "none", "output": OUT,
            "settings": {"background": {"audio": None}, **settings_}, "scenes": scenes}


def _bgscene(duration, directory="assets/bg/long", fill=None, **kw):
    v = {"type": "directory", "source": directory}
    if fill:
        v["fill"] = fill
    return {"duration": duration, "background": {"visual": v}, **kw}


def _bg(s):
    return s.resolved["settings"]["background"]["visual"]


def test_prepare_background_directory(client, session, token, dstorage):
    _, sc = _run(client, session, token, _body([_bgscene(3), _bgscene(5, "assets/bg/short")]))
    for s, want in zip(sc, (3000, 5000)):
        v = _bg(s)
        ResolvedVideoScene.model_validate(s.resolved)
        assert v["type"] == "directory" and v.get("key") is None and v["source"].startswith("assets/bg/")
        assert sum(x["duration_ms"] for x in v["segments"]) == want
        for k in resolved_keys(s.resolved):
            assert (dstorage / k).exists(), k


def test_sem_repeticao_entre_cenas(client, session, token, dstorage):
    _, sc = _run(client, session, token, _body([_bgscene(3), _bgscene(3), _bgscene(3)]))
    keys = [_bg(s)["segments"][0]["key"] for s in sc]
    assert len(set(keys)) == 3


def test_janela_zero_desliga_anti_repeticao(client, session, token, dstorage):
    fill = {"no_repeat_window": 0}
    _, sc = _run(client, session, token, _body([_bgscene(3, "assets/bg/one", fill) for _ in range(3)]))
    assert len({_bg(s)["segments"][0]["key"] for s in sc}) == 1  # só 1 arquivo: repete sem erro


def test_pasta_com_um_arquivo_repete_sem_erro(client, session, token, dstorage):
    _, sc = _run(client, session, token, _body([_bgscene(2, "assets/bg/one") for _ in range(3)]))
    assert all(s.resolved for s in sc)


def test_redo_mantem_o_plano(client, session, token, dstorage):
    c, sc = _run(client, session, token, _body([_bgscene(3, "assets/bg/short"), _bgscene(5, "assets/bg/short")]))
    before = copy.deepcopy(_bg(sc[1]))
    r = client.put(f"/contents/{c.uid}/scenes/2", json={"request": None, "force": True}, headers=auth(token))
    assert r.status_code == 200
    while session.scalar(select(Job).where(Job.content_id == c.id, Job.type == "prepare", Job.status == "pending")):
        run_one(session, content_id=c.id)
    session.refresh(sc[1])
    assert _bg(sc[1]) == before


def test_elemento_directory_com_janela(client, session, token, dstorage):
    el = {"type": "directory", "source": "assets/bg/short", "start": 1, "end": 4,
          "placement": {"anchor": ["center", "center"], "width": "50%"}, "fill": {"strategy": "concat"}}
    _, sc = _run(client, session, token, _body([{"duration": 6, "visual_elements": [el, {**el, "end": None}]}]))
    r = sc[0].resolved
    ResolvedVideoScene.model_validate(r)
    e0, e1 = r["scene"]["visual_elements"]
    assert e0["type"] == "directory" and "key" not in e0 and e0["source"] == "assets/bg/short"
    assert sum(x["duration_ms"] for x in e0["segments"]) == 3000
    assert sum(x["duration_ms"] for x in e1["segments"]) == 5000  # sem end: até o fim da cena
    assert e0["start"] == 1 and e0["placement"]["width"] == "50%"


def test_imagem_directory_sorteia_uma_imagem_e_ignora_fill(client, session, token, dstorage):
    b = fixture("image_carousel")
    b["scenes"] = b["scenes"][:2]
    for s in b["scenes"]:
        s["background"] = {"visual": {"type": "directory", "source": "assets/bg/imgs",
                                      "fill": {"strategy": "concat"}}}
        s["visual_elements"] = [{"type": "directory", "source": "assets/bg/imgs"}]
    _, sc = _run(client, session, token, b)
    for s in sc:
        v = s.resolved["settings"]["background"]["visual"]
        assert v["type"] == "image" and v["key"].startswith("assets/bg/imgs/") and v.get("segments") is None
        el = s.resolved["scene"]["visual_elements"][0]
        assert el["type"] == "image" and el["source_type"] == "directory" and el["key"].startswith("assets/bg/imgs/")


# ---------- schema ----------


@pytest.mark.parametrize("visual", [
    {"type": "image", "source": "assets/images/1.png", "fill": {"strategy": "concat"}},
    {"type": "color", "color": "#000", "fill": {}},
])
def test_fill_so_em_directory(visual):
    d = fixture("short_scenes")
    d["scenes"][0]["background"] = {"visual": visual}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


@pytest.mark.parametrize("fill", [{"strategy": "x"}, {"image_duration_ms": 0}, {"no_repeat_window": -1},
                                  {"strategy": "single", "max_clips": 2}, {"foo": 1}])
def test_fill_invalido(fill):
    d = fixture("short_scenes")
    d["scenes"][0]["background"] = {"visual": {"type": "directory", "source": "assets/images", "fill": fill}}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_resolved_directory_soma_errada_ou_com_key():
    from tests.test_resolved_schema import VIDEO

    seg = {"key": "assets/bg/a.mp4", "kind": "video", "start_ms": 0, "duration_ms": 5230, "loop": False,
           "width": 64, "height": 64}
    ok = copy.deepcopy(VIDEO)
    ok["settings"]["background"]["visual"] = {"type": "directory", "source": "assets/bg/", "segments": [seg]}
    ResolvedVideoScene.model_validate(ok)
    bad = copy.deepcopy(ok)
    bad["settings"]["background"]["visual"]["segments"][0]["duration_ms"] = 5000
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(bad)
    withkey = copy.deepcopy(ok)
    withkey["settings"]["background"]["visual"]["key"] = "assets/bg/a.mp4"
    with pytest.raises(ValidationError):
        ResolvedVideoScene.model_validate(withkey)
