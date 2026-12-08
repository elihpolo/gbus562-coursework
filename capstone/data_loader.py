"""Structured data ingestion for BusinessIQ AI: CSV and Excel (.xlsx/.xlsm) into one validated Dataset.

    from data_loader import load_dataset
    ds = load_dataset("capstone/sample-data/retail-harborview.csv")
    ds.usable, ds.issues, ds.frame

Everything is read as text first so that invalid numbers are reported instead of silently coerced. Blank
cells and tokens such as "N/A" or "-" are missing values (NaN); text in a numeric column is an invalid value
(reported as an error and treated as missing). Nothing is ever filled in. See schema.py for the schema.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

import schema
import validation
from validation import ERROR, INFO, Issue

CSV_SUFFIXES = {".csv"}
EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "–"}
MAX_ROWS = 20000

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


class DataError(Exception):
    """The file could not be read at all (wrong type, unreadable, empty)."""


@dataclass
class Dataset:
    name: str
    source: str
    frame: pd.DataFrame
    issues: list[Issue] = field(default_factory=list)
    numeric_present: list[str] = field(default_factory=list)
    raw_rows: int = 0

    @property
    def numeric_absent(self) -> list[str]:
        return [f for f in schema.NUMERIC_FIELDS if f not in self.numeric_present]

    @property
    def usable(self) -> bool:
        return (not self.frame.empty and bool(self.numeric_present)
                and not any(i.code in validation.BLOCKING_CODES for i in self.issues))

    @property
    def granularity(self) -> str | None:
        return str(self.frame["granularity"].iloc[0]) if self.usable else None

    @property
    def entities(self) -> list[str]:
        return list(dict.fromkeys(self.frame["entity"])) if not self.frame.empty else []

    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == ERROR]


# ---------------------------------------------------------------------------
# Value parsing
# ---------------------------------------------------------------------------

def parse_number(value: object) -> float | None:
    """A float, or None for a missing value. Raises ValueError for text that is not a number."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    if text.lower() in MISSING_TOKENS:
        return None
    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[\s$,]", "", text[1:-1] if negative else text)
    try:
        number = float(cleaned)
    except ValueError:
        raise ValueError(f"{text!r} is not a number") from None
    if not math.isfinite(number):
        raise ValueError(f"{text!r} is not a finite number")
    return -number if negative else number


def parse_period(value: object) -> tuple[str, str, int]:
    """(canonical label, granularity, ordinal). Raises ValueError if the period cannot be understood.
    The ordinal counts periods of the same granularity, so consecutive periods differ by 1."""
    text = re.sub(r"\.0$", "", str(value).strip())
    if m := re.fullmatch(r"(\d{4})", text):
        y = int(m[1])
        return f"{y}", "annual", y
    if m := re.fullmatch(r"(\d{4})\s*[-_ ]?\s*q([1-4])", text, re.I):          # 2026-Q1, 2026Q1
        y, q = int(m[1]), int(m[2])
        return f"{y}-Q{q}", "quarterly", y * 4 + q - 1
    if m := re.fullmatch(r"q([1-4])\s*[-_ ]?\s*(\d{4})", text, re.I):          # Q1 2026
        y, q = int(m[2]), int(m[1])
        return f"{y}-Q{q}", "quarterly", y * 4 + q - 1
    if m := re.fullmatch(r"(\d{4})[-/](\d{1,2})", text):
        y, mo = int(m[1]), int(m[2])
        return _month(y, mo)
    if m := re.fullmatch(r"([A-Za-z]{3,9})\.?,?\s+(\d{4})", text):
        mo = _MONTHS.get(m[1][:3].lower())
        if mo:
            return _month(int(m[2]), mo)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", text):
        d = datetime.fromisoformat(text[:10])
        return _month(d.year, d.month)
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", text):
        d = datetime.strptime(text, "%m/%d/%Y")
        return _month(d.year, d.month)
    raise ValueError(f"{text!r} is not a recognized period")


def _month(y: int, mo: int) -> tuple[str, str, int]:
    if not 1 <= mo <= 12:
        raise ValueError(f"month {mo} is not between 1 and 12")
    return f"{y}-{mo:02d}", "monthly", y * 12 + mo - 1


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def _read(source, suffix: str, name: str, sheet: str | int | None) -> tuple[pd.DataFrame, str]:
    """Read a CSV or Excel source (a path or a file-like object) as text. Returns (frame, source label)."""
    try:
        if suffix in CSV_SUFFIXES:
            raw = pd.read_csv(source, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            label = name
        elif suffix in EXCEL_SUFFIXES:
            raw = pd.read_excel(source, sheet_name=0 if sheet is None else sheet, dtype=str,
                                keep_default_na=False, engine="openpyxl")
            label = f"{name}[{sheet if sheet is not None else 'first sheet'}]"
        else:
            raise DataError(f"Unsupported file type {suffix!r}; use .csv, .xlsx or .xlsm")
    except DataError:
        raise
    except Exception as e:      # empty file, corrupt workbook, missing sheet, bad encoding ...
        raise DataError(f"Could not read {name} ({e.__class__.__name__}: {e})") from None
    if len(raw) > MAX_ROWS:
        raise DataError(f"{name} has {len(raw)} rows; the limit is {MAX_ROWS}")
    return raw, label


def read_raw(path: str | Path, sheet: str | int | None = None) -> tuple[pd.DataFrame, str]:
    """Read a CSV or Excel file as text. Returns (frame, source label)."""
    path = Path(path)
    if not path.is_file():
        raise DataError(f"File not found: {path}")
    return _read(path, path.suffix.lower(), path.name, sheet)


def read_upload(file, filename: str, sheet: str | int | None = None) -> tuple[pd.DataFrame, str]:
    """Same as read_raw for an uploaded file object (for example from Streamlit) and its original file name."""
    if hasattr(file, "seek"):
        file.seek(0)
    return _read(file, Path(filename).suffix.lower(), Path(filename).name, sheet)


def excel_sheet_names(file) -> list[str]:
    """Sheet names of an Excel workbook (path or file object)."""
    if hasattr(file, "seek"):
        file.seek(0)
    try:
        return list(pd.ExcelFile(file, engine="openpyxl").sheet_names)
    except Exception as e:
        raise DataError(f"Could not read the workbook ({e.__class__.__name__})") from None


def load_dataset(path: str | Path, sheet: str | int | None = None) -> Dataset:
    raw, source = read_raw(path, sheet)
    return build_dataset(raw, name=Path(path).stem, source=source)


def build_dataset(raw: pd.DataFrame, name: str = "dataset", source: str = "memory") -> Dataset:
    """Map columns to the schema, parse values, validate. `raw` holds text (or anything str()-able)."""
    issues: list[Issue] = []
    columns: dict[str, str] = {}           # schema field -> raw column name
    for col in raw.columns:
        target = schema.ALIASES.get(schema.normalize_header(col))
        if target is None:
            issues.append(Issue(INFO, "unknown_column", f"Column {str(col)!r} is not part of the schema and was ignored"))
        elif target in columns:
            issues.append(Issue(ERROR, "duplicate_column",
                                f"Column {str(col)!r} also maps to '{target}' (already provided by "
                                f"{columns[target]!r}); it was ignored", field=target))
        else:
            columns[target] = col

    numeric_present = [f for f in schema.NUMERIC_FIELDS if f in columns]
    empty = pd.DataFrame(columns=["row", "period", "granularity", "ordinal", "entity", *numeric_present])
    if "period" not in columns:
        issues.append(Issue(ERROR, "missing_required_column", "Required column 'period' was not found "
                            "(accepted names: period, month, date, reporting_period, ...)"))
        return Dataset(name, source, empty, issues, numeric_present, len(raw))
    if not numeric_present:
        issues.append(Issue(ERROR, "no_numeric_fields", "No numeric business fields were found "
                            "(for example revenue, expenses, labor_hours)"))
        return Dataset(name, source, empty, issues, numeric_present, len(raw))

    records, bad_period_rows = [], []
    for i, (_, r) in enumerate(raw.iterrows()):
        row_no = i + 2                                  # header is row 1
        if all(str(v).strip().lower() in MISSING_TOKENS for v in r.values):
            continue                                    # fully blank line
        try:
            period, gran, ordinal = parse_period(r[columns["period"]])
        except ValueError as e:
            issues.append(Issue(ERROR, "invalid_period", f"Invalid period: {e}; the row was excluded", (row_no,),
                                "period"))
            bad_period_rows.append(row_no)
            continue
        entity = str(r[columns["entity"]]).strip() if "entity" in columns else ""
        rec = {"row": row_no, "period": period, "granularity": gran, "ordinal": ordinal,
               "entity": entity or schema.DEFAULT_ENTITY}
        for f in numeric_present:
            try:
                value = parse_number(r[columns[f]])
            except ValueError as e:
                issues.append(Issue(ERROR, "invalid_number", f"Invalid value in '{f}': {e}; treated as missing",
                                    (row_no,), f))
                value = None
            if value is not None and value < 0 and not schema.FIELD_BY_NAME[f].allow_negative:
                issues.append(Issue(ERROR, "negative_value", f"Negative value {value:g} in '{f}'; treated as missing",
                                    (row_no,), f))
                value = None
            rec[f] = float("nan") if value is None else value
        records.append(rec)

    frame = pd.DataFrame(records, columns=empty.columns)
    for f in numeric_present:
        frame[f] = frame[f].astype(float)
    frame, v_issues = validation.validate(frame, numeric_present)
    issues += v_issues

    absent = [f for f in schema.NUMERIC_FIELDS if f not in numeric_present]
    if absent:
        issues.append(Issue(INFO, "fields_not_provided",
                            "Optional fields not provided: " + ", ".join(absent) +
                            ". Metrics that need them will be reported as not calculable"))
    return Dataset(name, source, frame, issues, numeric_present, len(raw))
