"""Códigos de saída: 2 (inválido), 3 (arquivo ausente), 5 (V2)."""

import json

import pytest

from conftest import FIXTURES, resolved_path


def load(name):
    with open(resolved_path(name)) as f:
        return json.load(f)


def write(tmp_path, data, name="r.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data))
    return p


@pytest.mark.parametrize("case", ["color_classic", "image_karaoke_element", "video_segments_zoom", "image_scene"])
def test_validate_ok(case, run_studio):
    code, res = run_studio("validate", "--input", resolved_path(case))
    assert code == 0 and res["ok"] is True
    assert res["kind"] == ("image" if case == "image_scene" else "video")


def test_validate_extra_field_is_2(tmp_path, run_studio):
    d = load("color_classic")
    d["scene"]["surprise"] = 1
    code, res = run_studio("validate", "--input", write(tmp_path, d))
    assert code == 2 and res["error"] == "invalid_input" and res["ok"] is False


def test_validate_bad_values_are_2(tmp_path, run_studio):
    d = load("color_classic")
    d["settings"]["subtitle"]["max_words"] = 13
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 2
    d = load("color_classic")
    d["settings"]["background"]["visual"] = {"type": "image"}  # sem key
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 2
    (tmp_path / "bad.json").write_text("{nao json")
    assert run_studio("validate", "--input", tmp_path / "bad.json")[0] == 2


def test_validate_kind_mismatch_is_2(run_studio):
    assert run_studio("validate", "--input", resolved_path("image_scene"), "--kind", "video")[0] == 2


def test_missing_file_is_3(tmp_path, run_studio):
    d = load("color_classic")
    d["settings"]["subtitle"]["font"]["key"] = "assets/fonts/Nope/X.ttf"
    code, res = run_studio("frame", "--input", write(tmp_path, d), "--storage-root", FIXTURES,
                           "--out", tmp_path / "o.png")
    assert code == 3 and res["error"] == "missing_file" and "Nope" in res["message"]


def test_key_outside_root_is_2(tmp_path, run_studio):
    d = load("color_classic")
    d["settings"]["subtitle"]["font"]["key"] = "../../etc/passwd"
    code, res = run_studio("frame", "--input", write(tmp_path, d), "--storage-root", FIXTURES,
                           "--out", tmp_path / "o.png")
    assert code == 2


def test_input_not_found_is_3(tmp_path, run_studio):
    assert run_studio("validate", "--input", tmp_path / "x.json")[0] == 3


def test_text_box_is_supported(tmp_path, run_studio):
    d = load("color_classic")
    d["scene"]["visual_elements"] = [{"type": "text_box", "text": "oi", "start": 0, "end": 1}]
    code, res = run_studio("validate", "--input", write(tmp_path, d))
    assert code == 0, res


@pytest.mark.parametrize("patch", ["filters", "animation", "transition", "motion"])
def test_v2_features_are_5(patch, tmp_path, run_studio):
    d = load("image_karaoke_element")
    if patch == "filters":
        d["scene"]["filters"] = ["nao_existe"]
    elif patch == "animation":
        d["scene"]["visual_elements"][0]["animation"] = {"in": "spin", "out": None, "duration_ms": 400}
    elif patch == "video_el":
        d["scene"]["visual_elements"][0]["type"] = "video"
    elif patch == "transition":
        d["settings"]["transitions"] = {"type": "zoom", "frames": 15, "out_frames": 15}
    else:
        d["scene"]["motion"] = {"type": "shake"}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 5


def test_v2_resolved_fields_accepted_then_5(tmp_path, run_studio):
    d = load("image_karaoke_element")
    d["settings"]["subtitle"]["shadow"] = {"color": "#000000", "opacity": 0.6, "blur": 6, "offset": [0, 4]}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 0  # V6: sombra suportada
    d = load("image_karaoke_element")
    d["scene"]["visual_elements"][0]["motion"] = {"type": "zoom_in", "intensity": 0.1}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 0  # V3: motion de elemento aceito
    d["scene"]["visual_elements"][0]["motion"] = {"type": "shake", "intensity": 0.1}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 5
    d = load("image_karaoke_element")
    d["scene"]["visual_elements"][0]["animation"] = {"in": None, "out": None, "duration_ms": 400}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 0


def test_animation_string_is_invalid(tmp_path, run_studio):
    d = load("image_karaoke_element")
    d["scene"]["visual_elements"][0]["animation"] = "fade_in"
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 2


def test_bad_args_json_error(run_studio, capsys):
    from studio.cli import main

    assert main(["frame", "--input", "x"]) == 2
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(out)["code"] == 2


def test_video_and_directory_elements_supported(tmp_path, run_studio):
    for case in ["el_video_opaque", "el_directory"]:
        assert run_studio("validate", "--input", resolved_path(case))[0] == 0


def test_v5_accepted_and_v4_fixtures_still_ok(run_studio):
    for case in ["transition_whip_left", "text_reveal_letter", "text_reveal_word", "highlight_wipe", "highlight_image"]:
        code, res = run_studio("validate", "--input", resolved_path(case))
        assert code == 0, (case, res)
    for case in ["counter_basic", "motion_all", "motion_bg"]:  # v4
        assert load(case)["version"] == 4
        assert run_studio("validate", "--input", resolved_path(case))[0] == 0


def test_camera_transition_in_intro_outro_is_5(tmp_path, run_studio):
    d = load("transition_whip_left")
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 0  # custom entre cenas: ok
    d["settings"]["transitions"]["intro"] = {"type": "whip_up", "frames": 8, "color": "black"}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 5
    d = load("transition_whip_left")
    d["settings"]["transitions"]["outro"] = {"type": "diagonal", "frames": 8, "color": "black"}
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 5
    d = load("transition_whip_left")
    d["settings"]["transitions"]["flash_frames"] = 3
    assert run_studio("validate", "--input", write(tmp_path, d))[0] == 2
