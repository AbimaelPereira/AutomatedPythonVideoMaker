import copy

import pytest
from pydantic import ValidationError

from app.contents.schemas import ContentRequest
from tests.helpers import fixture


@pytest.mark.parametrize("name", ["short_scenes", "chapters", "placement_16x9", "image_carousel"])
def test_fixtures_validas(name):
    ContentRequest.model_validate(fixture(name))


@pytest.mark.parametrize("name", ["invalid_extra_field", "invalid_scenes_and_chapters", "invalid_asset_dotdot"])
def test_fixtures_invalidas(name):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(fixture(name))


def test_asset_ausente_passa_no_schema():
    # existência é checada no service, não no schema
    ContentRequest.model_validate(fixture("invalid_asset_missing"))


@pytest.mark.parametrize("key", ["./assets/x.png", "/abs/x.png", "images/x.png", "assets/a/../b.png"])
def test_chave_invalida(key):
    d = fixture("short_scenes")
    d["scenes"][2]["background"]["visual"]["source"] = key
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_nem_scenes_nem_chapters():
    d = fixture("short_scenes")
    del d["scenes"]
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


@pytest.mark.parametrize(
    "patch",
    [
        lambda d: d.update(preview="auto"),
        lambda d: d["scenes"][0].update(narration="oi"),
        lambda d: d["scenes"][0].update(motion={"type": "zoom_in"}),
        lambda d: d["scenes"][0].update(duration=2),
        lambda d: d["scenes"][0].update(tts={"provider": "edge", "voice": "x"}),
        lambda d: d["settings"].update(subtitle={"enabled": True}),
        lambda d: d["settings"].update(background={"audio": {"type": "file", "source": "assets/music/x.mp3"}}),
        lambda d: d["scenes"][0]["visual_elements"][0].update(start=1),
    ],
)
def test_image_recusa_campos_de_video(patch):
    d = copy.deepcopy(fixture("image_carousel"))
    patch(d)
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_ratio_invalido():
    d = fixture("short_scenes")
    d["output"]["ratio"] = "3:1"
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


# ---------- placement (formato do motor antigo) ----------
from pydantic import ValidationError as _VE  # noqa: E402

from app.contents.schemas import GlobalPlacement, SubtitlePlacement, VisualPlacement  # noqa: E402


@pytest.mark.parametrize("p", [
    {"anchor": ["right", "center"], "width": "70%"},
    {"anchor": ["70%", "50%"], "width": 640},
    {"anchor": [120, "bottom"]},
    {"width": "100%"},
])
def test_visual_placement_valido(p):
    VisualPlacement.model_validate(p)


@pytest.mark.parametrize("p", [
    {"anchor": "center"},                  # string solta: formato novo descartado
    {"anchor": ["top", "left"]},           # eixos trocados
    {"anchor": ["center"]},
    {"width": 0.8},                        # fração não é aceita
    {"width": "120%"},
    {"width": "100.5%"},
    {"width": 0},
    {"region": "30%"},                     # region só na legenda
    {"safe_area": {"top": 10}},            # safe_area só no global
])
def test_visual_placement_invalido(p):
    with pytest.raises(_VE):
        VisualPlacement.model_validate(p)


def test_subtitle_placement():
    SubtitlePlacement.model_validate({"anchor": ["left", "bottom"], "region": "30%"})
    with pytest.raises(_VE):
        SubtitlePlacement.model_validate({"width": "70%"})


@pytest.mark.parametrize("val", [True, False, "x"])
def test_preview_invalido(val):
    d = fixture("short_scenes")
    d["preview"] = val
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_preview_padrao_auto():
    d = fixture("short_scenes")
    del d["preview"]
    assert ContentRequest.model_validate(d).preview == "auto"


def test_global_placement():
    GlobalPlacement.model_validate({"safe_area": {"top": 960, "bottom": 960, "side": 60}})
    with pytest.raises(_VE):
        GlobalPlacement.model_validate({"anchor": ["center", "center"]})


@pytest.mark.parametrize("sub", [{"style": "outro"}, {"max_words": 0}, {"max_words": 13}, {"max_words": "x"}])
def test_subtitle_style_max_words_invalidos(sub):
    d = copy.deepcopy(fixture("short_scenes"))
    d.setdefault("settings", {})["subtitle"] = sub
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_subtitle_style_max_words_validos():
    d = copy.deepcopy(fixture("short_scenes"))
    d.setdefault("settings", {})["subtitle"] = {"style": "karaoke", "max_words": 5}
    ContentRequest.model_validate(d)


def _icon(name):
    d = fixture("short_scenes")
    d["scenes"][0]["visual_elements"] = [{"type": "icon", "name": name}]
    return d


@pytest.mark.parametrize("name", ["noto:rocket", "mdi:arrow-left", "fluent-emoji:clown-face"])
def test_icon_nome_valido(name):
    ContentRequest.model_validate(_icon(name))


@pytest.mark.parametrize("name", ["rocket", "noto:", ":rocket", "Noto:Rocket", "noto:rocket:x", "noto rocket"])
def test_icon_nome_invalido(name):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_icon(name))


def test_narracao_e_duration_juntas_invalido():
    d = fixture("short_scenes")
    d["scenes"][0] = {"narration": "oi", "duration": 2}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


@pytest.mark.parametrize("sc", [{"narration": "oi"}, {"duration": 2}, {"narration": "  ", "duration": 2}])
def test_narracao_ou_duration(sc):
    d = fixture("short_scenes")
    d["scenes"][0] = sc
    ContentRequest.model_validate(d)


def test_focus_fora_de_tipo_com_foto_422():
    body = copy.deepcopy(fixture("short_scenes"))
    body["scenes"][2]["background"] = {"visual": {"type": "color", "color": "#000000", "focus": "face"}}
    with pytest.raises(ValidationError, match="`focus` não vale para type=color"):
        ContentRequest.model_validate(body)


@pytest.mark.parametrize("visual", [
    {"type": "image", "source": "assets/images/1.png", "focus": "face"},
    {"type": "image", "source": "assets/images/1.png", "focus": "center"},
    {"type": "directory", "source": "assets/images", "focus": "face"},
])
def test_focus_valido_passa(visual):
    body = copy.deepcopy(fixture("short_scenes"))
    body["scenes"][2]["background"] = {"visual": visual}
    ContentRequest.model_validate(body)


def test_focus_valor_desconhecido_422():
    body = copy.deepcopy(fixture("short_scenes"))
    body["scenes"][2]["background"] = {"visual": {"type": "image", "source": "assets/images/1.png", "focus": "top"}}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(body)


@pytest.mark.parametrize("vol", [1.5, -0.1])
def test_sfx_volume_fora_de_0_1_recusado(vol):
    d = fixture("short_scenes")
    d["settings"]["audio"] = {"sfx_volume": vol}
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(d)


def test_sfx_volume_valido_aceito():
    d = fixture("short_scenes")
    d["settings"]["audio"] = {"sfx_volume": 0.6}
    ContentRequest.model_validate(d)
