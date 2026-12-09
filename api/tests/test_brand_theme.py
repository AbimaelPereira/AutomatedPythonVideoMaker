"""GET/PUT /brand/theme (contrato 2026-12-04-brand-theme). Só a marca `default`."""

import copy
import json
import struct
import zlib

import pytest

from app.brands.theme import BrandTheme, check_theme, contrast_ratio, token_scope
from app.core.config import settings
from tests.helpers import REAL_ASSETS, auth, default_brand

LOGOS = "assets/images/brands/default"
THEME = {  # igual ao seed da marca `default`
    "colors": {"bg": "#FAF9F5", "surface": "#E8E6DC", "fg": "#141413", "muted": "#55524C",
               "accent": "#D97757", "on_accent": "#141413"},
    "fonts": {"title": "assets/fonts/LibreBaskerville/LibreBaskerville-Bold.ttf",
              "body": "assets/fonts/Inter/Inter-600.ttf", "label": "assets/fonts/Inter/Inter-700.ttf"},
    "subtitle": {"font": "assets/fonts/Inter/Inter-600.ttf", "font_size": 58, "color": "#FFFFFF",
                 "highlight_color": "#D97757", "stroke_color": "#101010", "stroke_width": 4,
                 "style": "classic", "max_words": 3},
    "values": {"ease": "out_cubic", "ease_exit": "in_cubic", "ease_move": "in_out_cubic",
               "dur_fast": 0.35, "dur_normal": 0.5, "dur_slow": 0.8, "handle": "@canal"},
    "extras": [{"id": "brand_handle", "type": "text_box", "text": "{{theme.handle}}", "font": "{{fonts.label}}",
                "font_size": 34, "min_font_size": 30, "max_lines": 1, "max_height": 100,
                "color": "{{colors.muted}}", "padding": 12, "placement": {"anchor": ["center", 20]}}],
}
LOGO_SET = {"symbol": {"light": f"{LOGOS}/symbol_light.png", "dark": f"{LOGOS}/symbol_dark.png"},
            "full": {"light": f"{LOGOS}/full_light.png", "dark": f"{LOGOS}/full_dark.png"}}


def png(width: int, height: int, alpha: bool = True) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    color_type, channels = (6, 4) if alpha else (2, 3)
    raw = (b"\0" + b"\0" * width * channels) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Storage temporário: fontes reais (só leitura) e logos gerados aqui."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/fonts").symlink_to(REAL_ASSETS / "fonts")
    folder = tmp_path / LOGOS
    folder.mkdir(parents=True)
    for tone in ("light", "dark"):
        (folder / f"symbol_{tone}.png").write_bytes(png(1024, 1024))
        (folder / f"full_{tone}.png").write_bytes(png(2048, 512))
    (folder / "small.png").write_bytes(png(512, 512))
    (folder / "opaque.png").write_bytes(png(1024, 1024, alpha=False))
    (folder / "fake.png").write_bytes(b"nao sou png" * 10)
    other = tmp_path / "assets/images/other"
    other.mkdir()
    (other / "symbol.png").write_bytes(png(1024, 1024))
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path)
    return tmp_path


def theme(changes: dict | None = None) -> dict:
    """Cópia do tema base; caminho `a.b.0` altera `t["a"]["b"][0]`; valor `...` remove."""
    t = copy.deepcopy(THEME)
    for path, value in (changes or {}).items():
        *parents, last = [int(p) if p.isdigit() else p for p in path.split(".")]
        node = t
        for p in parents:
            node = node[p]
        if value is ...:
            del node[last]
        else:
            node[last] = value
    return t


def put(client, token, body):
    return client.put("/brand/theme", json=body, headers=auth(token))


def get(client, token):
    r = client.get("/brand/theme", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()["theme"]


def test_requires_token(client):
    assert client.get("/brand/theme").status_code == 401
    assert client.put("/brand/theme", json=THEME).status_code == 401


def test_get_null_theme(client, session, token):
    default_brand(session).theme = None
    session.flush()
    assert get(client, token) is None


def test_seed_theme_is_valid(client, token, storage):
    stored = get(client, token)
    assert check_theme(BrandTheme.model_validate(stored), "default") == []


def test_put_roundtrip_drops_id(client, token, storage):
    expected = theme({"values.handle": "@teste"})
    r = put(client, token, {"id": "default", **expected})
    assert r.status_code == 200, r.text
    assert r.json() == {"theme": expected}
    assert get(client, token) == expected  # tokens ficam sem resolver


def test_put_empty_extras_and_null_logos(client, token, storage):
    r = put(client, token, theme({"extras": [], "logos": None}))
    assert r.status_code == 200, r.text


def test_put_with_logos_and_logo_tokens(client, token, storage):
    extras = [
        {"type": "image", "source": "{{logos.symbol_dark}}", "placement": {"anchor": ["left", 0], "width": 100}},
        {"type": "icon", "name": "mdi:star", "color": "{{ colors.accent }}", "placement": {"anchor": ["right", 120]}},
        {"type": "html", "html": "<b>{{theme.handle}} {{logos.full_light}}</b>",
         "data": {"c": "{{colors.fg}}"}, "placement": {"anchor": ["center", 10]}},
    ]
    body = theme({"logos": LOGO_SET, "extras": extras})
    r = put(client, token, body)
    assert r.status_code == 200, r.text
    assert get(client, token) == body


def test_put_logos_without_full(client, token, storage):
    r = put(client, token, theme({"logos": {"symbol": LOGO_SET["symbol"]}}))
    assert r.status_code == 200, r.text


def _image(source: str) -> list[dict]:
    return [{"type": "image", "source": source, "placement": {"anchor": ["left", 0]}}]


def _symbol(light: str) -> dict:
    return {"symbol": {"light": light, "dark": f"{LOGOS}/symbol_dark.png"}}


INVALID = [
    ({"colors.bg": "#FFF"}, "colors.bg"),
    ({"colors.muted": "#55524CFF"}, "colors.muted"),
    ({"colors.fg": "#FAF9F5"}, "colors.fg"),
    ({"colors.on_accent": "#FFFFFF"}, "colors.on_accent"),
    ({"colors.surface": ...}, "colors.surface"),
    ({"colors.extra": "#000000"}, "colors.extra"),
    ({"values": ...}, "values"),
    ({"extras": ...}, "extras"),
    ({"unknown": 1}, "unknown"),
    ({"fonts.title": "assets/fonts/Nada/Nada.ttf"}, "fonts.title"),
    ({"fonts.body": "assets/fonts/Inter"}, "fonts.body"),
    ({"fonts.label": "assets/images/x.ttf"}, "fonts.label"),
    ({"fonts.label": "assets/fonts/" + "a" * 400}, "fonts.label"),
    ({"subtitle.font": "assets/fonts/Nada.ttf"}, "subtitle.font"),
    ({"subtitle.style": "outro"}, "subtitle.style"),
    ({"subtitle.font_size": 0}, "subtitle.font_size"),
    ({"subtitle.stroke_width": -1}, "subtitle.stroke_width"),
    ({"subtitle.max_words": 0}, "subtitle.max_words"),
    ({"subtitle.max_words": 13}, "subtitle.max_words"),
    ({"subtitle.color": "white"}, "subtitle.color"),
    ({"values.ease": "bounce"}, "values.ease"),
    ({"values.dur_fast": 0}, "values.dur_fast"),
    ({"values.handle": ""}, "values.handle"),
    ({"values.handle": "@" * 41}, "values.handle"),
    ({"extras.0.type": "counter"}, "extras.0.type"),
    ({"extras.0.placement.anchor": ["center", 500]}, "extras.0.placement.anchor.1"),
    ({"extras.0.placement.anchor": ["center", "top"]}, "extras.0.placement.anchor.1"),
    ({"extras.0.placement": ...}, "extras.0.placement.anchor.1"),
    ({"extras.0.max_height": 101}, "extras.0.max_height"),
    ({"extras.0.max_height": "5%"}, "extras.0.max_height"),
    ({"extras.0.text": "{{slot.x}}"}, "extras.0.text"),
    ({"extras.0.text": "oi {{theme.nada}}"}, "extras.0.text"),
    ({"extras.0.font_size": "grande"}, "extras.0.font_size"),
    ({"extras.0.bogus": 1}, "extras.0.bogus"),
    ({"extras": _image("{{logos.symbol_light}}")}, "extras.0.source"),
    ({"logos": {"symbol": LOGO_SET["symbol"]}, "extras": _image("{{logos.full_light}}")}, "extras.0.source"),
    ({"logos": {}}, "logos.symbol"),
    ({"logos": {"symbol": {"light": f"{LOGOS}/symbol_light.png"}}}, "logos.symbol.dark"),
    ({"logos": LOGO_SET | {"full": {"light": f"{LOGOS}/full_light.png"}}}, "logos.full.dark"),
    ({"logos": _symbol(f"{LOGOS}/nada.png")}, "logos.symbol.light"),
    ({"logos": _symbol(f"{LOGOS}/small.png")}, "logos.symbol.light"),
    ({"logos": _symbol(f"{LOGOS}/opaque.png")}, "logos.symbol.light"),
    ({"logos": _symbol(f"{LOGOS}/fake.png")}, "logos.symbol.light"),
    ({"logos": _symbol("assets/images/other/symbol.png")}, "logos.symbol.light"),
    ({"logos": _symbol(f"{LOGOS}/../../other/symbol.png")}, "logos.symbol.light"),
]


@pytest.mark.parametrize("changes,field", INVALID)
def test_put_invalid(client, session, token, storage, changes, field):
    before = copy.deepcopy(default_brand(session).theme)
    r = put(client, token, theme(changes))
    assert r.status_code == 422, r.text
    locs = [".".join(map(str, e["loc"])) for e in r.json()["detail"]]
    assert any(loc == f"body.{field}" for loc in locs), r.json()
    assert get(client, token) == before


@pytest.mark.parametrize("old,new", [
    ('"dur_fast": 0.35', '"dur_fast": NaN'),
    ('"font_size": 58', '"font_size": Infinity'),
    ('"bg": "#FAF9F5"', '"bg": NaN'),
    ('"id": "brand_handle"', '"id": "\\ud800"'),
    ('"handle": "@canal"', '"handle": "\\ud800"'),
    ('"id": "brand_handle"', '"\\ud800": 1, "id": "brand_handle"'),
])
def test_put_malformed_values_are_422(client, session, token, storage, old, new):
    before = copy.deepcopy(default_brand(session).theme)
    body = json.dumps(THEME)
    assert old in body
    r = client.put("/brand/theme", content=body.replace(old, new, 1),
                   headers=auth(token) | {"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert get(client, token) == before


def test_contrast_ratio():
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21)
    assert contrast_ratio("#777777", "#777777") == pytest.approx(1)


# ---------- papéis opcionais alert/warn e fonts.mono ----------


def test_optional_roles_absent_fall_back_to_accent_and_body():
    scope = token_scope(BrandTheme.model_validate(THEME))
    assert scope["colors"]["alert"] == THEME["colors"]["accent"]
    assert scope["colors"]["warn"] == THEME["colors"]["accent"]
    assert scope["fonts"]["mono"] == THEME["fonts"]["body"]


def test_optional_roles_present_are_used(storage):
    body = theme({"colors.alert": "#B00020", "colors.warn": "#8A4B00", "fonts.mono": THEME["fonts"]["label"]})
    parsed = BrandTheme.model_validate(body)
    assert check_theme(parsed, "default") == []
    scope = token_scope(parsed)
    assert scope["colors"]["alert"] == "#B00020"
    assert scope["colors"]["warn"] == "#8A4B00"
    assert scope["fonts"]["mono"] == THEME["fonts"]["label"]


def test_optional_roles_null_is_accepted():
    parsed = BrandTheme.model_validate(theme({"colors.alert": None, "fonts.mono": None}))
    assert token_scope(parsed)["colors"]["alert"] == THEME["colors"]["accent"]
    assert token_scope(parsed)["fonts"]["mono"] == THEME["fonts"]["body"]


@pytest.mark.parametrize("changes,field", [
    ({"colors.alert": "#777777"}, "colors.alert"),  # contraste baixo contra bg
    ({"colors.warn": "#E8E6DD"}, "colors.warn"),  # quase igual ao surface
    ({"colors.alert": "#FFF"}, "colors.alert"),  # formato inválido
    ({"fonts.mono": "assets/fonts/Nada/Nada.ttf"}, "fonts.mono"),  # arquivo inexistente
    ({"fonts.mono": "assets/images/x.ttf"}, "fonts.mono"),  # fora de assets/fonts/
])
def test_optional_roles_invalid(client, session, token, storage, changes, field):
    before = copy.deepcopy(default_brand(session).theme)
    r = put(client, token, theme(changes))
    assert r.status_code == 422, r.text
    locs = [".".join(map(str, e["loc"])) for e in r.json()["detail"]]
    assert any(loc == f"body.{field}" for loc in locs), r.json()
    assert get(client, token) == before


def test_optional_roles_roundtrip_keeps_absent(client, token, storage):
    r = put(client, token, theme({"colors.alert": "#B00020"}))
    assert r.status_code == 200, r.text
    stored = get(client, token)
    assert stored["colors"]["alert"] == "#B00020"
    assert "warn" not in stored["colors"] and "mono" not in stored["fonts"]
