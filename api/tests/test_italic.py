"""Campo `italic` na legenda e nos elementos de texto (contrato 2026-12-22-italico.md). Marca `default`."""

import pytest
from pydantic import ValidationError

from app.contents.defaults import SUBTITLE
from app.contents.resolved import ResolvedVideoScene
from app.contents.schemas import ContentRequest
from tests.test_motion import _body, _scene_with
from tests.test_prepare import _run


def _body_italic(els, subtitle=None):
    b = _body(_scene_with(els, narration=True))
    if subtitle is not None:
        b["settings"]["subtitle"] = subtitle
    return b


def _els(client, session, token, els, subtitle=None):
    _, rows = _run(client, session, token, _body_italic(els, subtitle))
    r = rows[0].resolved
    ResolvedVideoScene.model_validate(r)
    return r["settings"]["subtitle"], r["scene"]["visual_elements"]


def _tb(**kw):
    return {"type": "text_box", "text": "Texto", **kw}


def test_default_subtitle_italic_false():
    assert SUBTITLE["italic"] is False


def test_schema_aceita_italic_em_todos_os_tipos():
    ContentRequest.model_validate(_body_italic([
        _tb(italic=True),
        {"type": "text_reveal", "text": "Dois palavras", "italic": False},
        {"type": "highlight", "color": "#FFE600", "text": "X", "font": "assets/fonts/Inter/Inter-700.ttf",
         "font_size": 40, "italic": True},
        {"type": "counter", "from": 1, "to": 9, "duration": 1, "italic": True},
    ], subtitle={"italic": True}))


@pytest.mark.parametrize("el", [
    {"type": "progress_bar", "from": 0, "to": 1, "italic": True},
    _tb(italic="sim"),
])
def test_italic_invalido_ou_em_tipo_sem_texto_422(el):
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body_italic([el]))


def test_subtitle_italic_nao_bool_422():
    with pytest.raises(ValidationError):
        ContentRequest.model_validate(_body_italic([], subtitle={"italic": "sim"}))


def test_prepare_default_false_e_herança(client, session, token, cstorage):
    sub, els = _els(client, session, token, [_tb()])
    assert sub["italic"] is False
    assert els[0]["italic"] is False


def test_prepare_herda_legenda_true(client, session, token, cstorage):
    sub, els = _els(client, session, token, [_tb(), {"type": "text_reveal", "text": "A B"}],
                    subtitle={"italic": True})
    assert sub["italic"] is True
    assert all(e["italic"] is True for e in els)


def test_prepare_override_false_explicito_vence_legenda(client, session, token, cstorage):
    sub, els = _els(client, session, token, [_tb(italic=False), _tb()], subtitle={"italic": True})
    assert els[0]["italic"] is False  # `false` explícito não some na herança
    assert els[1]["italic"] is True


def test_prepare_override_true_com_legenda_false(client, session, token, cstorage):
    sub, els = _els(client, session, token, [_tb(italic=True)], subtitle={"italic": False})
    assert sub["italic"] is False
    assert els[0]["italic"] is True


def test_prepare_counter_e_highlight_com_texto(client, session, token, cstorage):
    _, els = _els(client, session, token, [
        {"type": "counter", "from": 1, "to": 9, "duration": 1},
        {"type": "highlight", "color": "#FFE600", "text": "X"},
        {"type": "highlight", "color": "#FFE600"},
    ], subtitle={"italic": True})
    counter, hl_text, hl_bare = els
    assert counter["italic"] is True
    assert hl_text["italic"] is True
    assert not hl_bare.get("italic")  # sem `text` não há texto itálico
