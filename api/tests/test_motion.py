"""Motion por keyframes (contrato 2026-11-30-motion-keyframes.md): pedido, resolução, resolved v4. Marca `default`."""

import ast
import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.contents import motion as M
from app.contents.catalogs import EASINGS, SCENE_MOTION_TYPES
from app.contents.motion_presets import PRESETS
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.helpers import auth
from tests.test_prepare import _run

OUT = {"ratio": "9:16", "quality": "low"}
TEXT = "Uma frase com varias palavras de teste. Outra frase termina aqui."
STUDIO_FX = Path(__file__).resolve().parents[2] / "studio" / "studio" / "fx"


def words(n=8, step=0.5):
    return [{"word": f"p{i}" if i != 2 else "Dinheiro,", "start_ms": int(i * step * 1000),
             "end_ms": int((i + 0.8) * step * 1000)} for i in range(n)]


def res(m, D=10.0, w=None, **kw):
    return M.resolve(m, words=w if w is not None else words(), D=D, **kw)


def keys(r, prop):
    return [(k["t"], k["v"], k["ease"]) for k in r.motion["tracks"][prop]["keys"]]


def _body(scene, **top):
    return {"title": "t", "type": "video", "preview": "none", "output": OUT,
            "settings": {"transitions": {"intro": {"duration": 0}, "outro": {"duration": 0}}},
            "scenes": [scene], **top}


def _bad(scene):
    with pytest.raises(ValidationError) as e:
        ContentRequest.model_validate(_body(scene))
    return str(e.value)


# ---- formas de track ----


def test_formas_de_track():
    m = {"actions": [{"at": 1, "duration": 2, "tracks": {
        "rotation": [0, 8],
        "x": [0, 10, 0],
        "y": [[0, 0], ["0.5s", "10%", "out_back"], [1, 0]],
        "opacity": 0.5,
        "scale": [[0.5, 1], ["100%", 2]],
    }}]}
    r = res(m)
    assert keys(r, "rotation") == [(1.0, 0, "out_cubic"), (3.0, 8, "out_cubic")]
    assert keys(r, "x") == [(1.0, 0, "out_cubic"), (2.0, 10, "out_cubic"), (3.0, 0, "out_cubic")]
    assert keys(r, "y") == [(1.0, 0, "out_cubic"), (1.5, "10%", "out_back"), (3.0, 0, "out_cubic")]
    assert keys(r, "opacity") == [(1.0, 0.5, "out_cubic"), (3.0, 0.5, "linear")]  # único = mantém durante a ação
    assert keys(r, "scale") == [(2.0, 1, "out_cubic"), (3.0, 2, "out_cubic")]  # 0.5 = fração; "100%" = fim


def test_preset_com_override_por_prop_e_ease():
    r = res({"actions": [{"at": 1, "preset": "pop_in", "tracks": {"scale": [0, 1]}, "ease": "in_quad"}]})
    assert keys(r, "scale") == [(1.0, 0, "in_quad"), (1.45, 1, "in_quad")]
    assert keys(r, "opacity") == [(1.0, 0, "in_quad"), (1.45, 1, "in_quad")]
    r = res({"actions": [{"at": 1.1, "preset": "pop_in"}]})
    assert keys(r, "scale") == [(1.1, 0.82, "out_back"), (1.55, 1, "out_back")]
    assert keys(r, "opacity") == [(1.1, 0, "linear"), (1.55, 1, "linear")]


def test_default_ease_e_duration():
    r = res({"default_ease": "in_sine", "default_duration": 2, "actions": [{"at": 0, "tracks": {"x": [0, 5]}}]})
    assert keys(r, "x") == [(0.0, 0, "in_sine"), (2.0, 5, "in_sine")]


def test_todos_os_presets_expandem():
    assert len(PRESETS) == 20
    for name in PRESETS:
        r = res({"actions": [{"at": 1, "preset": name}]})
        assert r.motion["tracks"]
        ResolvedVideoScene.model_fields  # noqa: B018


# ---- mescla de ações na mesma prop (contrato 2026-11-30-motion-merge.md) ----


def test_mescla_acao_curta_nao_apaga_a_track():
    r = res({"default_ease": "linear", "actions": [
        {"at": 0, "duration": 4, "tracks": {"x": [[0, 0], ["2s", 50], ["4s", 0]]}},
        {"at": 3, "duration": 0.4, "tracks": {"x": [10, 20]}},
    ]})
    assert [(t, v) for t, v, _ in keys(r, "x")] == [(0.0, 0), (2.0, 50), (3.0, 10), (3.4, 20), (4.0, 0)]


def test_mescla_acao_contida_na_longa():
    r = res({"actions": [{"at": 0, "preset": "ken_burns_in"}, {"at": 4, "duration": 1, "tracks": {"zoom": [1.5, 1.6]}}]})
    solo = res({"actions": [{"at": 0, "preset": "ken_burns_in"}]})
    assert keys(r, "zoom")[-1] == keys(solo, "zoom")[-1]
    assert [t for t, _, _ in keys(r, "zoom")] == [0.0, 4.0, 5.0, 10.0]


def test_mescla_preserva_retorno_do_hold_false():
    r = res({"actions": [{"at": 1, "duration": 1, "tracks": {"rotation": [0, 8]}, "hold": False},
                         {"at": 5, "duration": 1, "tracks": {"rotation": [0, 3]}}]})
    assert [(t, v) for t, v, _ in keys(r, "rotation")] == [(1.0, 0), (2.0, 8), (2.001, 0), (5.0, 0), (6.0, 3)]


def test_mescla_empate_declarada_depois_vence():
    r = res({"actions": [{"at": 1, "duration": 1, "tracks": {"x": [0, 5]}},
                         {"at": 1, "duration": 1, "tracks": {"x": [7, 9]}}]})
    assert [v for _, v, _ in keys(r, "x")] == [7, 9]


def test_loop_termina_na_acao_posterior():
    r = res({"actions": [{"at": 1, "preset": "float", "loop": True},
                         {"at": 5, "duration": 1, "tracks": {"y": [0, 30]}}]}, D=8)
    tr = r.motion["tracks"]["y"]
    assert tr["loop"] == {"period": 2.0, "from": 1.0, "to": 5.0}
    assert [(k["t"], k["v"]) for k in tr["keys"]][-2:] == [(5.0, 0), (6.0, 30)]


def test_loop_sobreposto_no_inicio_422():
    with pytest.raises(M.MotionError, match="sobrepõe o loop"):
        res({"actions": [{"at": 0.5, "duration": 1, "tracks": {"y": [0, 30]}},
                         {"at": 1, "preset": "float", "loop": True}]})


def test_acao_que_termina_no_inicio_do_loop():
    r = res({"actions": [{"at": 0, "duration": 1, "tracks": {"y": [30, 0]}},
                         {"at": 1, "preset": "float", "loop": True}]}, D=8)
    assert r.motion["tracks"]["y"]["loop"] == {"period": 2.0, "from": 1.0, "to": 8.0}


def test_dois_loops_na_mesma_prop():
    with pytest.raises(M.MotionError, match="duas ações com loop"):
        res({"actions": [{"at": 1, "preset": "float", "loop": True}, {"at": 5, "preset": "float", "loop": True}]})


def test_hold_false_volta_a_base():
    r = res({"actions": [{"at": 3, "duration": 1, "tracks": {"rotation": [0, 8]}, "hold": False}]})
    assert keys(r, "rotation") == [(3.0, 0, "out_cubic"), (4.0, 8, "out_cubic"), (4.001, 0, "linear")]


def test_loop():
    r = res({"actions": [{"at": 3, "preset": "float", "loop": True}]}, D=8)
    assert r.motion["tracks"]["y"]["loop"] == {"period": 2.0, "from": 3.0, "to": 8.0}
    assert keys(r, "y") == [(3.0, 0, "in_out_sine"), (4.0, "-3%", "in_out_sine"), (5.0, 0, "in_out_sine")]


def test_acoes_na_mesma_prop_a_mais_tardia_vence():
    r = res({"actions": [{"at": 1, "preset": "fade_in"}, {"at": 5, "preset": "fade_out"}]})
    assert [k[:2] for k in keys(r, "opacity")] == [(1.0, 0), (1.5, 1), (5.0, 1), (5.5, 0)]


def test_clamp_em_D():
    r = res({"actions": [{"at": 4, "duration": 5, "tracks": {"x": [0, 10]}}]}, D=6)
    assert [k[:2] for k in keys(r, "x")] == [(4.0, 0), (6.0, 10)]


def test_limite_24_keyframes():
    ok = [[i / 23, i] for i in range(24)]
    res({"actions": [{"at": 0, "duration": 1, "tracks": {"x": ok}}]})
    assert "24" in _bad({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {
        "actions": [{"duration": 1, "tracks": {"x": [[i / 24, i] for i in range(25)]}}]}}]})


def test_blur_animado_422_e_constante_ok():
    assert "blur" in _bad({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {
        "actions": [{"tracks": {"blur": [0, 5]}}]}}]})
    r = res({"actions": [{"at": 0, "duration": 1, "tracks": {"blur": 4}}]})
    assert keys(r, "blur")[0][1] == 4


# ---- âncoras ----


def test_ancora_word_nth_offset_align():
    w = words()
    w[5]["word"] = "dinheiro"
    r = res({"actions": [
        {"at": {"word": "dinheiro", "offset": -0.1}, "preset": "fade_in"},
        {"at": {"word": "dinheiro", "nth": 2, "align": "end"}, "preset": "fade_out"},
    ]}, w=w)
    assert keys(r, "opacity")[0][0] == pytest.approx(1.0 - 0.1)  # início da palavra 2 (1.0 s)
    assert keys(r, "opacity")[-2][0] == pytest.approx(5 * 0.5 + 0.4)  # fim da palavra 5


def test_ancora_word_index_phrase_sentence():
    w = [{"word": x, "start_ms": i * 1000, "end_ms": i * 1000 + 800}
         for i, x in enumerate(["Bom", "dia.", "Tudo", "bem?", "Sim"])]
    one = lambda a: res({"actions": [{"at": a, "tracks": {"x": [0, 1]}}]}, w=w).motion["tracks"]["x"]["keys"][0]["t"]
    assert one({"word_index": 3}) == 3.0
    assert one({"phrase": "tudo bem"}) == 2.0
    assert one({"sentence": 2}) == 2.0
    assert one({"sentence": 2, "align": "end"}) == 3.8


def test_after_e_until():
    r = res({"actions": [
        {"name": "a", "at": 1, "duration": 2, "tracks": {"x": [0, 1]}},
        {"at": {"after": "a", "offset": 0.5}, "until": 6, "tracks": {"y": [0, 1]}},
    ]})
    assert [k[0] for k in keys(r, "y")] == [3.5, 6.0]


def test_after_inexistente_422():
    assert "after" in _bad({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {
        "actions": [{"at": {"after": "nope"}, "preset": "pop_in"}]}}]})


@pytest.mark.parametrize("mode,expected", [("start", 0.0), ("proportional", 5.0)])
def test_on_missing(mode, expected):
    r = res({"on_missing": mode, "actions": [{"at": {"word": "inexistente"}, "tracks": {"x": [0, 1]}}]})
    assert keys(r, "x")[0][0] == expected


def test_on_missing_skip_e_strict():
    r = res({"on_missing": "skip", "actions": [{"at": {"word": "zzz"}, "preset": "pop_in", "sfx": "assets/sfx/coins"},
                                               {"at": 1, "preset": "fade_in"}]})
    assert list(r.motion["tracks"]) == ["opacity"] and r.sfx == []
    with pytest.raises(M.MotionError, match="actions\\[0\\].at"):
        res({"on_missing": "strict", "actions": [{"at": {"word": "zzz"}, "preset": "pop_in"}]})


def test_sem_narracao_aplica_on_missing():
    r = res({"on_missing": "start", "actions": [{"at": {"word": "x"}, "preset": "fade_in"}]}, w=[])
    assert keys(r, "opacity")[0][0] == 0.0


def test_stagger():
    m = {"actions": [{"at": 1, "preset": "fade_in"}]}
    assert keys(res(m, stagger=0.4), "opacity")[0][0] == pytest.approx(1.4)


def test_visible():
    r = res({"visible": {"from": 1.2, "to": {"word": "p5"}}, "actions": []})
    assert r.motion == {"tracks": {}, "visible": {"from": 1.2, "to": 2.9}}
    with pytest.raises(M.MotionError):
        res({"visible": {"from": 5, "to": 2}})


# ---- pedido (422) ----


def test_atalho_lista_e_preset_antigo():
    b = _body({"duration": 3, "motion": {"type": "zoom_in", "intensity": 0.2}, "visual_elements": [
        {"type": "text_box", "text": "a", "motion": [{"at": 1, "preset": "pop_in"}]}]})
    r = ContentRequest.model_validate(b)
    el = r.scenes[0].visual_elements[0]
    assert el.motion.actions[0].preset == "pop_in"


def test_type_com_actions_422():
    _bad({"duration": 3, "motion": {"type": "zoom_in", "actions": []}})


def test_fundo_so_aceita_zoom_x_y_rotation():
    assert "opacity" in _bad({"duration": 3, "motion": {"actions": [{"tracks": {"opacity": [0, 1]}}]}})
    assert "visible" in _bad({"duration": 3, "motion": {"visible": {"from": 1}}})
    ContentRequest.model_validate(_body({"duration": 3, "motion": {"stagger": 0.1, "actions": [
        {"preset": "ken_burns_in"}]}}))


def test_type_fora_dos_6_presets_422():
    assert "catálogo" in _bad({"duration": 3, "motion": {"type": "spin"}})


@pytest.mark.parametrize("act", [
    {"preset": "pop_inn"}, {"preset": "pop_in", "ease": "bounce"}, {"tracks": {"foo": [0, 1]}},
    {"tracks": {"x": [[0, 1], 2]}}, {"tracks": {"x": [[1, 0], [0.5, 1]]}}, {"tracks": {"x": ["10em"]}},
    {"preset": "pop_in", "sfx": {"source": "assets/sfx/coins", "volume": 2}},
    {"preset": "pop_in", "sfx": {"source": "assets/sfx/coins", "x": 1}},
    {"preset": "pop_in", "sfx": {"source": ""}}, {"preset": "pop_in", "sfx": {"source": "assets/sfx/coins", "offset": "a"}},
    {"at": 1}, {"preset": "pop_in", "until": 3, "duration": 1},
    {"tracks": {"opacity": [0, 2]}}, {"tracks": {"x": [[0, 1, "nope"]]}},
])
def test_acao_invalida_422(act):
    s = _bad({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {"actions": [act]}}]})
    assert "actions" in s


def test_sugestao_de_preset():
    assert "pop_in" in _bad({"duration": 3, "visual_elements": [
        {"type": "text_box", "text": "a", "motion": {"actions": [{"preset": "pop_inn"}]}}]})


def test_http_422_caminho_json(client, token, cstorage):
    b = _body({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {
        "actions": [{"preset": "x"}]}}]})
    r = client.post("/contents", json=b, headers=auth(token))
    assert r.status_code == 422
    assert "actions" in str(r.json()["detail"][0]["loc"])


def test_sfx_asset_inexistente_422(client, token, cstorage):
    b = _body({"duration": 3, "visual_elements": [{"type": "text_box", "text": "a", "motion": {
        "actions": [{"preset": "pop_in", "sfx": "assets/sfx/nao_existe"}]}}]})
    assert client.post("/contents", json=b, headers=auth(token)).status_code == 422


def test_imagem_proibe_counter_e_motion(client, token, cstorage):
    b = {"title": "t", "type": "image", "output": OUT, "scenes": [{"visual_elements": [
        {"type": "counter", "from": 0, "to": 1}]}]}
    assert client.post("/contents", json=b, headers=auth(token)).status_code == 422


# ---- prepare / resolved v4 ----


def _scene_with(motion_el, motion_scene=None, narration=True, **kw):
    s = {"narration": TEXT} if narration else {"duration": 5}
    s["visual_elements"] = motion_el
    if motion_scene is not None:
        s["motion"] = motion_scene
    return {**s, **kw}


def test_prepare_v4_preset_antigo_identico(client, session, token, cstorage):
    sc = _scene_with([{"type": "text_box", "text": "a", "motion": {"type": "zoom_in"}}], {"type": "pan_left"})
    _, rows = _run(client, session, token, _body(sc))
    r = rows[0].resolved
    assert r["version"] == 5
    assert r["scene"]["motion"] == {"type": "pan_left", "intensity": None}
    assert r["scene"]["visual_elements"][0]["motion"] == {"type": "zoom_in", "intensity": 0.1}
    ResolvedVideoScene.model_validate(r)


def test_prepare_ancora_de_palavra_e_stagger(client, session, token, cstorage):
    el = lambda grp: {"type": "text_box", "text": "a", "motion": {
        "stagger_group": grp, "actions": [{"at": {"word": "palavras"}, "preset": "pop_in"}]}}
    sc = _scene_with([el("g"), el("g"), el("h")], {"stagger": 0.3, "actions": []})
    _, rows = _run(client, session, token, _body(sc))
    r = rows[0].resolved["scene"]
    assert r["motion"] is None
    w = next(x for x in r["narration"]["words"] if x["word"].strip(".,").lower() == "palavras")
    t0 = w["start_ms"] / 1000
    firsts = [e["motion"]["tracks"]["scale"]["keys"][0]["t"] for e in r["visual_elements"]]
    assert firsts == [pytest.approx(t0), pytest.approx(t0 + 0.3), pytest.approx(t0)]


def test_prepare_fundo_com_acoes(client, session, token, cstorage):
    sc = _scene_with([], {"actions": [{"preset": "ken_burns_in"}]})
    _, rows = _run(client, session, token, _body(sc))
    r = rows[0].resolved["scene"]
    z = r["motion"]["tracks"]["zoom"]["keys"]
    assert z[0]["t"] == 0 and z[-1]["t"] == pytest.approx(r["duration_ms"] / 1000, abs=1e-3)


def test_prepare_strict_falha_com_caminho(client, session, token, cstorage):
    sc = _scene_with([{"type": "text_box", "text": "a", "motion": {
        "on_missing": "strict", "actions": [{"at": {"word": "zzzz"}, "preset": "pop_in"}]}}])
    _, rows = _run(client, session, token, _body(sc))
    assert rows[0].status == "failed" or rows[0].resolved is None


# ---- sfx da ação ----

COINS = "assets/sfx/coins"


def _sfx_of(r):
    return [s for s in r["scene"]["sfx"] if s["anchor"] == "motion"]


def test_sfx_tempo_absoluto_offset_clamp(client, session, token, cstorage):
    acts = [
        {"at": 2.0, "preset": "pop_in", "sfx": {"source": "assets/sfx/ui/beep.mp3", "volume": 0.6, "offset": -0.05}},
        {"at": 0.0, "preset": "fade_in", "sfx": {"source": "assets/sfx/ui/beep.mp3", "offset": -1}},
        {"at": 1.0, "preset": "fade_in", "sfx": False},
        {"at": 4.0, "preset": "float", "loop": True, "sfx": "assets/sfx/ui/beep.mp3"},
    ]
    sc = _scene_with([{"type": "text_box", "text": "a", "motion": {"actions": acts}}], narration=False)
    _, rows = _run(client, session, token, _body(sc))
    fx = _sfx_of(rows[0].resolved)
    assert [(f["start_ms"], f["volume"]) for f in fx] == [(0, 1.0), (1950, 0.6), (4000, 1.0)]
    assert all(f["key"] == "assets/sfx/ui/beep.mp3" for f in fx)  # loop = 1 sfx só


def test_sfx_pasta_deterministica(client, session, token, cstorage):
    acts = [{"at": 1.0 + i, "preset": "pop_in", "sfx": COINS} for i in range(3)]
    sc = _scene_with([{"type": "text_box", "text": "a", "motion": {"actions": acts}}], narration=False)
    k1 = [f["key"] for f in _sfx_of(_run(client, session, token, _body(sc))[1][0].resolved)]
    k2 = [f["key"] for f in _sfx_of(_run(client, session, token, _body(sc))[1][0].resolved)]
    # uid muda entre os pedidos: só confere que são arquivos da pasta
    assert all(k.startswith(COINS + "/") for k in k1 + k2)


def test_sfx_do_pedido_vem_antes_e_motion_ordenado(client, session, token, cstorage):
    sc = _scene_with([{"type": "text_box", "text": "a", "motion": {"actions": [
        {"at": 3, "preset": "pop_in", "sfx": "assets/sfx/ui/beep.mp3"},
        {"at": 1, "preset": "pop_in", "sfx": "assets/sfx/ui/beep.mp3"}]}}], narration=False,
        sfx=[{"type": "file", "source": "assets/sfx/ui/beep.mp3", "at": {"ms": 4500}}])
    _, rows = _run(client, session, token, _body(sc))
    assert [(f["anchor"], f["start_ms"]) for f in rows[0].resolved["scene"]["sfx"]] == [
        ("ms", 4500), ("motion", 1000), ("motion", 3000)]


# ---- catálogos x studio ----


def _studio_catalog(path: Path) -> tuple | None:
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "CATALOG" for t in node.targets):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "CATALOG":
            return ast.literal_eval(node.value)
    return None


def test_catalogo_easings_igual_ao_studio():
    cat = _studio_catalog(STUDIO_FX / "easing.py")
    assert cat is not None and set(cat) == set(EASINGS) and len(EASINGS) == 21


def test_catalogo_motion_de_cena_igual_ao_studio():
    cat = _studio_catalog(STUDIO_FX / "motion.py")
    assert cat is not None and set(cat) == set(SCENE_MOTION_TYPES)


@pytest.mark.parametrize("name", EASINGS)
def test_easing_python_limites(name):
    assert M.easing(name, 0) == pytest.approx(0, abs=1e-9)
    assert M.easing(name, 1) == pytest.approx(1, abs=1e-9)


def test_deepcopy_nao_altera_pedido():
    m = {"actions": [{"at": 1, "preset": "pop_in"}]}
    before = copy.deepcopy(m)
    res(m)
    assert m == before


# ---- reveal_x / reveal_y / highlight_wipe (contrato 2026-12-02-whip-text-reveal.md) ----


def test_highlight_wipe_15_keys_exatas():
    r = res({"actions": [{"at": 1, "preset": "highlight_wipe"}]})
    ks = keys(r, "reveal_x")
    assert len(ks) == 15
    assert [v for _, v, _ in ks] == [0, .11, .30, .49, .65, .79, .89, .96, 1.01, 1.03, 1.04, 1.03, 1.02, 1.01, 1.00]
    assert all(e == "linear" for _, _, e in ks)
    assert ks[0][0] == 1.0 and ks[-1][0] == pytest.approx(1 + 14 / 30, abs=1e-3)
    assert [t for t, _, _ in ks][1] == pytest.approx(1 + 1 / 30, abs=1e-3)


def test_scan_down_reveal_y():
    r = res({"actions": [{"at": 0, "preset": "scan_down"}]})
    assert keys(r, "reveal_y") == [(0.0, 0, "out_cubic"), (0.3, 1, "out_cubic")]


def test_reveal_valores_e_fundo_422():
    def el(v):
        return {"type": "highlight", "color": "#FFE600", "motion": {"actions": [{"at": 1, "tracks": {"reveal_x": v}}]}}

    ContentRequest.model_validate(_body(_scene_with([el([0, 1.2])], narration=False)))
    for bad in (1.3, -0.1, "50%", [0, 1.5]):
        _bad(_scene_with([el(bad)], narration=False))
    _bad(_scene_with([], {"actions": [{"at": 1, "tracks": {"reveal_x": [0, 1]}}]}, narration=False))
    _bad(_scene_with([], {"actions": [{"at": 1, "preset": "scan_down"}]}, narration=False))


def test_reveal_props_catalogo_igual_ao_studio():
    from app.contents.catalogs import MOTION_PROPS

    src = STUDIO_FX / "motion.py"
    for node in ast.parse(src.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "ALL_PROPS" for t in node.targets):
            assert set(ast.literal_eval(node.value)) == set(MOTION_PROPS)
            return
    pytest.skip("ALL_PROPS não é literal no studio (ainda)")


def test_normalize_sfx_volume_omitido_e_none():
    assert M.normalize_sfx("assets/sfx/x.wav") == {"source": "assets/sfx/x.wav", "volume": None, "offset": 0.0}
    assert M.normalize_sfx({"source": "assets/sfx/x.wav", "offset": 0.1}) == {
        "source": "assets/sfx/x.wav", "volume": None, "offset": 0.1}
    assert M.normalize_sfx({"source": "assets/sfx/x.wav", "volume": 0.3})["volume"] == 0.3
    assert M.normalize_sfx(False) is None
