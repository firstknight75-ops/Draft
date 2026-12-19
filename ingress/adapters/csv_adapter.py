"""Strict UTF-8 CSV adapter using the exact source bytes for hashing."""
from __future__ import annotations
import csv
import io

from ..contracts import IngressError
from .base import read_stable_file


class CSVAdapter:
    source_type = "csv"
    max_bytes = 5_000_000
    max_rows = 10_000

    def parse(self, raw: bytes) -> dict:
        if not isinstance(raw, bytes) or not raw or len(raw) > self.max_bytes:
            raise ValueError("CSV must be non-empty and no larger than 5 MB")
        try:
            text = raw.decode("utf-8-sig", errors="strict")
            reader = csv.reader(io.StringIO(text, newline=""), strict=True)
            columns = next(reader)
            if not columns or any(not item.strip() for item in columns) or len(set(columns)) != len(columns):
                raise ValueError("CSV headers must be non-empty and unique")
            rows = []
            for record in reader:
                if len(rows) >= self.max_rows or len(record) != len(columns):
                    raise ValueError("CSV row count or width is invalid")
                if not record or all(not value.strip() for value in record):
                    raise ValueError("CSV contains an empty data row")
                # Keep the original header names and parsed field values; do not normalize business data.
                rows.append(dict(zip(columns, record)))
            if not rows:
                raise IngressError("EMPTY_BATCH", "CSV contains no data records")
            return {"columns": columns, "rows": rows}
        except (UnicodeDecodeError, csv.Error, StopIteration) as exc:
            raise ValueError("malformed UTF-8 CSV") from exc

    def parse_file(self, path):
        return self.parse(read_stable_file(path, maximum_bytes=self.max_bytes))
