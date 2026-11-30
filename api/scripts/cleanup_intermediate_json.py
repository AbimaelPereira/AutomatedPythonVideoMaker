"""Apaga JSON intermediário legado de `storage/contents/**` (dry-run por padrão; `--apply` apaga).

Alvos: resolved.json, timestamps.json, timeline.json, concat.json, transitions/*.json, junctions/*.json.
Nunca toca `storage/assets/**`, `.meta`/`*.meta` nem mídia.
Uso: uv run python scripts/cleanup_intermediate_json.py [--storage DIR] [--apply]
"""

import argparse
import sys
from pathlib import Path

NAMES = {"resolved.json", "timestamps.json", "timeline.json", "concat.json"}
DIRS = {"transitions", "junctions"}


def find_targets(storage: Path) -> list[Path]:
    root = storage / "contents"
    if not root.is_dir():
        return []
    out = []
    for p in root.rglob("*.json"):
        if not p.is_file() or p.is_symlink() or p.name.endswith(".meta"):
            continue
        if p.name in NAMES or p.parent.name in DIRS:
            out.append(p)
    return sorted(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--storage", type=Path, default=Path(__file__).resolve().parents[2] / "storage")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="só lista (padrão)")
    g.add_argument("--apply", action="store_true", help="apaga de verdade")
    a = ap.parse_args(argv)
    targets = find_targets(a.storage)
    total = 0
    for p in targets:
        total += p.stat().st_size
        print(("apagado " if a.apply else "apagaria ") + str(p.relative_to(a.storage)))
        if a.apply:
            p.unlink()
    print(f"{'apagados' if a.apply else 'seriam apagados'}: {len(targets)} arquivos, {total} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
