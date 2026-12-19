"""Bounded, read-only XLSX adapter implemented with the Python standard library.

Only non-macro .xlsx workbooks with one worksheet are supported. Formula cells,
external links, encrypted workbooks and legacy binary .xls files fail closed.
"""
from __future__ import annotations
from pathlib import Path, PurePosixPath
import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO

from ..contracts import IngressError
from .base import read_stable_file

_MAX_BYTES = 5_000_000
_MAX_EXPANDED = 25_000_000
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "p": "http://schemas.openxmlformats.org/package/2006/relationships"}


def _xml(archive, name):
    try:
        data = archive.read(name)
        if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            raise ValueError("DOCTYPE and entity declarations are unsupported")
        return ET.fromstring(data)
    except (KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
        raise ValueError("malformed XLSX workbook") from exc


def _column_index(reference):
    match = re.fullmatch(r"([A-Z]+)[1-9][0-9]*", reference or "")
    if not match:
        raise ValueError("invalid XLSX cell reference")
    result = 0
    for char in match.group(1):
        result = result * 26 + ord(char) - 64
    return result - 1


class ExcelAdapter:
    source_type = "excel"

    def parse(self, raw: bytes) -> dict:
        if not isinstance(raw, bytes) or not raw or len(raw) > _MAX_BYTES:
            raise ValueError("XLSX must be non-empty and no larger than 5 MB")
        if not raw.startswith(b"PK\x03\x04"):
            raise ValueError("Excel input must be a valid .xlsx workbook")
        try:
            archive = zipfile.ZipFile(BytesIO(raw))
            infos = archive.infolist()
            if (len(infos) > 128 or sum(item.file_size for item in infos) > _MAX_EXPANDED or
                    any(item.flag_bits & 1 for item in infos)):
                raise ValueError("XLSX archive is oversized or encrypted")
            names = {item.filename for item in infos}
            if any(name.startswith("xl/externalLinks/") for name in names) or "xl/vbaProject.bin" in names:
                raise ValueError("external links and macro-enabled workbooks are unsupported")
            workbook = _xml(archive, "xl/workbook.xml")
            sheets = workbook.findall("m:sheets/m:sheet", _NS)
            if len(sheets) != 1 or sheets[0].get("state", "visible") != "visible":
                raise ValueError("XLSX must contain exactly one visible worksheet")
            rel_id = sheets[0].get("{" + _NS["r"] + "}id")
            relationships = _xml(archive, "xl/_rels/workbook.xml.rels")
            target = next((r.get("Target") for r in relationships.findall("p:Relationship", _NS)
                           if r.get("Id") == rel_id and r.get("TargetMode") != "External"), None)
            if not target:
                raise ValueError("XLSX worksheet relationship is missing")
            normalized = PurePosixPath("xl", target.lstrip("/")) if not target.startswith("/") else PurePosixPath(target.lstrip("/"))
            if ".." in normalized.parts or str(normalized) not in names:
                raise ValueError("XLSX worksheet path is invalid")
            shared = []
            if "xl/sharedStrings.xml" in names:
                root = _xml(archive, "xl/sharedStrings.xml")
                shared = ["".join(node.itertext()) for node in root.findall("m:si", _NS)]
            sheet = _xml(archive, str(normalized))
            raw_rows = []
            for row in sheet.findall("m:sheetData/m:row", _NS):
                cells = {}
                for cell in row.findall("m:c", _NS):
                    if cell.find("m:f", _NS) is not None:
                        raise ValueError("formula cells are not accepted in ingress")
                    index = _column_index(cell.get("r"))
                    value = cell.find("m:v", _NS)
                    inline = cell.find("m:is", _NS)
                    if cell.get("t") == "s":
                        if value is None or int(value.text) >= len(shared):
                            raise ValueError("invalid XLSX shared-string reference")
                        text = shared[int(value.text)]
                    elif cell.get("t") == "inlineStr":
                        text = "".join(inline.itertext()) if inline is not None else ""
                    elif cell.get("t") == "b":
                        text = "TRUE" if value is not None and value.text == "1" else "FALSE"
                    else:
                        text = value.text if value is not None and value.text is not None else ""
                    if index in cells:
                        raise ValueError("duplicate XLSX cell")
                    cells[index] = text
                if cells:
                    raw_rows.append(cells)
            if not raw_rows:
                raise ValueError("XLSX worksheet is empty")
            width = max(max(row) for row in raw_rows) + 1
            if width > 256 or len(raw_rows) > 10_001:
                raise ValueError("XLSX dimensions exceed V1 limits")
            matrix = [[row.get(i, "") for i in range(width)] for row in raw_rows]
            columns = matrix[0]
            if not columns or any(not value.strip() for value in columns) or len(set(columns)) != len(columns):
                raise ValueError("XLSX headers must be non-empty and unique")
            records = []
            for values in matrix[1:]:
                if len(records) >= 10_000 or len(values) != len(columns):
                    raise ValueError("XLSX row count or width is invalid")
                if all(not value.strip() for value in values):
                    raise ValueError("XLSX contains an empty data row")
                records.append(dict(zip(columns, values)))
            if not records:
                raise IngressError("EMPTY_BATCH", "XLSX contains no data records")
            return {"columns": columns, "rows": records}
        except (zipfile.BadZipFile, OSError, ET.ParseError, TypeError, IndexError) as exc:
            raise ValueError("malformed XLSX workbook") from exc

    def parse_file(self, path):
        if Path(path).suffix.lower() != ".xlsx":
            raise ValueError("Excel V1 supports .xlsx files only")
        return self.parse(read_stable_file(path, maximum_bytes=_MAX_BYTES))
