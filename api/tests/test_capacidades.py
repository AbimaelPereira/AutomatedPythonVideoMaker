"""`docs/capacidades.md` é gerado: falha se estiver desatualizado em relação ao schema/catálogos."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "capacidades.md"
LLMS = ROOT / "llms.txt"
SCRIPT = ROOT / "api" / "scripts" / "gen_capacidades.py"


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location("gen_capacidades", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_render_is_deterministic(gen):
    assert gen.render() == gen.render()


def test_doc_matches_render(gen):
    assert DOC.exists(), "docs/capacidades.md desatualizado; rode: cd api && uv run python scripts/gen_capacidades.py"
    assert DOC.read_text(encoding="utf-8") == gen.render(), (
        "docs/capacidades.md desatualizado; rode: cd api && uv run python scripts/gen_capacidades.py"
    )


def test_doc_has_key_sections():
    text = DOC.read_text(encoding="utf-8")
    for heading in ("## ContentRequest", "## Output", "## Scene", "## Settings", "## Transitions", "## Motion",
                    "## VisualElement", "## Tts", "## Publish", "## Catálogos"):
        assert heading in text, heading


def test_llms_links_resolve():
    text = LLMS.read_text(encoding="utf-8")
    for target in ("docs/capacidades.md", ".claude/skills/videomaker-api/SKILL.md"):
        assert f"]({target})" in text, target
        assert (ROOT / target).exists(), target
    assert re.search(r"^## Para integrar$", text, re.M)
