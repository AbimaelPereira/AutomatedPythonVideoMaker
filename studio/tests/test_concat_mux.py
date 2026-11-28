"""`studio concat` + `studio mux`: ponta a ponta com render-scene + render-audio."""

import copy
import json
import subprocess

import pytest

from conftest import FIXTURES
from test_audio import base_scene, music

pytestmark = pytest.mark.needs_ffmpeg

DURS = [2000, 3000, 1500]  # N = 60, 90, 45 quadros


def ff(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                        "-count_frames", str(path)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def render_scenes(tmp_path, run_studio, scenes):
    outs = []
    for s in scenes:
        rp = tmp_path / f"r{s['position']}.json"
        rp.write_text(json.dumps(s["resolved"]))
        o = tmp_path / f"s{s['position']}.mp4"
        code, res = run_studio("render-scene", "--input", rp, "--storage-root", FIXTURES, "--out", o)
        assert code == 0, res
        outs.append(o)
    return outs


def concat_json(tmp_path, outs):
    p = tmp_path / "concat.json"
    p.write_text(json.dumps({"version": 1, "overlap_frames": 0, "scenes": [
        {"position": i + 1, "key": o.name} for i, o in enumerate(outs)]}))
    return p


def pkt_size(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=size",
                          "-of", "csv=p=0", str(p)], capture_output=True, text=True, check=True).stdout
    return sum(int(x) for x in out.split())


def test_end_to_end(tmp_path, run_studio):
    scenes = [base_scene(i + 1, d, words=[(300, 600), (700, 1000)], music=music()) for i, d in enumerate(DURS)]
    outs = render_scenes(tmp_path, run_studio, scenes)
    video = tmp_path / "video.mp4"
    code, res = run_studio("concat", "--input", concat_json(tmp_path, outs), "--storage-root", tmp_path,
                           "--out", video)
    assert code == 0 and res["ok"], res
    n_total = sum(round(d * 30 / 1000) for d in DURS)
    assert res["probe"]["frames"] == n_total
    # sem reencode: o concat só repete parâmetros (SPS/PPS) em cada cena; tolerância de 3%
    assert abs(pkt_size(video) - sum(pkt_size(o) for o in outs)) < 0.03 * pkt_size(video)

    tl = tmp_path / "tl.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, "overlap_frames": 0, "scenes": scenes}))
    audio = tmp_path / "audio.m4a"
    code, res = run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", audio)
    assert code == 0, res

    final = tmp_path / "out" / "output.mp4"
    code, res = run_studio("mux", "--video", video, "--audio", audio, "--out", final)
    assert code == 0 and res["ok"], res
    info = ff(final)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert kinds["video"]["codec_name"] == "h264" and kinds["audio"]["codec_name"] == "aac"
    assert int(kinds["video"]["nb_read_frames"]) == n_total
    assert abs(float(info["format"]["duration"]) - sum(DURS) / 1000) < 0.1
    assert abs(float(kinds["audio"]["duration"]) - float(kinds["video"]["duration"])) < 1 / 30 + 0.001
    assert pkt_size(final) == pkt_size(video)  # mux copia vídeo
    assert not (tmp_path / "out" / "output.mp4.tmp").exists()


def test_concat_incompatible(tmp_path, run_studio):
    a = base_scene(1, 1000, words=[(100, 300)])
    b = copy.deepcopy(a)
    b["position"] = 2
    b["resolved"]["scene"]["position"] = 2
    b["resolved"]["output"].update(width=180, height=320)
    outs = render_scenes(tmp_path, run_studio, [a, b])
    code, res = run_studio("concat", "--input", concat_json(tmp_path, outs), "--storage-root", tmp_path,
                           "--out", tmp_path / "v.mp4")
    assert code == 2 and res["error"] == "invalid_input"
    assert not (tmp_path / "v.mp4").exists()


def test_concat_errors(tmp_path, run_studio):
    cj = tmp_path / "c.json"
    cj.write_text(json.dumps({"version": 1, "overlap_frames": 3, "scenes": [{"position": 1, "key": "a.mp4"}]}))
    assert run_studio("concat", "--input", cj, "--storage-root", tmp_path, "--out", tmp_path / "v.mp4")[0] == 5
    cj.write_text(json.dumps({"version": 1, "scenes": [{"position": 1, "key": "nao.mp4"}]}))
    assert run_studio("concat", "--input", cj, "--storage-root", tmp_path, "--out", tmp_path / "v.mp4")[0] == 3


def test_concat_v2_validation(tmp_path, run_studio):
    cj = tmp_path / "c.json"
    sc = [{"position": 1, "key": "a.mp4", "head_frames": 0, "tail_frames": 15},
          {"position": 2, "key": "b.mp4", "head_frames": 10, "tail_frames": 0}]
    jn = [{"after_position": 1, "key": "j.mp4", "frames": 15}]
    for name in ("a", "b", "j"):
        (tmp_path / f"{name}.mp4").write_bytes(b"x")
    cj.write_text(json.dumps({"version": 2, "scenes": sc, "junctions": jn}))  # head 10 != 15
    assert run_studio("concat", "--input", cj, "--storage-root", tmp_path, "--out", tmp_path / "v.mp4")[0] == 2
    cj.write_text(json.dumps({"version": 1, "scenes": sc, "junctions": jn}))  # v1 sem emendas
    assert run_studio("concat", "--input", cj, "--storage-root", tmp_path, "--out", tmp_path / "v.mp4")[0] == 2


def test_concat_v2_needs_keyframes(tmp_path, run_studio):
    scenes = [base_scene(i + 1, 3000, words=[(100, 300)]) for i in range(2)]
    outs = render_scenes(tmp_path, run_studio, scenes)  # sem --junction-frames: sem keyframe em N-T
    jp = tmp_path / "j.json"
    jp.write_text(json.dumps({"version": 1, "type": "fade", "frames": 15, "quality": "low",
                              "a": {"position": 1, "key": outs[0].name}, "b": {"position": 2, "key": outs[1].name}}))
    assert run_studio("render-junction", "--input", jp, "--storage-root", tmp_path,
                      "--out", tmp_path / "j.mp4")[0] == 0
    cj = tmp_path / "c.json"
    cj.write_text(json.dumps({"version": 2, "scenes": [
        {"position": 1, "key": outs[0].name, "tail_frames": 15},
        {"position": 2, "key": outs[1].name, "head_frames": 15}],
        "junctions": [{"after_position": 1, "key": "j.mp4", "frames": 15}]}))
    code, res = run_studio("concat", "--input", cj, "--storage-root", tmp_path, "--out", tmp_path / "v.mp4")
    assert code == 2 and "keyframe" in res["message"]


def test_mux_duration_mismatch(tmp_path, run_studio):
    a = base_scene(1, 2000, words=[(100, 300)])
    outs = render_scenes(tmp_path, run_studio, [a])
    long = base_scene(1, 3000, words=[(100, 300)])
    tl = tmp_path / "tl.json"
    tl.write_text(json.dumps({"version": 1, "fps": 30, "overlap_frames": 0, "scenes": [long]}))
    audio = tmp_path / "a.m4a"
    assert run_studio("render-audio", "--input", tl, "--storage-root", FIXTURES, "--out", audio)[0] == 0
    code, res = run_studio("mux", "--video", outs[0], "--audio", audio, "--out", tmp_path / "f.mp4")
    assert code == 4 and res["error"] == "ffmpeg_failed"
    assert not (tmp_path / "f.mp4").exists()


# --- regressão: durações não redondas (dts do keyframe com dízima ...6667) ---

def _gen_clip(path, n, keys, fps=30):
    """mp4 sintético h264 (com B-frames) de n quadros, keyframes forçados nos índices `keys`."""
    expr = "+".join(f"eq(n,{k})" for k in keys)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=160x90:r={fps}",
                    "-frames:v", str(n), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "2",
                    "-force_key_frames", f"expr:{expr}", "-movflags", "+faststart", str(path)], check=True)


def _synthetic(tmp_path, ns, t):
    root = tmp_path / "storage"
    root.mkdir()
    scenes, junctions = [], []
    for i, n in enumerate(ns):
        keys = [0] + ([t] if i > 0 else []) + ([n - t] if i < len(ns) - 1 else [])
        _gen_clip(root / f"s{i + 1}.mp4", n, keys)
        scenes.append({"position": i + 1, "key": f"s{i + 1}.mp4",
                       "head_frames": t if i > 0 else 0, "tail_frames": t if i < len(ns) - 1 else 0})
        if i < len(ns) - 1:
            _gen_clip(root / f"j{i + 1}.mp4", t, [0])
            junctions.append({"after_position": i + 1, "key": f"j{i + 1}.mp4", "frames": t})
    return root, {"version": 2, "scenes": scenes, "junctions": junctions}


def test_concat_non_round_durations(tmp_path):
    from studio.concat import concat_scenes

    ns, t = [135, 127, 132, 88], 15
    root, data = _synthetic(tmp_path, ns, t)
    work = tmp_path / "work"
    work.mkdir()
    res = concat_scenes(data, str(root), str(tmp_path / "v.mp4"), str(work), "ffmpeg", "ffprobe")
    assert res["probe"]["frames"] == sum(ns) - 3 * t == 437
    assert int(ff(tmp_path / "v.mp4")["streams"][0]["nb_read_frames"]) == 437


def test_concat_outpoint_between_packets(tmp_path):
    from studio.concat import concat_scenes

    def dts(p, idx):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "packet=dts_time", "-of", "csv=p=0", p], capture_output=True, text=True, check=True)
        return float(r.stdout.split()[idx])

    ns, t = [135, 127, 132, 88], 15
    root, data = _synthetic(tmp_path, ns, t)
    work = tmp_path / "work"
    work.mkdir()
    concat_scenes(data, str(root), str(tmp_path / "v.mp4"), str(work), "ffmpeg", "ffprobe")
    lines = (work / "concat.txt").read_text().splitlines()
    outs = [float(ln.split()[1]) for ln in lines if ln.startswith("outpoint")]
    assert len(outs) == 3
    for i, o in enumerate(outs):
        p = str(root / f"s{i + 1}.mp4")
        k = ns[i] - t
        assert dts(p, k - 1) < o < dts(p, k)


def test_concat_real_content_01M8FG2KF8ZG601QV5Q73C5DW1(tmp_path):
    import os

    from studio.concat import concat_scenes

    root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "storage"))
    cj = os.path.join(root, "contents/01M8FG2KF8ZG601QV5Q73C5DW1/concat.json")
    if not os.path.isfile(cj):
        pytest.skip("storage do conteúdo real ausente")
    work = tmp_path / "work"
    work.mkdir()
    res = concat_scenes(json.load(open(cj)), root, str(tmp_path / "v.mp4"), str(work), "ffmpeg", "ffprobe")
    assert res["probe"]["frames"] == 437
