"""Offline tests for data ingestion and validation. No API calls, and no writes outside temp folders.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B capstone\\test_data.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import data_loader  # noqa: E402
from data_loader import DataError, build_dataset, load_dataset, parse_number, parse_period  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "sample-data"


def ds_from(rows: list[dict]):
    return build_dataset(pd.DataFrame(rows).astype(str), name="t", source="memory")


def codes(ds) -> set[str]:
    return {i.code for i in ds.issues}


GOOD = [
    {"period": "2026-01", "entity": "A", "revenue": "100000", "expenses": "80000"},
    {"period": "2026-02", "entity": "A", "revenue": "120000", "expenses": "110000"},
]


class ParsingTests(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(parse_number("$1,234.50"), 1234.5)
        self.assertEqual(parse_number("(500)"), -500.0)
        for missing in ("", "  ", "N/A", "n/a", "-", "null", None, float("nan")):
            self.assertIsNone(parse_number(missing))
        for bad in ("abc", "12%", "1.2.3", "inf", "nan1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_number(bad)

    def test_periods(self):
        self.assertEqual(parse_period("2026-03")[:2], ("2026-03", "monthly"))
        self.assertEqual(parse_period("Mar 2026")[0], "2026-03")
        self.assertEqual(parse_period("2026-03-31")[0], "2026-03")
        self.assertEqual(parse_period("3/15/2026")[0], "2026-03")
        self.assertEqual(parse_period("2026-Q1")[:2], ("2026-Q1", "quarterly"))
        self.assertEqual(parse_period("Q2 2026")[0], "2026-Q2")
        self.assertEqual(parse_period("2026")[:2], ("2026", "annual"))
        self.assertEqual(parse_period("2026.0")[0], "2026")
        # consecutive periods differ by exactly 1 (December -> January across a year boundary too)
        self.assertEqual(parse_period("2027-01")[2] - parse_period("2026-12")[2], 1)
        self.assertEqual(parse_period("2027-Q1")[2] - parse_period("2026-Q4")[2], 1)
        for bad in ("Total", "2026-13", "yesterday", "13/40/2026", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_period(bad)


class IngestionTests(unittest.TestCase):
    def test_basic_dataset(self):
        ds = ds_from(GOOD)
        self.assertTrue(ds.usable)
        self.assertEqual(ds.numeric_present, ["revenue", "expenses"])
        self.assertEqual(list(ds.frame["revenue"]), [100000.0, 120000.0])
        self.assertEqual(ds.granularity, "monthly")
        self.assertIn("fields_not_provided", codes(ds))             # optional fields are reported, not invented
        self.assertIn("cogs", ds.numeric_absent)
        self.assertNotIn("cogs", ds.frame.columns)

    def test_column_aliases_and_default_entity(self):
        ds = build_dataset(pd.DataFrame([{"Month": "Jan 2026", "Net Sales ($)": "$5,000", "Payroll": "1,000"}]))
        self.assertEqual(ds.numeric_present, ["revenue", "labor_cost"])
        self.assertEqual(ds.frame["entity"].iloc[0], "All")
        self.assertEqual(ds.frame["revenue"].iloc[0], 5000.0)

    def test_unknown_and_duplicate_columns(self):
        ds = build_dataset(pd.DataFrame([{"period": "2026-01", "revenue": "10", "sales": "99", "notes": "x"}]))
        self.assertIn("unknown_column", codes(ds))
        self.assertIn("duplicate_column", codes(ds))
        self.assertEqual(ds.frame["revenue"].iloc[0], 10.0)         # the first column wins; the other is flagged

    def test_csv_file_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "data.csv"
            pd.DataFrame(GOOD).to_csv(path, index=False)
            ds = load_dataset(path)
            self.assertTrue(ds.usable)
            self.assertEqual(ds.name, "data")
            self.assertEqual(len(ds.frame), 2)

    def test_excel_file_round_trip_and_sheet_choice(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "data.xlsx"
            with pd.ExcelWriter(path, engine="openpyxl") as w:
                pd.DataFrame(GOOD).to_excel(w, sheet_name="Monthly", index=False)
                pd.DataFrame([{"period": "2026-01", "revenue": 1.0}]).to_excel(w, sheet_name="Other", index=False)
            first = load_dataset(path)
            self.assertEqual(len(first.frame), 2)
            other = load_dataset(path, sheet="Other")
            self.assertEqual(len(other.frame), 1)
            with self.assertRaises(DataError):
                load_dataset(path, sheet="Nope")

    def test_file_errors(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(DataError):
                load_dataset(Path(d) / "missing.csv")
            txt = Path(d) / "x.txt"
            txt.write_text("a,b")
            with self.assertRaises(DataError):
                load_dataset(txt)
            empty = Path(d) / "empty.csv"
            empty.write_text("")
            with self.assertRaises(DataError):
                load_dataset(empty)

    def test_fictional_sample_datasets_load_cleanly(self):
        for name in ("retail-harborview.csv", "professional-services-lindqvist.csv", "recreation-pinecrest.xlsx"):
            with self.subTest(name=name):
                ds = load_dataset(SAMPLES / name)
                self.assertTrue(ds.usable)
                self.assertEqual(ds.errors(), [])
                self.assertEqual(len(ds.entities), 2)
                self.assertEqual(ds.granularity, "monthly")
                self.assertEqual(len(ds.frame), 24)


class ValidationTests(unittest.TestCase):
    def test_missing_period_column_is_blocking(self):
        ds = build_dataset(pd.DataFrame([{"revenue": "10"}]))
        self.assertFalse(ds.usable)
        self.assertIn("missing_required_column", codes(ds))

    def test_no_numeric_fields_is_blocking(self):
        ds = build_dataset(pd.DataFrame([{"period": "2026-01", "notes": "x"}]))
        self.assertFalse(ds.usable)
        self.assertIn("no_numeric_fields", codes(ds))

    def test_blank_values_are_missing_not_zero(self):
        ds = ds_from([{"period": "2026-01", "revenue": "100", "expenses": ""},
                      {"period": "2026-02", "revenue": "110", "expenses": "N/A"}])
        self.assertTrue(ds.frame["expenses"].isna().all())
        self.assertIn("missing_values", codes(ds))

    def test_invalid_numeric_is_reported_and_not_used(self):
        ds = ds_from([{"period": "2026-01", "revenue": "lots", "expenses": "50"},
                      {"period": "2026-02", "revenue": "110", "expenses": "60"}])
        self.assertIn("invalid_number", codes(ds))
        self.assertTrue(pd.isna(ds.frame["revenue"].iloc[0]))
        self.assertEqual(ds.frame["revenue"].iloc[1], 110.0)
        self.assertTrue(ds.usable)                                  # the remaining data is still usable

    def test_negative_money_is_allowed_but_flagged(self):
        # refunds, credits and adjustments are legitimate: used as given, with a warning for a human to confirm
        ds = ds_from([{"period": "2026-01", "revenue": "(500)", "expenses": "-20", "cogs": "-5", "labor_cost": "10"},
                      {"period": "2026-02", "revenue": "1000", "expenses": "50", "cogs": "5", "labor_cost": "10"}])
        self.assertEqual(ds.frame["revenue"].iloc[0], -500.0)
        self.assertEqual(ds.frame["expenses"].iloc[0], -20.0)
        self.assertNotIn("negative_value", codes(ds))
        self.assertEqual(ds.errors(), [])
        flagged = {i.field for i in ds.issues if i.code == "negative_money"}
        self.assertEqual(flagged, {"revenue", "expenses", "cogs"})
        self.assertTrue(ds.usable)

    def test_negative_counts_hours_and_capacity_are_invalid(self):
        for field in ("headcount", "labor_hours", "capacity", "units_output", "customers"):
            with self.subTest(field=field):
                ds = ds_from([{"period": "2026-01", "revenue": "10", field: "-3"},
                              {"period": "2026-02", "revenue": "10", field: "3"}])
                self.assertIn("negative_value", codes(ds))
                self.assertTrue(pd.isna(ds.frame[field].iloc[0]))
                self.assertEqual(ds.frame[field].iloc[1], 3.0)

    def test_invalid_period_rows_are_excluded(self):
        ds = ds_from(GOOD + [{"period": "Total", "entity": "A", "revenue": "220000", "expenses": "190000"}])
        self.assertIn("invalid_period", codes(ds))
        self.assertEqual(len(ds.frame), 2)                          # the "Total" row is never counted as a period

    def test_exact_duplicates_keep_one(self):
        ds = ds_from(GOOD + [GOOD[0]])
        self.assertIn("duplicate_exact", codes(ds))
        self.assertEqual(len(ds.frame), 2)

    def test_conflicting_duplicates_are_excluded(self):
        ds = ds_from(GOOD + [{"period": "2026-01", "entity": "A", "revenue": "999", "expenses": "80000"}])
        self.assertIn("duplicate_conflict", codes(ds))
        self.assertEqual(list(ds.frame["period"]), ["2026-02"])     # neither conflicting row is trusted
        self.assertTrue(any(i.severity == "error" for i in ds.issues))

    def test_same_period_different_entities_is_not_a_duplicate(self):
        ds = ds_from([{"period": "2026-01", "entity": "A", "revenue": "1"}, {"period": "2026-01", "entity": "B", "revenue": "2"}])
        self.assertNotIn("duplicate_exact", codes(ds))
        self.assertNotIn("duplicate_conflict", codes(ds))
        self.assertEqual(len(ds.frame), 2)

    def test_mixed_period_granularity_is_blocking(self):
        ds = ds_from([{"period": "2026-01", "revenue": "1"}, {"period": "2026-Q2", "revenue": "2"}])
        self.assertIn("mixed_periods", codes(ds))
        self.assertFalse(ds.usable)

    def test_period_gap_is_warned(self):
        ds = ds_from([{"period": "2026-01", "revenue": "1"}, {"period": "2026-04", "revenue": "2"}])
        gap = [i for i in ds.issues if i.code == "period_gap"]
        self.assertEqual(len(gap), 1)
        self.assertIn("2026-02", gap[0].message)
        self.assertTrue(ds.usable)

    def test_entities_with_different_coverage_are_warned(self):
        ds = ds_from([{"period": "2026-01", "entity": "A", "revenue": "1"}, {"period": "2026-02", "entity": "A", "revenue": "1"},
                      {"period": "2026-01", "entity": "B", "revenue": "1"}])
        self.assertIn("entity_coverage", codes(ds))

    def test_zero_denominators_are_flagged(self):
        ds = ds_from([{"period": "2026-01", "revenue": "0", "expenses": "10", "headcount": "0"}])
        flagged = {i.field for i in ds.issues if i.code == "zero_denominator"}
        self.assertEqual(flagged, {"revenue", "headcount"})

    def test_components_exceeding_expenses_are_warned(self):
        ds = ds_from([{"period": "2026-01", "revenue": "100", "expenses": "50", "cogs": "40", "labor_cost": "30"}])
        self.assertIn("components_exceed_expenses", codes(ds))

    def test_all_rows_invalid_means_unusable(self):
        ds = ds_from([{"period": "nonsense", "revenue": "1"}])
        self.assertFalse(ds.usable)
        self.assertIn("no_valid_rows", codes(ds))

    def test_blank_lines_are_skipped_silently(self):
        ds = ds_from(GOOD + [{"period": "", "entity": "", "revenue": "", "expenses": ""}])
        self.assertNotIn("invalid_period", codes(ds))
        self.assertEqual(len(ds.frame), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
