"""Dataset sources for the dashboard: sample datasets, uploads with column mapping, and manual entry.

Everything ends in a data_loader.Dataset (validated, nothing invented). No API calls.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import data_loader
import schema
from data_loader import Dataset

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample-data"
SAMPLES: dict[str, str] = {
    "Retail — Harborview Outfitters": "retail-harborview.csv",
    "Professional Services — Lindqvist & Moreau Consulting": "professional-services-lindqvist.csv",
    "Recreation — Pinecrest Adventure Park": "recreation-pinecrest.xlsx",
}
SAMPLE_BLURBS: dict[str, str] = {
    "Retail — Harborview Outfitters": "Two stores, 12 months. Seasonal holiday peak, labor-cost creep at one store.",
    "Professional Services — Lindqvist & Moreau Consulting": "Two practice areas, 12 months. Falling rates and utilization in one practice.",
    "Recreation — Pinecrest Adventure Park": "Two sites, 12 months, Excel file. Strong seasonality, winter losses, some blank headcount cells.",
}
IGNORE = "(ignore this column)"


def load_sample(label: str) -> Dataset:
    if label not in SAMPLES:
        raise KeyError(f"unknown sample dataset {label!r}")
    return data_loader.load_dataset(SAMPLE_DIR / SAMPLES[label])


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    """Best guess of schema field for each file column (by name and common aliases); IGNORE if unknown or repeated."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for col in columns:
        target = schema.ALIASES.get(schema.normalize_header(col))
        if target and target not in used:
            mapping[col] = target
            used.add(target)
        else:
            mapping[col] = IGNORE
    return mapping


def apply_mapping(raw: pd.DataFrame, mapping: dict[str, str], name: str, source: str) -> Dataset:
    """Rename the mapped columns to schema field names (dropping ignored ones) and build the Dataset.
    Raises ValueError if two columns are mapped to the same field."""
    chosen = {c: f for c, f in mapping.items() if f != IGNORE and c in raw.columns}
    dupes = sorted({f for f in chosen.values() if list(chosen.values()).count(f) > 1})
    if dupes:
        raise ValueError("More than one column is mapped to: " + ", ".join(dupes))
    renamed = raw[list(chosen)].rename(columns=chosen)
    return data_loader.build_dataset(renamed, name=name, source=source)


MANUAL_COLUMNS = [f.name for f in schema.FIELDS]


def blank_manual_frame(rows: int = 6) -> pd.DataFrame:
    """An empty table with the schema columns for manual entry (text for period/entity, numbers elsewhere)."""
    data = {c: pd.Series([None] * rows, dtype=("object" if c in schema.TEXT_FIELDS else "float64"))
            for c in MANUAL_COLUMNS}
    return pd.DataFrame(data)


def dataset_from_manual(df: pd.DataFrame) -> Dataset:
    """Build a Dataset from the manual-entry table. Blank cells stay missing; blank rows are skipped."""
    text = df.reindex(columns=MANUAL_COLUMNS).astype(object).where(df.notna(), None)
    text = text.map(lambda v: "" if v is None else str(v))
    # A column with no entries at all was not provided: drop it so it is reported as "not provided" (and sent to
    # the AI that way), rather than as a provided field whose every cell is blank.
    empty = [c for c in text.columns if c not in ("period", "entity") and not text[c].str.strip().any()]
    return data_loader.build_dataset(text.drop(columns=empty), name="manual-entry", source="manual entry")


def template_csv() -> str:
    """A header row plus two fictional example rows, as a download template."""
    rows = [
        {"period": "2026-01", "entity": "Main Store", "revenue": 120000, "expenses": 98000, "cogs": 52000,
         "labor_cost": 30000, "budget_revenue": 125000, "budget_expenses": 97000, "units_output": 2800,
         "labor_hours": 1700, "headcount": 22, "customers": 2000},
        {"period": "2026-02", "entity": "Main Store", "revenue": 115000, "expenses": 96000, "cogs": 50000,
         "labor_cost": 29500, "budget_revenue": 118000, "budget_expenses": 96000, "units_output": 2700,
         "labor_hours": 1650, "headcount": 22, "customers": 1900},
    ]
    return pd.DataFrame(rows, columns=MANUAL_COLUMNS).to_csv(index=False)


def template_frame() -> pd.DataFrame:
    from io import StringIO
    return pd.read_csv(StringIO(template_csv()))


def template_xlsx() -> bytes:
    """The same template as an Excel workbook: a Data sheet and a short Instructions sheet."""
    from io import BytesIO

    notes = pd.DataFrame({"Field": [f.name for f in schema.FIELDS],
                          "Required": ["Yes" if f.required else "Optional" for f in schema.FIELDS],
                          "Description": [f.description for f in schema.FIELDS]})
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        template_frame().to_excel(xl, sheet_name="Data", index=False)
        notes.to_excel(xl, sheet_name="Instructions", index=False)
    return buf.getvalue()


def sample_path(label: str) -> Path:
    if label not in SAMPLES:
        raise KeyError(f"unknown sample dataset {label!r}")
    return SAMPLE_DIR / SAMPLES[label]


def sample_bytes(label: str) -> bytes:
    return sample_path(label).read_bytes()


def sample_facts(label: str) -> dict:
    """Short description of a sample for its card: rows, entities, period range, file type."""
    from services import filtering

    ds = load_sample(label)
    per = filtering.periods_of(ds)
    return {"rows": len(ds.frame), "entities": list(ds.entities), "first": per[0], "last": per[-1],
            "periods": len(per), "file": SAMPLES[label], "kind": sample_path(label).suffix.lstrip(".").upper()}


def data_dictionary() -> pd.DataFrame:
    """Every schema field: what it means and whether it is required."""
    return pd.DataFrame([{"Field": f.name, "Required": "Yes" if f.required else "Optional",
                          "Type": "Number" if f.numeric else "Text",
                          "Negative allowed": "Yes (refunds, credits)" if f.allow_negative else ("No" if f.numeric else "—"),
                          "Description": f.description} for f in schema.FIELDS])


def missing_summary(ds: Dataset) -> pd.DataFrame:
    """Per numeric field: whether it was provided and how many rows leave it blank (blank means missing, not zero)."""
    rows = []
    n = len(ds.frame)
    for f in schema.NUMERIC_FIELDS:
        if f in ds.numeric_absent or f not in ds.frame.columns:
            rows.append({"Field": f, "Status": "Not provided", "Blank rows": "—", "Blank %": "—"})
        else:
            blank = int(ds.frame[f].isna().sum())
            rows.append({"Field": f, "Status": "Provided" if not blank else "Provided, some blank",
                         "Blank rows": blank, "Blank %": f"{blank / n:.0%}" if n else "—"})
    return pd.DataFrame(rows)
