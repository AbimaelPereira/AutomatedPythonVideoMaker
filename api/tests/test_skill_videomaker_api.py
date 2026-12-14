"""Os exemplos JSON de `.claude/skills/videomaker-api/SKILL.md` têm de validar contra `ContentRequest`."""

import json
import re
from pathlib import Path

import pytest

from app.contents.schemas import ContentRequest

SKILL = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "videomaker-api" / "SKILL.md"
BLOCK = re.compile(r"```json\n(.*?)```", re.S)


def _examples() -> list[dict]:
    return [json.loads(b) for b in BLOCK.findall(SKILL.read_text(encoding="utf-8"))]


def test_skill_has_three_examples():
    assert len(_examples()) == 3


@pytest.mark.parametrize("idx", [0, 1, 2])
def test_example_validates(idx):
    ContentRequest.model_validate(_examples()[idx])


def test_example_kinds():
    ex = _examples()
    assert ex[1]["type"] == "image"
    assert ex[2]["preview"] == "approve"
    assert "publish" in ex[2]


def test_example_rejects_extra_field():
    data = _examples()[0]
    data["campo_inexistente"] = 1
    with pytest.raises(ValueError):
        ContentRequest.model_validate(data)


def test_frontmatter():
    text = SKILL.read_text(encoding="utf-8")
    assert text.startswith("---\nname: videomaker-api\n")
    assert re.search(r"^description: .+", text, re.M)
