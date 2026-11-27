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
        lambda d: d.update(preview=True),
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
