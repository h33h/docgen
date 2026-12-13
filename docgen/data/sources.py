"""Read local tabular inputs without executing formulas or following workbook links."""

import csv
import json
from datetime import date, time
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from docgen.config.data import Dataset, DatasetFile
from docgen.config.paths import resolve_project_path


def _records(data: list) -> Dataset:
    if not data or not isinstance(data[0], dict):
        raise ValueError("expected a nonempty array of JSON records")
    columns = data[0].keys()
    rows = []
    for row in data:
        if not isinstance(row, dict) or row.keys() != columns:
            raise ValueError("JSON records must have matching fields")
        rows.append([row[key] for key in columns])
    return Dataset(columns=list(columns), rows=rows)


def _from_rows(rows) -> Dataset:
    header = next(rows, None)
    if not header:
        raise ValueError("dataset has no header")
    return Dataset(columns=header, rows=list(rows))


def _read_xlsx(path: Path, sheet: str | None) -> Dataset:
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    def cell(value):
        if value is None:
            return ""
        if isinstance(value, (date, time)):
            return value.isoformat()
        return value

    try:
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    except InvalidFileException as error:
        raise ValueError("invalid spreadsheet") from error
    try:
        page = book[sheet] if sheet else book.active
        if page is None or not hasattr(page, "iter_rows"):
            raise ValueError("expected a worksheet")
        return _from_rows([cell(value) for value in row] for row in page.iter_rows(values_only=True))
    finally:
        book.close()


def _reject_constant(token: str):
    raise ValueError(f"invalid JSON constant: {token}")


def load_dataset(source: DatasetFile, root: Path) -> Dataset:
    path = resolve_project_path(root, source.path)
    suffix = source.path.suffix.lower()
    try:
        if suffix == ".xlsx":
            return _read_xlsx(path, source.sheet)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            if suffix == ".json":
                data = json.load(stream, parse_constant=_reject_constant)
                return _records(data) if isinstance(data, list) else Dataset.model_validate(data)
            default_delimiter = "\t" if suffix == ".tsv" else ","
            return _from_rows(csv.reader(stream, delimiter=source.delimiter or default_delimiter, strict=True))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        BadZipFile,
        ParseError,
        csv.Error,
        SyntaxError,
    ) as error:
        raise ValueError(f"invalid dataset {source.path}: {error}") from error
