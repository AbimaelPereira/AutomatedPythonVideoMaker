"""`--input -` (stdin) nos 6 subcomandos; stdin vazio/JSON inválido -> 2; timestamps_key opcional."""

import io
import json

import pytest

from conftest import FIXTURES, resolved_path
from studio.cli import main

pytestmark = pytest.mark.needs_ffmpeg

T = 12


def run_stdin(monkeypatch, capsys, payload, *argv):
    monkeypatch.setattr("sys.stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
    code = main([str(a) for a in argv])
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def load(name):
    with open(resolved_path(name)) as f:
        return json.load(f)


def test_fixture_without_timestamps_key():
    assert "timestamps_key" not in json.dumps(load("color_classic"))


def test_timestamps_key_accepted_and_ignored(monkeypatch, capsys):
    d = load("color_classic")
    d["scene"]["narration"]["timestamps_key"] = "contents/nao/existe.json"
    code, res = run_stdin(monkeypatch, capsys, d, "validate", "--input", "-")
    assert code == 0 and res["ok"], res


def test_validate_stdin(monkeypatch, capsys):
    code, res = run_stdin(monkeypatch, capsys, load("color_classic"), "validate", "--input", "-")
    assert code == 0 and res["kind"] == "video"


@pytest.mark.parametrize("payload", ["", "   \n", "{nao json"])
@pytest.mark.parametrize("cmd", ["validate", "frame", "render-scene", "render-transition", "render-audio", "concat"])
def test_stdin_empty_or_invalid_is_2(monkeypatch, capsys, tmp_path, cmd, payload):
    argv = [cmd, "--input", "-"]
    if cmd != "validate":
        argv += ["--storage-root", FIXTURES, "--out", tmp_path / "o.out"]
    code, res = run_stdin(monkeypatch, capsys, payload, *argv)
    assert code == 2 and res["error"] == "invalid_input", res


def test_frame_stdin(monkeypatch, capsys, tmp_path):
    out = tmp_path / "f.png"
    code, res = run_stdin(monkeypatch, capsys, load("color_classic"), "frame", "--input", "-",
                          "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and out.stat().st_size > 0, res


@pytest.fixture(scope="module")
def scenes(tmp_path_factory):
    d = tmp_path_factory.mktemp("stdin")
    outs = []
    for name in ("color_classic", "video_segments_zoom"):
        o = d / f"{name}.mp4"
        assert main(["render-scene", "--input", resolved_path(name), "--storage-root", FIXTURES,
                     "--out", str(o), "--transition-frames", str(T)]) == 0
        outs.append(o)
    return d, outs


def test_render_scene_stdin(monkeypatch, capsys, tmp_path):
    out = tmp_path / "s.mp4"
    code, res = run_stdin(monkeypatch, capsys, load("color_classic"), "render-scene", "--input", "-",
                          "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and out.stat().st_size > 0, res


def test_transition_concat_audio_stdin(monkeypatch, capsys, scenes, tmp_path):
    d, outs = scenes
    tr = tmp_path / "t.mp4"
    code, res = run_stdin(monkeypatch, capsys, {
        "version": 1, "type": "dissolve", "frames": T, "quality": "low",
        "a": {"position": 1, "key": outs[0].name}, "b": {"position": 2, "key": outs[1].name}},
        "render-transition", "--input", "-", "--storage-root", d, "--out", tr)
    assert code == 0 and res["probe"]["frames"] == T, res

    v = tmp_path / "v.mp4"
    code, res = run_stdin(monkeypatch, capsys, {
        "version": 1, "scenes": [{"position": i + 1, "key": o.name} for i, o in enumerate(outs)]},
        "concat", "--input", "-", "--storage-root", d, "--out", v)
    assert code == 0 and v.stat().st_size > 0, res

    a = tmp_path / "a.m4a"
    code, res = run_stdin(monkeypatch, capsys, {
        "version": 1, "fps": 30, "overlap_frames": 0,
        "scenes": [{"position": 1, "resolved": load("color_classic")}]},
        "render-audio", "--input", "-", "--storage-root", FIXTURES, "--out", a)
    assert code == 0 and a.stat().st_size > 0, res
