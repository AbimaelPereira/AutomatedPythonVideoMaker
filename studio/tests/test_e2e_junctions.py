"""E2E das emendas: 3 cenas, 2 emendas (dissolve e wipeleft), marca `default`.

render-scene (--junction-frames) + render-junction + concat v2 + render-audio (junctions) + mux.
"""

import json
import math
import shutil
import struct
import subprocess
import wave

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES
from test_audio import SR, base_scene, decode
from test_concat_mux import ff, pkt_size

pytestmark = pytest.mark.needs_ffmpeg

T = 15
DURS = [3000, 3000, 2000]  # N = 90, 90, 60
NS = [round(d * 30 / 1000) for d in DURS]
COLORS = ["#ff0000", "#00ff00", "#0000ff"]


def write_tone(path, seconds):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        n = int(SR * seconds)
        w.writeframes(b"".join(struct.pack("<h", int(20000 * math.sin(2 * math.pi * 1000 * i / SR)))
                               for i in range(n)))


def frame_rgb(mp4, idx, tmp):
    png = tmp / "fx.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vf", f"select=eq(n\\,{idx})",
                    "-frames:v", "1", str(png)], check=True)
    return np.asarray(Image.open(png).convert("RGB")).astype(float).mean(axis=(0, 1))


def test_e2e(tmp_path, run_studio):
    root = tmp_path / "storage"
    shutil.copytree(FIXTURES, root)
    (root / "contents/u1/scenes/02").mkdir(parents=True)
    write_tone(root / "contents/u1/scenes/02/narration.wav", 1.5)

    scenes = []
    for i, d in enumerate(DURS):
        s = base_scene(i + 1, d, words=[(100, 400)])
        r = s["resolved"]
        r["settings"]["background"]["visual"] = {"type": "color", "color": COLORS[i]}
        r["settings"]["subtitle"]["enabled"] = False
        r["settings"]["transitions"] = {"enabled": True, "type": "fade", "duration": 0.5,
                                        "in": i == 0, "out": i == 2}
        r["settings"]["junction"] = {"type": ["dissolve", "wipeleft", "fade"][i], "frames": T,
                                     "in_frames": T if i > 0 else 0, "out_frames": T if i < 2 else 0}
        if i == 1:
            r["scene"]["narration"]["audio_key"] = "contents/u1/scenes/02/narration.wav"
        scenes.append(s)

    outs = []
    for s in scenes:
        rp = tmp_path / f"r{s['position']}.json"
        rp.write_text(json.dumps(s["resolved"]))
        o = root / f"contents/u1/scenes/0{s['position']}/output.mp4"
        code, res = run_studio("render-scene", "--input", rp, "--storage-root", root, "--out", o,
                               "--junction-frames", T)
        assert code == 0, res
        outs.append(o)

    jkeys = []
    for k, jt in ((1, "dissolve"), (2, "wipeleft")):
        jp = tmp_path / f"j{k}.json"
        jp.write_text(json.dumps({"version": 1, "type": jt, "frames": T, "quality": "low",
                                  "a": {"position": k, "key": f"contents/u1/scenes/0{k}/output.mp4"},
                                  "b": {"position": k + 1, "key": f"contents/u1/scenes/0{k + 1}/output.mp4"}}))
        key = f"contents/u1/junctions/0{k}-0{k + 1}.mp4"
        code, res = run_studio("render-junction", "--input", jp, "--storage-root", root, "--out", root / key)
        assert code == 0 and res["probe"]["frames"] == T, res
        jkeys.append(key)

    cj = tmp_path / "c.json"
    cj.write_text(json.dumps({
        "version": 2,
        "scenes": [{"position": i + 1, "key": f"contents/u1/scenes/0{i + 1}/output.mp4",
                    "head_frames": T if i > 0 else 0, "tail_frames": T if i < 2 else 0} for i in range(3)],
        "junctions": [{"after_position": k + 1, "key": jkeys[k], "frames": T} for k in range(2)]}))
    video = tmp_path / "video.mp4"
    code, res = run_studio("concat", "--input", cj, "--storage-root", root, "--out", video)
    assert code == 0, res.get("message")
    total = sum(NS) - 2 * T
    assert res["probe"]["frames"] == total == 210
    assert int(ff(video)["streams"][0]["nb_read_frames"]) == total

    # miolo da cena 2 (quadro 90 do conteúdo) é verde; emenda 1 (quadros 75..89) mistura vermelho e verde
    assert frame_rgb(video, 20, tmp_path)[0] > 200                  # cena 1 vermelha (antes da emenda)
    mid = frame_rgb(video, 75 + 7, tmp_path)
    assert mid[0] > 40 and mid[1] > 40                              # dissolve: vermelho + verde
    assert frame_rgb(video, 120, tmp_path)[1] > 200                 # cena 2 verde
    assert frame_rgb(video, 205, tmp_path)[2] < 100                 # fim da cena 3: fade de saída

    tl = tmp_path / "tl.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, "junctions": [
        {"after_position": 1, "frames": T}, {"after_position": 2, "frames": T}], "scenes": scenes}))
    audio = tmp_path / "audio.m4a"
    code, res = run_studio("render-audio", "--input", tl, "--storage-root", root, "--out", audio)
    assert code == 0, res
    assert res["probe"]["frames"] == total
    x = decode(audio)
    onset = int(np.argmax(np.abs(x) > 0.05))
    assert abs(onset / SR - (NS[0] - T) / 30) <= 1 / 30 + 0.01, onset / SR  # começa em N1 - T = 75 quadros

    final = tmp_path / "out" / "output.mp4"
    code, res = run_studio("mux", "--video", video, "--audio", audio, "--out", final)
    assert code == 0, res.get("message")
    info = ff(final)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert int(kinds["video"]["nb_read_frames"]) == total
    assert abs(float(kinds["audio"]["duration"]) - float(kinds["video"]["duration"])) < 1 / 30 + 0.001
    assert pkt_size(final) == pkt_size(video)
