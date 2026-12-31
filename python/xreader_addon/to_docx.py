# SPDX-License-Identifier: Apache-2.0
"""PDF na DOCX do dalszej edycji: akapity, nagłówki, listy, tabele, obrazy, nagłówek i stopka.

PDF zna tylko znaki w punktach strony, więc układ Worda jest tu odtwarzany z położeń (pdfplumber, MIT)
i zapisywany przez python-docx (MIT). Wynik jest przybliżeniem, nie kopią.
"""

from __future__ import annotations

import io
import re
from collections import Counter
from typing import Any

from xreader_addon.pdf import SCANNED, Invalid, open_pdf, pages_of

MAX_CONVERT_PAGES = 100
MAX_IMAGES = 100
_BULLET = re.compile(r"^[•‣◦▪●■∙·\uf0b7\uf0a7\uf0d8*–-]$")
_NUMBER = re.compile(r"^(\d{1,3}|[a-z])[.)]$")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_FAMILIES = (
    ("times", "Times New Roman"),
    ("courier", "Courier New"),
    ("arial", "Arial"),
    ("helvetica", "Arial"),
    ("liberationsans", "Arial"),
    ("liberationserif", "Times New Roman"),
    ("dejavusans", "DejaVu Sans"),
    ("calibri", "Calibri"),
    ("cambria", "Cambria"),
    ("verdana", "Verdana"),
    ("georgia", "Georgia"),
    ("tahoma", "Tahoma"),
)


def _family(fontname: str) -> str:
    plain = fontname.split("+")[-1].lower().replace(" ", "")
    for key, family in _FAMILIES:
        if key in plain:
            return family
    return re.split(r"[-,]", fontname.split("+")[-1])[0] or "Arial"


def _rgb(color: Any) -> str:
    """Kolor z PDF (szarość, RGB albo CMYK, 0 do 1) jako RRGGBB."""
    try:
        values = [max(0.0, min(float(v), 1.0)) for v in (color if isinstance(color, (list, tuple)) else [color])]
    except (TypeError, ValueError):
        return "000000"
    if len(values) == 1:
        values *= 3
    elif len(values) == 4:
        c, m, y, k = values
        values = [(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    elif len(values) != 3:
        return "000000"
    return "".join(f"{round(v * 255):02X}" for v in values)


def _style(word: dict[str, Any]) -> tuple[str, float, bool, bool, str]:
    name = str(word.get("fontname") or "")
    low = name.lower()
    return (
        _family(name),
        round(float(word.get("size") or 11) * 2) / 2,
        "bold" in low or "black" in low,
        "italic" in low or "oblique" in low,
        _rgb(word.get("non_stroking_color")),
    )


def _words(page: Any) -> list[dict[str, Any]]:
    found = page.extract_words(
        extra_attrs=["fontname", "size", "non_stroking_color"], x_tolerance_ratio=0.2, use_text_flow=False
    )
    return [{**w, "text": _CONTROL.sub("", w["text"])} for w in found]


def _lines(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Słowa w wiersze od góry; wiersz wie, gdzie się zaczyna, kończy i jak jest duży."""
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(word["bottom"] - rows[-1][0]["bottom"]) <= float(word["size"]) * 0.45:
            rows[-1].append(word)
        else:
            rows.append([word])
    lines = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        sizes = Counter()
        for w in row:
            sizes[round(float(w["size"]) * 2) / 2] += len(w["text"])
        lines.append(
            {
                "words": row,
                "x0": row[0]["x0"],
                "x1": max(w["x1"] for w in row),
                "top": min(w["top"] for w in row),
                "bottom": max(w["bottom"] for w in row),
                "size": sizes.most_common(1)[0][0],
                "bold": all(_style(w)[2] for w in row),
                "text": " ".join(w["text"] for w in row),
            }
        )
    return lines


def _marker(line: dict[str, Any]) -> str:
    if len(line["words"]) < 2:
        return ""
    first = line["words"][0]["text"]
    return "bullet" if _BULLET.match(first) else "number" if _NUMBER.match(first) else ""


def _paragraphs(lines: list[dict[str, Any]], left: float, right: float) -> list[list[dict[str, Any]]]:
    """Nowy akapit: większy odstęp, inny rozmiar albo pogrubienie, punkt listy albo krótki poprzedni wiersz."""
    groups: list[list[dict[str, Any]]] = []
    for line in lines:
        if groups:
            last = groups[-1][-1]
            size = line["size"]
            first_word = line["words"][0]
            short = last["x1"] + (first_word["x1"] - first_word["x0"]) + size < right
            centered = abs((line["x0"] - left) - (right - line["x1"])) < 3 and line["x0"] - left > size * 2
            indent = line["x0"] - last["x0"] > size and not _marker(groups[-1][0])
            if not (
                line["top"] - last["bottom"] > size * 0.8
                or abs(size - last["size"]) > 0.5
                or line["bold"] != last["bold"]
                or _marker(line)
                or short
                or centered
                or indent
            ):
                groups[-1].append(line)
                continue
        groups.append([line])
    return groups


def _runs(paragraph: Any, group: list[dict[str, Any]], skip: int = 0) -> None:
    """Fragmenty o jednym formacie. Przeniesione wiersze sklejamy, duże odstępy w wierszu to tabulator."""
    pieces: list[list[Any]] = []
    previous: dict[str, Any] | None = None
    for index, line in enumerate(group):
        for position, word in enumerate(line["words"][skip if index == 0 else 0 :]):
            style = _style(word)
            gap = ""
            if previous is not None:
                if position:
                    gap = "\t" if word["x0"] - previous["x1"] > style[1] * 2.5 and len(group) == 1 else " "
                elif pieces and pieces[-1][0].endswith("\u00ad"):
                    pieces[-1][0] = pieces[-1][0][:-1]
                elif not (pieces and pieces[-1][0].endswith("-")):
                    gap = " "
            if pieces and pieces[-1][1] == style:
                pieces[-1][0] += gap + word["text"]
            else:
                pieces.append([gap + word["text"], style])
            previous = word
    _add_runs(paragraph, pieces)


def _add_runs(paragraph: Any, pieces: list[list[Any]]) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    for text, (family, size, bold, italic, color) in pieces:
        run = paragraph.add_run(text)
        run.bold, run.italic = bold or None, italic or None
        run.font.name = family
        run._element.rPr.rFonts.set(qn("w:eastAsia"), family)
        run.font.size = Pt(max(1.0, min(size, 400.0)))
        if color != "000000":
            run.font.color.rgb = RGBColor.from_string(color)


def _paragraph(doc: Any, group: list[dict[str, Any]], frame: tuple[float, float], body: float, gap: float) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    left, right = frame
    first = group[0]
    size = first["size"]
    marker = _marker(first)
    heading = len(group) <= 2 and size >= body * 1.15 and not marker
    style = None
    if heading:
        style = "Heading 1" if size >= body * 1.45 else "Heading 2"
    elif marker == "bullet":
        style = "List Bullet"
    paragraph = doc.add_paragraph(style=style)
    layout = paragraph.paragraph_format
    layout.space_after = Pt(0)
    layout.space_before = Pt(round(max(0.0, min(gap - size * 0.3, 48.0))))
    _runs(paragraph, group, skip=1 if marker == "bullet" else 0)

    before, after = first["x0"] - left, right - first["x1"]
    if all(abs((g["x0"] - left) - (right - g["x1"])) < 6 for g in group) and before > size * 2:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif before > (right - left) * 0.3 and after < size:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    else:
        if len(group) > 2 and all(right - g["x1"] < size * 0.5 for g in group[:-1]):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if not marker and before > 3:
            rest = min((g["x0"] for g in group[1:]), default=first["x0"])
            layout.left_indent = Pt(round(max(0.0, rest - left)))
            if len(group) > 1 and abs(first["x0"] - rest) > 3:
                layout.first_line_indent = Pt(round(first["x0"] - rest))


def _table(doc: Any, table: Any, words: list[dict[str, Any]]) -> None:
    """Siatka z krawędzi komórek; komórka obejmująca kilka pól siatki jest scalona."""
    from docx.shared import Pt

    def edges(values: list[float]) -> list[float]:
        out: list[float] = []
        for value in sorted(values):
            if not out or value - out[-1] > 2:
                out.append(value)
        return out

    def at(grid: list[float], value: float) -> int:
        return min(range(len(grid)), key=lambda i: abs(grid[i] - value))

    xs = edges([v for c in table.cells for v in (c[0], c[2])])
    ys = edges([v for c in table.cells for v in (c[1], c[3])])
    if len(xs) < 2 or len(ys) < 2:
        return
    grid = doc.add_table(rows=len(ys) - 1, cols=len(xs) - 1)
    grid.style = "Table Grid"
    for column, width in enumerate(xs[1:]):
        for cell in grid.columns[column].cells:
            cell.width = Pt(width - xs[column])
    for x0, top, x1, bottom in table.cells:
        row, column = at(ys, top), at(xs, x0)
        last_row, last_column = max(row, at(ys, bottom) - 1), max(column, at(xs, x1) - 1)
        cell = grid.cell(row, column)
        if (last_row, last_column) != (row, column):
            cell = cell.merge(grid.cell(last_row, last_column))
        inside = [
            w for w in words if x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and top <= (w["top"] + w["bottom"]) / 2 <= bottom
        ]
        for number, line in enumerate(_lines(inside)):
            paragraph = cell.paragraphs[0] if number == 0 else cell.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(0)
            _runs(paragraph, [line])


def _picture(page: Any, image: dict[str, Any]) -> tuple[bytes, float] | None:
    """Wycinek strony z obrazem, przez renderowanie (pypdfium2), więc działa dla każdego kodowania obrazu."""
    box = (
        max(image["x0"], page.bbox[0]),
        max(image["top"], page.bbox[1]),
        min(image["x1"], page.bbox[2]),
        min(image["bottom"], page.bbox[3]),
    )
    if box[2] - box[0] < 8 or box[3] - box[1] < 8:
        return None
    out = io.BytesIO()
    try:
        page.crop(box).to_image(resolution=150).original.save(out, "PNG")
    except Exception:
        return None
    return out.getvalue(), box[2] - box[0]


def _key(line: dict[str, Any]) -> str:
    return re.sub(r"\d+", "#", line["text"].strip())


def _margin_zone(line: dict[str, Any], height: float) -> str:
    if line["bottom"] < height * 0.09:
        return "header"
    return "footer" if line["top"] > height * 0.91 else ""


def _page_field(paragraph: Any, instruction: str, shown: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = shown
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def _edge(part: Any, lines: list[dict[str, Any]], number: int, total: int, width: float) -> None:
    """Nagłówek albo stopka; numer strony i liczba stron stają się polami Worda."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    for index, line in enumerate(lines):
        paragraph = part.paragraphs[0] if index == 0 else part.add_paragraph()
        middle = (line["x0"] + line["x1"]) / 2
        if abs(middle - width / 2) < width * 0.08:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif middle > width * 0.65:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        seen_page = False
        for position, word in enumerate(line["words"]):
            space = " " if position else ""
            if word["text"] == str(number) and not seen_page:
                paragraph.add_run(space)
                _page_field(paragraph, "PAGE", word["text"])
                seen_page = True
            elif word["text"] == str(total) and seen_page:
                paragraph.add_run(space)
                _page_field(paragraph, "NUMPAGES", word["text"])
            else:
                _add_runs(paragraph, [[space + word["text"], _style(word)]])


def convert(data: bytes, pages: Any = None) -> tuple[bytes, list[str]]:
    """``(docx, uwagi)``. Uwagi mówią, co mogło nie przejść."""
    import pdfplumber
    from docx import Document
    from docx.shared import Pt

    wanted = pages_of(pages, len(open_pdf(data).pages))
    if len(wanted) > MAX_CONVERT_PAGES:
        raise Invalid(f"Na DOCX zamieniam najwyżej {MAX_CONVERT_PAGES} stron naraz. Podaj „pages”.")
    try:
        with pdfplumber.open(io.BytesIO(data), password="") as source:
            return _build(Document(), [source.pages[i] for i in wanted], Pt)
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid("Nie udało się zamienić tego PDF na DOCX.") from exc


def _build(doc: Any, chosen: list[Any], Pt: Any) -> tuple[bytes, list[str]]:  # noqa: N803
    notes = ["Układ odtworzony z położeń tekstu, więc przed użyciem porównaj z oryginałem."]
    read = []
    for page in chosen:
        upright = page.filter(lambda o: o.get("object_type") != "char" or o.get("upright", True))
        tables = [t for t in upright.find_tables() if len(t.cells) > 1]
        words = _words(upright)
        outside = [
            w
            for w in words
            if not any(
                t.bbox[0] <= (w["x0"] + w["x1"]) / 2 <= t.bbox[2]
                and t.bbox[1] <= (w["top"] + w["bottom"]) / 2 <= t.bbox[3]
                for t in tables
            )
        ]
        read.append({"page": page, "tables": tables, "words": words, "lines": _lines(outside)})
        if len(upright.chars) < len(page.chars) and "Pominięto tekst obrócony (np. znak wodny)." not in notes:
            notes.append("Pominięto tekst obrócony (np. znak wodny).")
    if not any(r["words"] for r in read):
        raise Invalid(SCANNED)

    # wiersze powtarzające się przy brzegu stron to nagłówek i stopka
    repeated = Counter(
        (zone, _key(line))
        for r in read
        for line in r["lines"]
        if (zone := _margin_zone(line, float(r["page"].height)))
    )
    edges: dict[str, list[dict[str, Any]]] = {"header": [], "footer": []}
    for number, r in enumerate(read, 1):
        height = float(r["page"].height)
        kept = []
        for line in r["lines"]:
            zone = _margin_zone(line, height)
            if zone and len(read) > 1 and repeated[(zone, _key(line))] > len(read) / 2:
                if not any(_key(x) == _key(line) for x in edges[zone]):
                    edges[zone].append({**line, "number": number})
            else:
                kept.append(line)
        r["lines"] = kept

    width, height = float(chosen[0].width), float(chosen[0].height)
    boxes = [(x["x0"], x["x1"], x["top"], x["bottom"]) for r in read for x in r["lines"]]
    boxes += [(t.bbox[0], t.bbox[2], t.bbox[1], t.bbox[3]) for r in read for t in r["tables"]]
    left = max(18.0, min((b[0] for b in boxes), default=72.0))
    right = min(width - 18, max((b[1] for b in boxes), default=width - 72))
    top = max(18.0, min((b[2] for b in boxes), default=72.0))
    section = doc.sections[0]
    section.page_width, section.page_height = Pt(width), Pt(height)
    section.left_margin, section.right_margin = Pt(left), Pt(max(18.0, width - right))
    section.top_margin = Pt(top)
    section.bottom_margin = Pt(max(18.0, min(height - max((b[3] for b in boxes), default=height - 72), top)))

    sizes = Counter()
    for r in read:
        for line in r["lines"]:
            sizes[line["size"]] += len(line["text"])
    body = sizes.most_common(1)[0][0] if sizes else 11.0
    normal = doc.styles["Normal"]
    normal.font.size = Pt(body)
    normal.paragraph_format.space_after = Pt(0)
    for name in ("Heading 1", "Heading 2"):
        doc.styles[name].paragraph_format.keep_with_next = True

    images = 0
    carried: list[dict[str, Any]] | None = None
    for number, r in enumerate(read):
        page = r["page"]
        blocks: list[tuple[float, float, str, Any]] = []
        for group in _paragraphs(r["lines"], left, right):
            blocks.append((group[0]["top"], group[-1]["bottom"], "text", group))
        blocks += [(t.bbox[1], t.bbox[3], "table", t) for t in r["tables"]]
        for image in page.images:
            if images >= MAX_IMAGES:
                break
            if (image["x1"] - image["x0"]) * (image["bottom"] - image["top"]) > width * height * 0.8:
                continue  # tło całej strony (np. skan z warstwą tekstową)
            if picture := _picture(page, image):
                images += 1
                blocks.append((image["top"], image["bottom"], "image", picture))
        blocks.sort(key=lambda b: b[0])
        last_bottom = None
        previous_kind = ""
        for index, (block_top, block_bottom, kind, content) in enumerate(blocks):
            gap = 0.0 if last_bottom is None else block_top - last_bottom
            last_bottom = block_bottom
            if kind == "text":
                if index == 0 and carried:
                    content = carried + content
                    carried = None
                # akapit przełamany na następną stronę dokończymy tam
                line = content[-1]
                if (
                    index == len(blocks) - 1
                    and number < len(read) - 1
                    and right - line["x1"] < line["size"] * 2
                    and not line["text"].endswith((".", "!", "?", ":"))
                ):
                    carried = content
                    continue
                _paragraph(doc, content, (left, right), body, gap)
            elif kind == "table":
                if previous_kind == "table":
                    doc.add_paragraph()  # inaczej Word sklei dwie tabele
                _table(doc, content, r["words"])
            else:
                doc.add_picture(io.BytesIO(content[0]), width=Pt(min(content[1], right - left)))
            previous_kind = kind
        # strona skończona wyraźnie przed dołem: następna zaczyna się od nowej
        if number < len(read) - 1 and not carried and (last_bottom or 0) < float(page.height) * 0.7:
            doc.add_page_break()

    for zone, part in (("header", section.header), ("footer", section.footer)):
        if edges[zone]:
            _edge(part, edges[zone], edges[zone][0]["number"], len(read), width)

    if any(r["page"].curves for r in read):
        notes.append("Rysunki wektorowe (np. wykresy, ozdobne linie) nie przechodzą.")
    if images >= MAX_IMAGES:
        notes.append(f"Przeniesiono tylko {MAX_IMAGES} obrazów.")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), notes
