import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "cleanup_intermediate_json.py"
spec = importlib.util.spec_from_file_location("cleanup_intermediate_json", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

DELETE = ["contents/u/scenes/01/resolved.json", "contents/u/scenes/01/timestamps.json", "contents/u/timeline.json",
          "contents/u/concat.json", "contents/u/transitions/01-02.json", "contents/u/junctions/a.json"]
KEEP = ["assets/x/resolved.json", "assets/a/b.json", "assets/a/b.mp4.meta", "assets/.meta", "contents/u/output.mp4",
        "contents/u/transitions/01-02.mp4", "contents/u/scenes/01/narration.mp3", "contents/u/scenes/01/x.json.meta"]


def _mk(tmp_path):
    for k in DELETE + KEEP:
        p = tmp_path / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")


def test_dry_run_nao_apaga(tmp_path, capsys):
    _mk(tmp_path)
    assert mod.main(["--storage", str(tmp_path)]) == 0
    assert all((tmp_path / k).exists() for k in DELETE + KEEP)
    assert "seriam apagados: 6" in capsys.readouterr().out


def test_apply_so_contents(tmp_path):
    _mk(tmp_path)
    mod.main(["--storage", str(tmp_path), "--apply"])
    assert not any((tmp_path / k).exists() for k in DELETE)
    assert all((tmp_path / k).exists() for k in KEEP)
