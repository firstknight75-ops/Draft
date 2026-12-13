"""Deterministic CSV evidence persistence and verification."""
import csv
from io import StringIO
from pathlib import Path


def csv_payload(rows):
    if not rows:
        raise ValueError("cannot generate evidence CSV without rows")
    fieldnames = list(rows[0])
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def write_or_check_csv(report_dir, name, rows, check):
    target = Path(report_dir) / name
    expected = csv_payload(rows)

    if check:
        if not target.is_file():
            raise ValueError(f"missing evidence: {name}")
        with target.open("r", encoding="utf-8", newline="") as source:
            actual = source.read()
        if actual != expected:
            raise ValueError(f"stale evidence: {name}")
        return

    with target.open("w", encoding="utf-8", newline="") as destination:
        destination.write(expected)
