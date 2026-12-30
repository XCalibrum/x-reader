# SPDX-License-Identifier: Apache-2.0
"""Komendy lokalne: pliki PDF z jednego katalogu na serwerze.

``python cli.py <katalog> files | read <nazwa>``. Nazwa to sam plik w katalogu, bez ścieżek.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
#: XBPM trzyma skompilowane biblioteki poza katalogiem dodatku i zapisuje ich położenie w ``site.txt``
_aside = ROOT / "site.txt"
SITE = ROOT.parent / ".sites" / ROOT.name / _aside.read_text("utf-8").strip() if _aside.is_file() else ROOT / "site"
sys.path += [str(ROOT / "python"), str(SITE)]

from xreader_addon import pdf  # noqa: E402
from xreader_addon.pdf import Invalid  # noqa: E402

MAX_BYTES = 10 * 1024 * 1024


def inside(folder: Path, name: str) -> Path:
    target = (folder / name).resolve()
    if target.parent != folder.resolve() or not target.is_file():
        raise Invalid(f"Nie ma pliku „{name}” w katalogu {folder}.")
    if target.stat().st_size > MAX_BYTES:
        raise Invalid("Plik jest zbyt duży.")
    return target


def run(argv: list[str]) -> str:
    folder, action, *rest = Path(argv[0]), *argv[1:]
    folder.mkdir(parents=True, exist_ok=True)
    if action == "files":
        names = sorted(p.name for p in folder.glob("*.pdf") if p.is_file())
        return "\n".join(names) if names else f"W katalogu {folder} nie ma plików PDF."
    return json.dumps(pdf.read(inside(folder, rest[0]).read_bytes()), ensure_ascii=False)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        print(run(sys.argv[1:]))
    except Invalid as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
