# SPDX-License-Identifier: Apache-2.0
"""PDF: tekst, tabele, pola formularza, składanie stron i wypełnianie. pypdf (BSD) i pdfplumber (MIT)."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

MAX_CHARS = 60_000
MAX_PAGES = 2000
MAX_TABLE_PAGES = 50
MAX_ITEMS = 100
MAX_STAMP_TEXT = 5000
#: odstęp od brzegu strony dla nazwanych położeń (w punktach, 72 = cal)
MARGIN = 36
#: położenie: (w poziomie, w pionie), 0 = lewo albo dół, 1 = środek, 2 = prawo albo góra
POSITIONS = {
    "top-left": (0, 2),
    "top": (1, 2),
    "top-right": (2, 2),
    "left": (0, 1),
    "center": (1, 1),
    "right": (2, 1),
    "bottom-left": (0, 0),
    "bottom": (1, 0),
    "bottom-right": (2, 0),
}
#: DejaVu (wolna licencja, patrz fonts/LICENSE-DejaVu.txt) ma polskie znaki
FONTS = Path(__file__).with_name("fonts")
SCANNED = "Brak warstwy tekstowej (np. skan). X-Reader nie rozpoznaje tekstu z obrazu."


class Invalid(ValueError):
    """Komunikat dla agenta."""


def open_pdf(data: bytes) -> PdfReader:
    if not data.startswith(b"%PDF-"):
        raise Invalid("To nie jest plik PDF. Word i Excel obsługuje X-Office.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Invalid("PDF jest zabezpieczony hasłem.")
        if len(reader.pages) > MAX_PAGES:
            raise Invalid(f"PDF ma więcej niż {MAX_PAGES} stron.")
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid("Plik PDF jest uszkodzony.") from exc
    return reader


def pages_of(spec: Any, count: int) -> list[int]:
    """``"1-3,7"`` (od 1, ``"5-"`` do końca, pusty = wszystkie) na indeksy od 0, w podanej kolejności."""
    text = str(spec or "").replace(" ", "")
    if not text:
        return list(range(count))
    out: list[int] = []
    for part in text.split(","):
        match = re.fullmatch(r"(\d{1,5})(-(\d{0,5}))?", part)
        if not match:
            raise Invalid(f"Zły zakres stron „{part}” (np. 1-3,7).")
        first = int(match.group(1))
        last = first if not match.group(2) else int(match.group(3) or count)
        if not (1 <= first <= count and 1 <= last <= count):
            raise Invalid(f"PDF ma strony od 1 do {count}.")
        step = 1 if last >= first else -1
        out.extend(range(first - 1, last - 1 + step, step))
        if len(out) > MAX_PAGES:
            raise Invalid("Za dużo stron naraz.")
    return out


def info(data: bytes) -> dict[str, Any]:
    reader = open_pdf(data)
    meta = reader.metadata or {}
    fields = []
    for name, field in (reader.get_fields() or {}).items():
        entry: dict[str, Any] = {"name": name, "type": str(field.get("/FT", "")).lstrip("/")}
        if field.get("/V") is not None:
            entry["value"] = str(field["/V"])
        if states := field.get("/_States_"):
            entry["options"] = [str(s) for s in states]
        fields.append(entry)
    return {
        "pages": len(reader.pages),
        "title": str(meta.get("/Title") or ""),
        "author": str(meta.get("/Author") or ""),
        "fields": fields[:500],
    }


def read(data: bytes, pages: Any = None) -> dict[str, Any]:
    reader = open_pdf(data)
    wanted = pages_of(pages, len(reader.pages))
    out: list[dict[str, Any]] = []
    size = 0
    following = None
    for index in wanted:
        try:
            text = (reader.pages[index].extract_text() or "").replace("\x00", "").strip()
        except Exception:  # uszkodzona strona nie psuje reszty
            text = ""
        if size + len(text) > MAX_CHARS and out:
            following = index + 1
            break
        out.append({"page": index + 1, "text": text[:MAX_CHARS]})
        size += len(text)
    result: dict[str, Any] = {"page_count": len(reader.pages), "pages": out}
    if following:
        result["next_page"] = following
    if out and not any(p["text"] for p in out):
        result["warning"] = SCANNED
    return result


def tables(data: bytes, pages: Any = None) -> dict[str, Any]:
    import pdfplumber

    count = len(open_pdf(data).pages)
    wanted = pages_of(pages, count)
    out: list[dict[str, Any]] = []
    size = 0
    following = None
    try:
        with pdfplumber.open(io.BytesIO(data), password="") as doc:
            for done, index in enumerate(wanted):
                if done >= MAX_TABLE_PAGES or size > MAX_CHARS:
                    following = index + 1
                    break
                for rows in doc.pages[index].extract_tables():
                    clean = [[c or "" for c in row] for row in rows]
                    size += sum(len(c) for row in clean for c in row)
                    out.append({"page": index + 1, "rows": clean})
    except Exception as exc:
        raise Invalid("Nie udało się odczytać tabel z tego PDF.") from exc
    result: dict[str, Any] = {"page_count": count, "tables": out}
    if following:
        result["next_page"] = following
    return result


def _dump(writer: PdfWriter) -> bytes:
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def arrange(parts: list[tuple[bytes, Any, int]]) -> bytes:
    """Nowy PDF ze stron: ``(bajty, zakres, obrót w stopniach)``. Łączy, dzieli, przestawia i obraca."""
    if not parts:
        raise Invalid("Podaj listę „parts”.")
    writer = PdfWriter()
    total = 0
    for data, pages, rotate in parts:
        if rotate % 90:
            raise Invalid("Obrót to 0, 90, 180 albo 270.")
        reader = open_pdf(data)
        for index in pages_of(pages, len(reader.pages)):
            total += 1
            if total > MAX_PAGES:
                raise Invalid("Za dużo stron naraz.")
            page = writer.add_page(reader.pages[index])
            if rotate % 360:
                page.rotate(rotate % 360)
    return _dump(writer)


def fill_form(data: bytes, values: dict[str, Any]) -> bytes:
    reader = open_pdf(data)
    fields = reader.get_fields() or {}
    if not fields:
        raise Invalid("Ten PDF nie ma pól formularza.")
    if not values:
        raise Invalid("Podaj „values”: nazwa pola i wartość.")
    if unknown := sorted(set(values) - set(fields)):
        raise Invalid(f"Nie ma pola „{unknown[0]}”. Nazwy pól podaje narzędzie info.")
    filled: dict[str, Any] = {}
    for name, value in values.items():
        if fields[name].get("/FT") == "/Btn":
            states = [str(s) for s in fields[name].get("/_States_") or []]
            on = next((s for s in states if s != "/Off"), "/Yes")
            if isinstance(value, bool):
                chosen = on if value else "/Off"
            else:
                chosen = f"/{str(value).lstrip('/')}"
                if states and chosen not in states:
                    raise Invalid(f"Pole „{name}” przyjmuje: {', '.join(states)}.")
            filled[name] = NameObject(chosen)
        else:
            filled[name] = str(value)
    writer = PdfWriter()
    writer.append(reader)
    # przeglądarka PDF sama narysuje wartości swoją czcionką (polskie znaki)
    writer.set_need_appearances_writer(True)
    for page in writer.pages:
        if page.get("/Annots"):
            writer.update_page_form_field_values(page, filled, auto_regenerate=False)
    return _dump(writer)


# ------------------------------------------------------------ dopisywanie


def _font(bold: bool) -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    name = "DejaVuSans-Bold" if bold else "DejaVuSans"
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}.ttf")))
    return name


def _corner(item: dict[str, Any], page: tuple[float, float], box: tuple[float, float]) -> tuple[float, float]:
    """Lewy dolny róg elementu o rozmiarze ``box``. ``x``, ``y`` liczymy od lewego górnego rogu strony."""
    width, height = page
    if item.get("x") is not None or item.get("y") is not None:
        return float(item.get("x") or 0), height - float(item.get("y") or 0) - box[1]
    position = str(item.get("position") or "bottom-right")
    if position not in POSITIONS:
        raise Invalid(f"Położenie to jedno z: {', '.join(POSITIONS)}.")
    across, up = POSITIONS[position]
    return (
        (MARGIN, (width - box[0]) / 2, width - MARGIN - box[0])[across],
        (MARGIN, (height - box[1]) / 2, height - MARGIN - box[1])[up],
    )


def _draw(canvas: Any, item: dict[str, Any], page: tuple[float, float]) -> None:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader

    if image := item.get("image_data"):
        try:
            reader = ImageReader(io.BytesIO(image))
            natural = reader.getSize()
        except Exception as exc:
            raise Invalid("Obraz musi być plikiem PNG albo JPEG.") from exc
        wide = float(item.get("width") or min(natural[0], 150))
        box = (wide, wide * natural[1] / natural[0])
    else:
        lines = str(item.get("text") or "").split("\n")
        font, size = _font(bool(item.get("bold"))), float(item.get("size") or 12)
        if not 1 <= size <= 400:
            raise Invalid("Rozmiar czcionki to 1 do 400.")
        box = (max(canvas.stringWidth(line, font, size) for line in lines), size * 1.2 * len(lines))
    x, y = _corner(item, page, box)
    canvas.saveState()
    opacity = max(0.0, min(float(item["opacity"] if item.get("opacity") is not None else 1), 1.0))
    canvas.setFillAlpha(opacity)
    # obrót wokół środka elementu, więc znak wodny na środku zostaje na środku
    canvas.translate(x + box[0] / 2, y + box[1] / 2)
    canvas.rotate(float(item.get("rotate") or 0))
    if image:
        canvas.drawImage(reader, -box[0] / 2, -box[1] / 2, box[0], box[1], mask="auto")
    else:
        try:
            canvas.setFillColor(HexColor(f"#{str(item.get('color') or '000000').lstrip('#')}"))
        except ValueError as exc:
            raise Invalid("Kolor podaj jako RRGGBB.") from exc
        canvas.setFont(font, size)
        for number, line in enumerate(lines):
            canvas.drawString(-box[0] / 2, box[1] / 2 - size - number * size * 1.2, line)
    canvas.restoreState()


def stamp(data: bytes, items: list[dict[str, Any]]) -> bytes:
    """Dopisuje teksty i obrazy (``image_data``: bajty) na stronach. Treść strony zostaje pod spodem."""
    from reportlab.pdfgen.canvas import Canvas

    if not items or len(items) > MAX_ITEMS:
        raise Invalid(f"Podaj listę „items” (najwyżej {MAX_ITEMS}).")
    for item in items:
        if not item.get("image_data") and not str(item.get("text") or "").strip():
            raise Invalid("Każdy element ma „text” albo „image”.")
        if len(str(item.get("text") or "")) > MAX_STAMP_TEXT:
            raise Invalid("Tekst elementu jest za długi.")
    writer = PdfWriter()
    writer.append(open_pdf(data))
    count = len(writer.pages)
    chosen: dict[int, list[dict[str, Any]]] = {}
    for item in items:
        for index in pages_of(item.get("pages"), count):
            chosen.setdefault(index, []).append(item)
    for index, found in chosen.items():
        page = writer.pages[index]
        if page.rotation:
            page.transfer_rotation_to_content()  # współrzędne takie, jak widzi je człowiek
        box = page.mediabox
        size = (float(box.width), float(box.height))
        layer = io.BytesIO()
        canvas = Canvas(layer, pagesize=(float(box.right), float(box.top)))
        canvas.translate(float(box.left), float(box.bottom))
        for item in found:
            try:
                _draw(canvas, item, size)
            except (TypeError, ValueError) as exc:
                if isinstance(exc, Invalid):
                    raise
                raise Invalid("Liczby (x, y, size, width, rotate, opacity) podaj jako liczby.") from exc
        canvas.save()
        page.merge_page(PdfReader(io.BytesIO(layer.getvalue())).pages[0])
    return _dump(writer)
