# SPDX-License-Identifier: Apache-2.0
"""PDF na prawdziwych bibliotekach, bez XBPM. Plik testowy z tekstem i polem formularza powstaje tutaj."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from xreader_addon import cli, pdf
from xreader_addon.pdf import Invalid


def sample(*texts: str) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in texts:
        page = writer.add_blank_page(300, 300)
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 250 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def form() -> bytes:
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(sample("Wniosek"))))
    page = writer.pages[0]
    field = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject("imie"),
            NameObject("/Rect"): ArrayObject([NumberObject(v) for v in (20, 20, 200, 40)]),
        }
    )
    ref = writer._add_object(field)
    page[NameObject("/Annots")] = ArrayObject([ref])
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_read_and_arrange() -> None:
    a, b = sample("Pierwsza", "Druga"), sample("Trzecia")
    assert [p["text"] for p in pdf.read(a)["pages"]] == ["Pierwsza", "Druga"]
    joined = pdf.arrange([(b, "", 0), (a, "2,1", 90)])
    assert [p["text"] for p in pdf.read(joined)["pages"]] == ["Trzecia", "Druga", "Pierwsza"]
    assert pdf.read(joined, "3")["pages"][0]["page"] == 3
    assert pdf.tables(joined)["tables"] == []


def test_pages_spec() -> None:
    assert pdf.pages_of("1-2,4-", 5) == [0, 1, 3, 4]
    for bad in ("0", "6", "x"):
        with pytest.raises(Invalid):
            pdf.pages_of(bad, 5)


def test_form() -> None:
    data = form()
    assert [f["name"] for f in pdf.info(data)["fields"]] == ["imie"]
    filled = pdf.fill_form(data, {"imie": "Zofia Żuk"})
    assert pdf.info(filled)["fields"][0]["value"] == "Zofia Żuk"
    with pytest.raises(Invalid):
        pdf.fill_form(data, {"brak": "x"})


def test_scan_and_wrong_file() -> None:
    assert "warning" in pdf.read(sample(""))
    with pytest.raises(Invalid):
        pdf.read(b"PK\x03\x04")


def test_cli(tmp_path: Path) -> None:
    folder = tmp_path / "files"
    cli.run([str(folder), "files"])
    (folder / "a.pdf").write_bytes(sample("Tekst"))
    assert "Tekst" in cli.run([str(folder), "read", "a.pdf"])
    with pytest.raises(Invalid):
        cli.run([str(folder), "read", "../a.pdf"])


def test_stamp() -> None:
    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(picture, "PNG")
    turned = pdf.arrange([(sample("Umowa", "Druga"), "", 90)])
    out = pdf.stamp(
        turned,
        [
            {"text": "Zatwierdził: Łukasz Żółć", "position": "top-left", "pages": "1"},
            {"text": "KOPIA", "position": "center", "rotate": 45, "opacity": 0.2, "size": 60},
            {"image_data": picture.getvalue(), "x": 10, "y": 10, "width": 50, "pages": "2"},
        ],
    )
    texts = [p["text"] for p in pdf.read(out)["pages"]]
    assert "Łukasz Żółć" in texts[0] and "KOPIA" in texts[0] and "Łukasz" not in texts[1]
    assert len(PdfReader(io.BytesIO(out)).pages[1].images) == 1
    for bad in (
        [],
        [{"text": "x", "position": "nigdzie"}],
        [{"image_data": b"nie obraz"}],
        [{"text": "x", "size": "a"}],
    ):
        with pytest.raises(Invalid):
            pdf.stamp(turned, bad)
