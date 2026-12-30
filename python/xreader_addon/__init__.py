# SPDX-License-Identifier: Apache-2.0
"""X-Reader: dodatek do XBPM z narzędziami do plików PDF. Sam nie ma ekranów ani tras."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def local_commands(host: Any) -> list[dict[str, Any]]:
    """Komendy dla plików leżących na serwerze w ``addons-data/x-reader/files``."""
    folder = (Path(host.data_dir) / "files").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    cli = str(Path(__file__).resolve().with_name("cli.py"))
    name = {"name": "name", "description": "Nazwa pliku w katalogu", "pattern": r"\w[\w .,()+=-]{0,150}"}
    common = {"executable": host.python, "timeout_s": 180, "max_output_kb": 128}
    return [
        {
            "id": "files",
            "name": "X-Reader: lista plików",
            "description": f"Pliki PDF z katalogu wymiany. Katalog na serwerze: {folder}",
            "args": [cli, str(folder), "files"],
            **common,
        },
        {
            "id": "read",
            "name": "X-Reader: odczyt PDF",
            "description": f"Tekst pliku PDF z katalogu wymiany. Katalog na serwerze: {folder}",
            "args": [cli, str(folder), "read", "{name}"],
            "params": [name],
            **common,
        },
    ]


def create(host: Any) -> Any:
    from fastapi import APIRouter

    from xreader_addon.server import Tools

    if not hasattr(host, "read_file"):
        raise RuntimeError("X-Reader wymaga nowszego XBPM (brak Host.read_file).")
    tools = Tools(host)
    router = APIRouter()
    router.mcp_servers = {"catalog": tools.catalog, "tools": tools.tools, "call": tools.call}  # type: ignore[attr-defined]
    router.agent_server = "X-Reader"  # type: ignore[attr-defined]
    router.local_commands = local_commands(host)  # type: ignore[attr-defined]
    return router
