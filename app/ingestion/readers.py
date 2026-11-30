"""Read an uploaded internal report (CSV, XLSX or JSON) into a list of row dicts.

Only these three formats are accepted, decided by extension AND content; anything else is refused.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile

import openpyxl

ALLOWED = (".csv", ".xlsx", ".json")


class UnsupportedFile(ValueError):
    pass


def read_rows(content: bytes, filename: str) -> list[dict]:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise UnsupportedFile("CSV must be UTF-8 encoded") from e
        return [dict(r) for r in csv.DictReader(io.StringIO(text))]
    if name.endswith(".xlsx"):
        if not zipfile.is_zipfile(io.BytesIO(content)):
            raise UnsupportedFile("not a valid .xlsx file")
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            return []
        keys = [str(h).strip() if h is not None else "" for h in header]
        out = []
        for row in rows:
            if row is None or all(v is None for v in row):
                continue
            out.append({k: v for k, v in zip(keys, row) if k})
        return out
    if name.endswith(".json"):
        try:
            data = json.loads(content.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise UnsupportedFile(f"invalid JSON: {e}") from e
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            data = data["records"]
        if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            raise UnsupportedFile("JSON must be a list of objects or {\"records\": [...]}")
        return data
    raise UnsupportedFile(f"unsupported file type; allowed: {', '.join(ALLOWED)}")
