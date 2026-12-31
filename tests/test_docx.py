# SPDX-License-Identifier: Apache-2.0
"""PDF na DOCX. PDF testowy z nagłówkiem, akapitami, listą, tabelą, obrazem i stopką rysuje reportlab."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn
from PIL import Image
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle
from reportlab.platypus import Image as Picture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from xreader_addon import pdf, to_docx
from xreader_addon.pdf import Invalid

LONG = "Strony zawieraja umowe o wspolpracy na czas nieokreslony. " * 4


def sample() -> bytes:
    font = pdf._font(False)
    bold = pdf._font(True)
    styles = getSampleStyleSheet()
    for name in ("Normal", "Heading1"):
        styles[name].fontName = bold if name == "Heading1" else font
    picture = io.BytesIO()
    Image.new("RGB", (80, 40), "red").save(picture, "PNG")
    picture.seek(0)

    def footer(canvas, document) -> None:
        canvas.setFont(font, 8)
        canvas.drawCentredString(297, 30, f"Firma Żółć, strona {document.page}")

    out = io.BytesIO()
    story = [
        Paragraph("Umowa o dzieło", styles["Heading1"]),
        Paragraph(LONG, styles["Normal"]),
        Paragraph("• pierwszy punkt", styles["Normal"]),
        Paragraph("• drugi punkt", styles["Normal"]),
        Table([["Pozycja", "Kwota"], ["Projekt", "100 zł"]], style=TableStyle([("GRID", (0, 0), (-1, -1), 1, "black"), ("FONT", (0, 0), (-1, -1), font)])),
        Picture(picture, 80, 40),
        PageBreak(),
        Paragraph("Druga strona umowy.", styles["Normal"]),
    ]
    SimpleDocTemplate(out, pagesize=(595, 842)).build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def test_convert() -> None:
    data, notes = to_docx.convert(sample())
    doc = Document(io.BytesIO(data))
    found = [(p.style.name, p.text) for p in doc.paragraphs if p.text]
    assert found[0] == ("Heading 1", "Umowa o dzieło")
    assert found[1] == ("Normal", LONG.strip())
    assert found[2:4] == [("List Bullet", "pierwszy punkt"), ("List Bullet", "drugi punkt")]
    assert found[4] == ("Normal", "Druga strona umowy.")
    assert [[c.text for c in r.cells] for r in doc.tables[0].rows] == [["Pozycja", "Kwota"], ["Projekt", "100 zł"]]
    assert len(doc.inline_shapes) == 1
    footer = doc.sections[0].footer.paragraphs[0]._p
    assert "Żółć" in "".join(t.text for t in footer.iter(qn("w:t")))
    assert footer.find(qn("w:fldSimple")).get(qn("w:instr")) == "PAGE"
    assert notes


def test_scan() -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(Invalid):
        to_docx.convert(out.getvalue())
