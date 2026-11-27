import json
import os
import shutil

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
GOLDEN = os.path.join(HERE, "golden")


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true", help="regrava tests/golden/*.png")


def pytest_collection_modifyitems(config, items):
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        skip = pytest.mark.skip(reason="ffmpeg/ffprobe ausentes no PATH")
        for it in items:
            if "needs_ffmpeg" in it.keywords:
                it.add_marker(skip)


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")


@pytest.fixture
def run_studio(capsys):
    """Executa a CLI em processo; devolve (código, json do stdout)."""
    from studio.cli import main

    def run(*argv):
        code = main([str(a) for a in argv])
        out = capsys.readouterr().out.strip().splitlines()
        return code, json.loads(out[-1])

    return run


def resolved_path(name: str) -> str:
    return os.path.join(FIXTURES, "resolved", name + ".json")
