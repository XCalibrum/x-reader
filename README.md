# X-Reader

An add-on for [XBPM](https://github.com/XCalibrum/abpm): PDF tools for AI agents. Apache 2.0, only free libraries
(no AGPL). Polski opis: [README.pl.md](README.pl.md).

**Requires XBPM newer than 0.7.0** (the release that lets add-ons read and save files).

## Install

1. In XBPM open **Settings → Add-ons** and click **Install X-Reader**, or use **Install from a ZIP file** (the server
   still needs access to PyPI for the libraries).
2. The MCP server **X-Reader** and the local commands appear by themselves. Add them to a skill and give the skill to
   an agent.

## Tools

`info`, `read`, `tables`, `arrange` (merge, split, reorder, rotate), `stamp` (add text, signature, stamp image or
watermark), `fill_form`,
`to_docx` (PDF to an editable DOCX). A tool takes a file as an id, a
`{"$file": …}` reference or an `attachments/…` path of the run. Changes are always saved as a **new file**.

Local commands `x_reader_files` and `x_reader_read` work on PDF files that somebody or something puts into
`var/addons-data/x-reader/files` on the server.

## Editing the content of a PDF

`to_docx` (X-Reader), then `read` and `edit` (X-Office), then `convert` to `pdf` (X-Office, needs LibreOffice on the
XBPM server). Without LibreOffice the result stays a DOCX. The layout is rebuilt from the text positions, so it is
close but not identical: columns, vector drawings and rotated text do not carry over, and fonts that the server does
not have are replaced. Give the agent both MCP servers.

## In a process

Ask the XBPM builder, for example: "A process that takes a PDF, rotates it, adds the text APPROVED and returns the
file". The process has a parameter of type **File**, an agent step with a skill containing the X-Reader server, and the
next steps get the new file from the tool result (`tool:<step>.stamp.file`).

## Limits

Files up to 10 MB. No text recognition in scans. Filled form values are drawn by the PDF viewer.

## Development

```
pip install -r requirements.txt pytest
python -m pytest tests
python scripts/pack.py               # dist/x-reader.zip
```
