"""`studio render-audio`: duração, ducking, determinismo, SFX, troca de música."""

import copy
import hashlib
import json
import subprocess

import numpy as np
import pytest

from conftest import FIXTURES, resolved_path

pytestmark = pytest.mark.needs_ffmpeg

SR = 48000


def base_scene(pos, dur_ms, words=(), music=None, ducking=None, sfx=(), xfade=500, narration=True):
    r = json.load(open(resolved_path("color_classic")))
    sc = r["scene"]
    sc["position"] = pos
    sc["duration_ms"] = dur_ms
    sc["sfx"] = list(sfx)
    if narration:
        sc["narration"]["words"] = [{"word": "x", "start_ms": a, "end_ms": b} for a, b in words]
    else:
        sc["narration"] = None
    if music:
        r["settings"]["background"]["audio"] = music
    r["settings"]["audio"] = {"ducking": ducking or {"enabled": False}, "music_crossfade_ms": xfade}
    return {"position": pos, "resolved": r}


def music(key="a", **kw):
    return {"key": f"assets/music/{key}.wav", "volume": 1.0, "scope": "content", "group": "content", **kw}


def render(tmp_path, run_studio, scenes, name="o"):
    tl = tmp_path / f"{name}.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, "overlap_frames": 0, "scenes": scenes}))
    out = tmp_path / f"{name}.m4a"
    code, res = run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", out)
    assert code == 0 and res["ok"], res
    return out, res


def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768


def rms_db(x, a, b):
    seg = x[int(a * SR):int(b * SR)]
    return 20 * np.log10(np.sqrt(np.mean(seg**2)) + 1e-9)


WORDS = [(1500, 1800), (1900, 2200), (2300, 2500)]
DUCK = {"enabled": True, "amount_db": 12, "attack_ms": 150, "release_ms": 400, "merge_gap_ms": 300}


def test_duration_is_sum_of_frames(tmp_path, run_studio):
    scenes = [base_scene(1, 3010, music=music()), base_scene(2, 2000, music=music()),
              base_scene(3, 1234, narration=False)]
    out, res = render(tmp_path, run_studio, scenes)
    frames = round(3010 * 30 / 1000) + 60 + round(1234 * 30 / 1000)
    assert res["probe"]["frames"] == frames
    assert abs(res["probe"]["duration_ms"] - frames * 1000 / 30) <= 1024 * 1000 / SR + 1
    assert res["probe"]["codec"] == "aac" and res["probe"]["sample_rate"] == 48000
    assert res["probe"]["channels"] == 2


def test_ducking_lowers_music_in_speech_window(tmp_path, run_studio):
    on, _ = render(tmp_path, run_studio, [base_scene(1, 4000, WORDS, music=music(), ducking=DUCK)], "on")
    off, _ = render(tmp_path, run_studio, [base_scene(1, 4000, WORDS, music=music())], "off")
    x_on, x_off = decode(on), decode(off)
    drop_on = rms_db(x_on, 0.4, 1.0) - rms_db(x_on, 1.7, 2.4)
    drop_off = rms_db(x_off, 0.4, 1.0) - rms_db(x_off, 1.7, 2.4)
    assert drop_on > 9, drop_on        # ~12 dB pedidos
    assert abs(drop_off) < 1, drop_off
    assert abs(rms_db(x_on, 3.2, 3.9) - rms_db(x_on, 0.4, 1.0)) < 1.5  # voltou após o release


def test_deterministic_pcm(tmp_path, run_studio):
    sc = [base_scene(1, 4000, WORDS, music=music(), ducking=DUCK,
                     sfx=[{"key": "assets/sfx/hit.wav", "volume": 0.5, "start_ms": 500, "anchor": "ms"}])]
    h = []
    for n in ("a", "b"):
        out, _ = render(tmp_path, run_studio, copy.deepcopy(sc), n)
        h.append(hashlib.sha256(decode(out).tobytes()).hexdigest())
    assert h[0] == h[1]


def test_sfx_at_right_instant(tmp_path, run_studio):
    sfx = [{"key": "assets/sfx/hit.wav", "volume": 1.0, "start_ms": 1200, "anchor": "ms"}]
    out, _ = render(tmp_path, run_studio, [base_scene(1, 3000, sfx=sfx)])
    x = decode(out)
    assert rms_db(x, 0.1, 1.1) < -60
    assert rms_db(x, 1.25, 1.45) > -40
    assert rms_db(x, 1.6, 2.9) < -60
    # segunda cena: start_ms é relativo ao início da cena (3000 ms)
    out2, _ = render(tmp_path, run_studio, [base_scene(1, 3000), base_scene(2, 3000, sfx=sfx)], "two")
    y = decode(out2)
    assert rms_db(y, 3.0, 4.1) < -60 and rms_db(y, 4.25, 4.45) > -40
    # além do fim do conteúdo: descartado
    late = [{**sfx[0], "start_ms": 9000}]
    out3, _ = render(tmp_path, run_studio, [base_scene(1, 3000, sfx=late)], "late")
    assert rms_db(decode(out3), 0, 2.9) < -60


def test_music_change_crossfades_and_playlist(tmp_path, run_studio):
    scenes = [base_scene(1, 3000, music=music("a", group="c1")), base_scene(2, 3000, music=music("b", group="c2"))]
    out, _ = render(tmp_path, run_studio, scenes)
    x = decode(out)
    assert abs(rms_db(x, 1.0, 2.0) - rms_db(x, 4.0, 5.0)) < 1.5   # nível estável nos dois lados
    assert rms_db(x, 2.8, 3.2) > rms_db(x, 1.0, 2.0) - 4            # sem buraco na troca
    pl = music("a", group="c1", strategy="playlist", tracks=["assets/music/a.wav", "assets/music/b.wav"])
    out2, _ = render(tmp_path, run_studio, [base_scene(1, 6000, music=pl)], "pl")  # > 4 s: usa a 2a faixa
    assert rms_db(decode(out2), 4.5, 5.8) > -40


def test_errors(tmp_path, run_studio):
    bad = base_scene(1, 3000, music={**music(), "key": "assets/music/nope.wav"})
    tl = tmp_path / "t.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, "overlap_frames": 0, "scenes": [bad]}))
    code, _ = run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", tmp_path / "x.m4a")
    assert code == 3
    tl.write_text(json.dumps({"version": 1, "fps": 24, "overlap_frames": 0, "scenes": [base_scene(1, 3000)]}))
    code, _ = run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", tmp_path / "x.m4a")
    assert code == 2


def render_tl(tmp_path, run_studio, extra, scenes, name="j"):
    tl = tmp_path / f"{name}.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, **extra, "scenes": scenes}))
    out = tmp_path / f"{name}.m4a"
    code, res = run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", out)
    return code, res, out


def test_transitions_overlap_per_pair(tmp_path, run_studio):
    scenes = [base_scene(1, 3000, music=music()), base_scene(2, 3000, music=music()), base_scene(3, 2000)]
    code, res, _ = render_tl(tmp_path, run_studio,
                             {"transitions": [{"after_position": 1, "frames": 15}]}, scenes)
    assert code == 0, res
    assert res["probe"]["frames"] == 90 + 90 + 60 - 15  # só o par 1-2 sobrepõe
    code, res, _ = render_tl(tmp_path, run_studio,
                             {"transitions": [{"after_position": 1, "frames": 15},
                                            {"after_position": 2, "frames": 12}]}, scenes, "j2")
    assert res["probe"]["frames"] == 240 - 27


def test_transitions_slots_unit():
    from studio.timeline import build_slots, parse_timeline
    scenes = [base_scene(i, d) for i, d in ((1, 3000), (2, 3000), (3, 2000))]
    tl = parse_timeline({"version": 1, "fps": 30, "transitions": [{"after_position": 1, "frames": 15},
                                                                 {"after_position": 2, "frames": 0}],
                         "scenes": scenes})
    sl = build_slots(tl)
    assert [s.start_frame for s in sl] == [0, 75, 165]
    assert [s.slot_frames for s in sl] == [75, 90, 60]


def test_transitions_and_overlap_exclusive(tmp_path, run_studio):
    code, _, _ = render_tl(tmp_path, run_studio,
                           {"overlap_frames": 3, "transitions": [{"after_position": 1, "frames": 15}]},
                           [base_scene(1, 3000), base_scene(2, 3000)])
    assert code == 2


def test_ducking_follows_overlapped_start(tmp_path, run_studio):
    duck = {**DUCK, "attack_ms": 50, "release_ms": 100}
    scenes = [base_scene(1, 3000, music=music(), ducking=duck),
              base_scene(2, 3000, [(600, 1400)], music=music(), ducking=duck)]
    code, res, out = render_tl(tmp_path, run_studio, {"transitions": [{"after_position": 1, "frames": 15}]},
                               scenes)
    assert code == 0, res
    x = decode(out)
    # cena 2 começa em 2.5 s (3 s - 0.5 s); fala em 3.1-3.9 s
    assert rms_db(x, 1.0, 2.0) - rms_db(x, 3.3, 3.8) > 9
    assert abs(rms_db(x, 1.0, 2.0) - rms_db(x, 4.4, 5.3)) < 1.5


@pytest.mark.parametrize("anchor", ["motion", "counter"])
def test_sfx_anchor_motion_counter(anchor, tmp_path, run_studio):
    sfx = [{"key": "assets/sfx/hit.wav", "volume": 1.0, "start_ms": 1200, "anchor": anchor}]
    out, _ = render(tmp_path, run_studio, [base_scene(1, 3000, sfx=sfx)])
    x = decode(out)
    assert rms_db(x, 0.1, 1.1) < -60
    assert rms_db(x, 1.25, 1.45) > -40
