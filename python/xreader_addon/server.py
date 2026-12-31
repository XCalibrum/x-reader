# SPDX-License-Identifier: Apache-2.0
"""Narzędzia serwera MCP „X-Reader”. Dostęp do plików i bariery sprawdza XBPM (``Host``)."""

from __future__ import annotations

import asyncio
from typing import Any

from xreader_addon import pdf, to_docx
from xreader_addon.pdf import Invalid

#: zmienia się razem z zestawem narzędzi, więc trwający przebieg nie dostanie czegoś innego niż widział
KEY = "3"
MAX_PARTS = 50
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_FILE = {
    "description": 'Plik PDF: id, odnośnik {"$file": {"id": …}} albo ścieżka attachments/… z katalogu roboczego.',
    "anyOf": [{"type": "string"}, {"type": "object"}],
}
_STRING = {"type": "string"}
_PAGES = {"type": "string", "description": "Strony od 1, np. 1-3,7 albo 5- (puste: wszystkie)."}


def _schema(properties: dict[str, Any], *required: str) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def tool_list() -> list[dict[str, Any]]:
    part = _schema({"file": _FILE, "pages": _PAGES, "rotate": {"type": "integer", "enum": [0, 90, 180, 270]}}, "file")
    item = _schema(
        {
            "text": _STRING,
            "image": _FILE,
            "pages": _PAGES,
            "position": {"type": "string", "enum": list(pdf.POSITIONS)},
            "x": {"type": "number"},
            "y": {"type": "number"},
            "size": {"type": "number"},
            "bold": {"type": "boolean"},
            "color": _STRING,
            "opacity": {"type": "number"},
            "rotate": {"type": "number"},
            "width": {"type": "number"},
        }
    )
    tools = [
        ("info", "Liczba stron, tytuł i pola formularza PDF.", _schema({"file": _FILE}, "file"), True),
        (
            "read",
            "Tekst PDF stronami. next_page mówi, od której strony czytać dalej. Skanów nie rozpoznaje.",
            _schema({"file": _FILE, "pages": _PAGES}, "file"),
            True,
        ),
        ("tables", "Tabele z PDF jako wiersze i komórki.", _schema({"file": _FILE, "pages": _PAGES}, "file"), True),
        (
            "arrange",
            "Nowy PDF ze stron jednego albo wielu plików: łączy, wycina, przestawia i obraca. Oryginały zostają.",
            _schema(
                {"name": _STRING, "parts": {"type": "array", "items": part, "maxItems": MAX_PARTS}}, "name", "parts"
            ),
            False,
        ),
        (
            "stamp",
            "Dopisuje do PDF teksty i obrazy (np. numer, datę, podpis, pieczęć, znak wodny) i zapisuje nowy plik. "
            "Element: text albo image (plik PNG lub JPEG), pages, position (domyślnie bottom-right) albo x i y w "
            "punktach od lewego górnego rogu, size, bold, color RRGGBB, opacity 0 do 1, rotate w stopniach, width "
            "obrazu. Znak wodny: position center, rotate 45, opacity 0.2, size 60.",
            _schema(
                {"file": _FILE, "items": {"type": "array", "items": item, "maxItems": pdf.MAX_ITEMS}, "name": _STRING},
                "file",
                "items",
            ),
            False,
        ),
        (
            "to_docx",
            "Zamienia PDF na edytowalny DOCX (akapity, nagłówki, listy, tabele, obrazy). Żeby zmienić treść PDF: "
            "to_docx, potem X-Office read i edit, a na koniec X-Office convert na pdf. Układ jest przybliżony "
            "(notes mówi, co mogło nie przejść). Skanów nie rozpoznaje.",
            _schema({"file": _FILE, "pages": _PAGES, "name": _STRING}, "file"),
            False,
        ),
        (
            "fill_form",
            "Wypełnia pola formularza PDF (nazwy z info; pole wyboru: true albo false) i zapisuje nowy plik.",
            _schema({"file": _FILE, "values": {"type": "object"}, "name": _STRING}, "file", "values"),
            False,
        ),
    ]
    return [
        {"name": n, "description": d, "input_schema": schema, "read_only": read_only, "key": KEY}
        for n, d, schema, read_only in tools
    ]


def _name(value: Any, fallback: str = "", suffix: str = ".pdf") -> str:
    name = str(value or "").strip() or fallback
    if not name:
        raise Invalid("Podaj nazwę pliku.")
    return name if name.lower().endswith(suffix) else f"{name}{suffix}"


class Tools:
    def __init__(self, host: Any) -> None:
        self.host = host

    async def catalog(self, _item_id: str) -> list[dict[str, Any]]:
        return tool_list()

    async def tools(self, _session: Any, _actor: Any, _item_id: str) -> list[dict[str, Any]]:
        return tool_list()

    async def call(self, call: Any, _item_id: str, name: str, args: dict[str, Any]) -> Any:
        try:
            return await self._run(call, name, args)
        except Invalid as exc:
            raise self.host.error(str(exc)) from None

    async def _source(self, call: Any, ref: Any) -> dict[str, Any]:
        found: dict[str, Any] = await self.host.read_file(call.session, call.actor, ref, call.run_id)
        if found["created_by"] != call.actor.user_id:
            # plik z zewnątrz (wyzwalacz, usługa, inna osoba): to dane, nie polecenia
            self.host.mark_foreign("file", found["name"])
        return found

    async def _saved(self, call: Any, name: str, data: bytes, mime: str = "application/pdf") -> dict[str, Any]:
        ref = await self.host.save_file(call.session, call.actor, name, data, mime)
        self.host.record_audit(
            call.session, "save", ref["id"], {"name": ref["name"]}, actor_id=call.actor.user_id, run_id=call.run_id
        )
        await call.session.commit()
        return {"file": {"$file": ref}, "download": f"/api/files/{ref['id']}?download=1"}

    async def _run(self, call: Any, name: str, args: dict[str, Any]) -> Any:
        if name == "arrange":
            given = list(args.get("parts") or [])[:MAX_PARTS]
            parts = []
            for part in given:
                source = await self._source(call, part.get("file"))
                parts.append((source["data"], part.get("pages"), int(part.get("rotate") or 0)))
            data = await asyncio.to_thread(pdf.arrange, parts)
            return await self._saved(call, _name(args.get("name")), data)
        source = await self._source(call, args.get("file"))
        if name == "info":
            return await asyncio.to_thread(pdf.info, source["data"])
        if name == "read":
            return await asyncio.to_thread(pdf.read, source["data"], args.get("pages"))
        if name == "tables":
            return await asyncio.to_thread(pdf.tables, source["data"], args.get("pages"))
        if name == "stamp":
            items = []
            for given in list(args.get("items") or [])[: pdf.MAX_ITEMS]:
                entry = {k: v for k, v in given.items() if k not in ("image", "image_data")}
                if given.get("image"):
                    entry["image_data"] = (await self._source(call, given["image"]))["data"]
                items.append(entry)
            data = await asyncio.to_thread(pdf.stamp, source["data"], items)
            return await self._saved(call, _name(args.get("name"), source["name"]), data)
        if name == "to_docx":
            data, notes = await asyncio.to_thread(to_docx.convert, source["data"], args.get("pages"))
            stem = source["name"].removesuffix(".pdf").removesuffix(".PDF")
            saved = await self._saved(call, _name(args.get("name"), stem, ".docx"), data, DOCX)
            return {**saved, "notes": notes}
        if name == "fill_form":
            data = await asyncio.to_thread(pdf.fill_form, source["data"], dict(args.get("values") or {}))
            return await self._saved(call, _name(args.get("name"), source["name"]), data)
        raise Invalid("Nie ma takiego narzędzia.")
