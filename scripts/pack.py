# SPDX-License-Identifier: Apache-2.0
"""Paczka do instalacji w XBPM: ``python scripts/pack.py`` → ``dist/x-reader.zip``."""

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["addon.json", "requirements.txt", "LICENSE", "NOTICE", "README.md", "README.pl.md"]


def main() -> None:
    version = json.loads((ROOT / "addon.json").read_text(encoding="utf-8"))["version"]
    target = ROOT / "dist" / "x-reader.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
        for path in sorted(p for p in (ROOT / "python").rglob("*") if p.suffix in (".py", ".ttf", ".txt")):
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"{target} (wersja {version})")


if __name__ == "__main__":
    main()
