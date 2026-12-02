"""`fx/camera.plan`: parâmetros por quadro das transições de câmera (Python puro, sem ffmpeg)."""

import pytest

from studio.errors import InvalidInput
from studio.fx import camera

W, H, T = 360, 640, 12
TYPES = camera.CATALOG
WHIPS = [t for t in TYPES if t.startswith("whip_")]


@pytest.mark.parametrize("ttype", TYPES)
@pytest.mark.parametrize("flash", [0, 1, 2])
def test_plan_size_and_flash(ttype, flash):
    p = camera.plan(ttype, T, 30, W, H, flash)
    assert len(p) == T and [f.i for f in p] == list(range(T))
    fl = [f.i for f in p if f.flash]
    assert len(fl) == flash
    if flash == 1:
        assert fl == [5]  # centro da sobreposição (quadros 5 e 6 para T=12)
    if flash == 2:
        assert fl == [5, 6]
    assert all(f.a is None and f.b is None for f in p if f.flash)
    assert all(f.a is not None or f.b is not None for f in p if not f.flash)


@pytest.mark.parametrize("ttype", WHIPS)
def test_whip_motion(ttype):
    p = camera.plan(ttype, T, 30, W, H, 0)
    ax = "dx" if ttype in ("whip_left", "whip_right") else "dy"
    size = W if ax == "dx" else H
    a = [abs(f.a[ax]) for f in p if f.a is not None]
    assert len(a) == 7 and a == sorted(a) and len(set(a)) == len(a)
    assert a[-1] == pytest.approx(size)
    b = [f for f in p if f.b is not None]
    assert len(b) == 7
    bb = [abs(f.b[ax]) for f in b]
    assert bb == sorted(bb, reverse=True) and bb[-1] == 0 and b[-1].b["blur"] == 0
    # B entra do lado oposto ao da saída de A
    sa = p[3].a[ax]
    assert sa * b[0].b[ax] < 0
    assert all(f.a["angle"] == (0 if ax == "dx" else 90) for f in p if f.a)


def test_zoom_and_diagonal_curves():
    p = camera.plan("zoom_in_through", T, 30, W, H, 0)
    sc = [f.a["scale"] for f in p if f.a]
    assert sc == sorted(sc) and sc[-1] == pytest.approx(2.0)
    b = [f.b for f in p if f.b]
    assert b[0]["alpha"] < b[1]["alpha"] < b[2]["alpha"] == 1 and b[-1]["scale"] == pytest.approx(1.0)
    assert b[-1]["blur"] == 0
    p = camera.plan("zoom_out", T, 30, W, H, 0)
    assert [f.a["scale"] for f in p if f.a][-1] == pytest.approx(0.78)
    assert [f.a["alpha"] for f in p if f.a][-3:] == pytest.approx([2 / 3, 1 / 3, 0])
    assert all(f.b is not None for f in p)
    p = camera.plan("diagonal", T, 30, W, H, 0)
    a = [f.a for f in p if f.a]
    assert a[-1]["dx"] == pytest.approx(0.8 * W) and a[-1]["dy"] == pytest.approx(-0.8 * H)
    assert a[-1]["rot"] == pytest.approx(4) and a[-1]["scale"] == pytest.approx(1.1)
    b = [f.b for f in p if f.b]
    assert b[-1]["dx"] == 0 and b[-1]["rot"] == 0 and b[-1]["scale"] == pytest.approx(1.0)


@pytest.mark.parametrize("T_,F", [(3, 0), (4, 2), (5, 2), (6, 3)])
def test_invalid(T_, F):
    with pytest.raises(InvalidInput):
        camera.plan("whip_left", T_, 30, W, H, F)


def test_small_T_ok():
    assert len(camera.plan("diagonal", 4, 30, W, H, 1)) == 4


@pytest.mark.parametrize("flash", [0, 1])
def test_zoom_out_last_frame_only_b(flash):
    p = camera.plan("zoom_out", T, 30, W, H, flash)
    last = p[-1]
    assert last.a is None and not last.flash
    assert last.b["scale"] == 1.0 and last.b["alpha"] == 1.0
    E, _ = camera.split_frames(T)
    assert all(f.a is None or f.a["alpha"] > 0 for f in p[:E - 1])
    assert all(f.a is None or f.a["alpha"] == 0 for f in p[E - 1:])  # a partir de E-1: sem A
    # grafo: nenhuma camada de A com alpha 0 (nenhum trim de A depois do quadro E-2)
    g = ";".join(camera.chains(p, "a", "b", "j", W, H, 30, "zoom_out"))
    assert all(f"[as{i}]trim" not in g for i in range(E - 1, T))


@pytest.mark.parametrize("ttype", WHIPS + ["diagonal"])
def test_no_black_base(ttype):
    p = camera.plan(ttype, T, 30, W, H, 0)
    g = ";".join(camera.chains(p, "a", "b", "j", W, H, 30, ttype))
    assert "color=c=black" not in g  # base sempre B (ou A se B ainda não entrou)
    assert g.count("[bk") >= T  # uma base por quadro
