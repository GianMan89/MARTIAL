"""Create a source/data ZIP from an explicit allowlist, excluding keys and runs.

Run from the repository root:
    python scripts/package_release.py --output ../MARTIAL_v0.3.0.zip
This packs source inputs only. Study results are intentionally shared separately.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    files = ["README.md", "START_HERE.txt", "pyproject.toml", ".gitignore", "LICENSE", "NOTICE",
             "CITATION.cff", "requirements-tested.txt"]
    folders = ["src", "configs", "prompts", "data", "docs", "scripts", "tests", ".github"]
    selected = [root / name for name in files if (root / name).is_file()]
    for folder in folders:
        selected.extend(p for p in (root / folder).rglob("*") if p.is_file()
                        and "__pycache__" not in p.parts
                        and not any(part.endswith(".egg-info") for part in p.parts)
                        and not p.name.endswith((".pyc", ".tmp")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(selected):
            archive.write(path, "MARTIAL/" + path.relative_to(root).as_posix())
    print(f"Created {args.output.resolve()} ({len(selected)} files)")


if __name__ == "__main__":
    main()
