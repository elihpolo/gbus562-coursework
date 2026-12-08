"""Offline tests for the deterministic calculation tools and the KPI engine. No API calls.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B capstone\\test_calc_tools.py
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import calc_tools  # noqa: E402
import kpis  # noqa: E402
from data_loader import build_dataset  # noqa: E402

run = calc_tools.run_tool


class ToolTests(unittest.TestCase):
    def test_original_tools_unchanged(self):
        self.assertEqual(run("profit", {"revenue": 100000, "expenses": 85000}), {"profit": 15000.0})
        self.assertEqual(run("profit_margin", {"revenue": 100000, "expenses": 85000}), {"profit_margin_percent": 15.0})
        self.assertEqual(run("percent_change", {"old": 30000, "new": 15000}), {"percent_change": -50.0})
        self.assertEqual(run("labor_productivity", {"output_units": 1000, "labor_hours": 500}),
                         {"units_per_labor_hour": 2.0})

    def test_new_tools(self):
        self.assertEqual(run("gross_profit", {"revenue": 100, "cogs": 60}), {"gross_profit": 40.0})
        self.assertEqual(run("gross_margin", {"revenue": 200, "cogs": 150}), {"gross_margin_percent": 25.0})
        self.assertEqual(run("budget_variance", {"actual": 110, "budget": 100}), {"variance": 10.0, "variance_percent": 10.0})
        self.assertEqual(run("budget_variance", {"actual": 90, "budget": 100}), {"variance": -10.0, "variance_percent": -10.0})
        self.assertEqual(run("revenue_per_employee", {"revenue": 500000, "headcount": 8}), {"revenue_per_employee": 62500.0})
        self.assertEqual(run("labor_cost_percent", {"labor_cost": 30, "revenue": 120}), {"labor_cost_percent": 25.0})
        self.assertEqual(run("revenue_per_labor_hour", {"revenue": 900, "labor_hours": 40}), {"revenue_per_labor_hour": 22.5})
        self.assertEqual(run("cost_per_unit", {"expenses": 900, "units": 300}), {"cost_per_unit": 3.0})
        self.assertEqual(run("revenue_per_customer", {"revenue": 1000, "customers": 40}), {"revenue_per_customer": 25.0})
        self.assertEqual(run("capacity_utilization", {"used": 30, "capacity": 120}), {"capacity_utilization_percent": 25.0})
        self.assertEqual(run("expense_ratio", {"expenses": 85, "revenue": 100}), {"expense_ratio_percent": 85.0})

    def test_zero_denominators_return_errors(self):
        cases = {"profit_margin": {"revenue": 0, "expenses": 5}, "percent_change": {"old": 0, "new": 5},
                 "labor_productivity": {"output_units": 5, "labor_hours": 0},
                 "gross_margin": {"revenue": 0, "cogs": 1}, "budget_variance": {"actual": 5, "budget": 0},
                 "revenue_per_employee": {"revenue": 5, "headcount": 0},
                 "labor_cost_percent": {"labor_cost": 5, "revenue": 0},
                 "revenue_per_labor_hour": {"revenue": 5, "labor_hours": 0}, "cost_per_unit": {"expenses": 5, "units": 0},
                 "revenue_per_customer": {"revenue": 5, "customers": 0},
                 "capacity_utilization": {"used": 5, "capacity": 0}, "expense_ratio": {"expenses": 5, "revenue": 0}}
        for name, args in cases.items():
            with self.subTest(tool=name):
                out = run(name, args)
                self.assertEqual(list(out), ["error"])

    def test_ratios_over_negative_revenue_are_not_meaningful(self):
        for name, args in {"profit_margin": {"revenue": -100, "expenses": 5}, "gross_margin": {"revenue": -100, "cogs": 5},
                           "labor_cost_percent": {"labor_cost": 5, "revenue": -100},
                           "expense_ratio": {"expenses": 5, "revenue": -100}}.items():
            with self.subTest(tool=name):
                self.assertIn("negative", run(name, args)["error"])
        # the plain differences still work with negatives (refunds and credits)
        self.assertEqual(run("profit", {"revenue": -100, "expenses": 5}), {"profit": -105.0})
        self.assertEqual(run("profit_margin", {"revenue": 100, "expenses": 130}), {"profit_margin_percent": -30.0})

    def test_bad_inputs_return_errors_not_exceptions(self):
        for args in ({}, {"revenue": "100", "expenses": 5}, {"revenue": None, "expenses": 5},
                     {"revenue": True, "expenses": 5}, {"revenue": float("nan"), "expenses": 5},
                     {"revenue": math.inf, "expenses": 5}, "not a dict", None):
            with self.subTest(args=args):
                self.assertIn("error", run("profit", args))
        self.assertIn("error", run("no_such_tool", {}))

    def test_every_tool_has_a_matching_spec(self):
        self.assertEqual({s["name"] for s in calc_tools.TOOL_SPECS}, set(calc_tools.TOOLS))
        for spec in calc_tools.TOOL_SPECS:
            props = spec["input_schema"]["properties"]
            self.assertEqual(set(props), set(spec["input_schema"]["required"]))
            # calling with every declared argument must not raise "missing"
            out = run(spec["name"], {k: 10 for k in props})
            self.assertNotIn("is missing", str(out.get("error", "")))


def dataset(rows: list[dict]):
    return build_dataset(pd.DataFrame(rows).astype(str), name="t", source="memory")


DATA = [
    {"period": "2026-01", "entity": "A", "revenue": "100000", "expenses": "80000", "headcount": "10",
     "labor_hours": "400", "units_output": "1000"},
    {"period": "2026-02", "entity": "A", "revenue": "120000", "expenses": "110000", "headcount": "10",
     "labor_hours": "500", "units_output": "1000"},
]


class KpiEngineTests(unittest.TestCase):
    def test_known_values(self):
        e = kpis.compute_kpis(dataset(DATA)).entities[0]
        jan, feb = (cells for _, cells in e.periods)
        self.assertEqual(jan["profit"].value, 20000.0)
        self.assertEqual(feb["profit"].value, 10000.0)
        self.assertEqual(jan["profit_margin_percent"].value, 20.0)
        self.assertEqual(feb["profit_margin_percent"].value, 8.33)
        self.assertEqual(jan["revenue_per_employee"].value, 10000.0)
        self.assertEqual(jan["units_per_labor_hour"].value, 2.5)
        self.assertEqual(feb["units_per_labor_hour"].value, 2.0)
        self.assertEqual(e.growth["revenue_change_latest_percent"].value, 20.0)
        self.assertEqual(e.growth["expenses_change_latest_percent"].value, 37.5)
        self.assertEqual(e.growth["profit_change_latest_percent"].value, -50.0)
        self.assertEqual(e.totals["profit"].value, 30000.0)
        self.assertEqual(e.totals["profit_margin_percent"].value, 13.64)
        self.assertEqual(e.totals["revenue_per_employee"].value, 22000.0)     # total revenue / average headcount

    def test_values_match_the_calc_tools_exactly(self):
        e = kpis.compute_kpis(dataset(DATA)).entities[0]
        _, cells = e.periods[1]
        self.assertEqual(cells["profit_margin_percent"].value,
                         run("profit_margin", {"revenue": 120000, "expenses": 110000})["profit_margin_percent"])

    def test_missing_inputs_are_not_calculable_and_never_invented(self):
        e = kpis.compute_kpis(dataset(DATA)).entities[0]
        _, cells = e.periods[0]
        for key in ("gross_profit", "labor_cost_percent", "revenue_variance", "capacity_utilization_percent"):
            with self.subTest(metric=key):
                self.assertIsNone(cells[key].value)
                self.assertIn("not provided", cells[key].reason)

    def test_blank_cell_blocks_only_that_period(self):
        rows = [dict(r) for r in DATA]
        rows[0]["expenses"] = ""
        e = kpis.compute_kpis(dataset(rows)).entities[0]
        self.assertIsNone(e.periods[0][1]["profit"].value)
        self.assertIn("blank or invalid", e.periods[0][1]["profit"].reason)
        self.assertEqual(e.periods[1][1]["profit"].value, 10000.0)
        self.assertIsNone(e.totals["profit"].value)                           # a total needs every period
        self.assertIsNone(e.growth["profit_change_overall_percent"].value)    # and so does first-to-last growth

    def test_zero_denominator_is_not_calculable(self):
        e = kpis.compute_kpis(dataset([{"period": "2026-01", "revenue": "0", "expenses": "10"}])).entities[0]
        cell = e.periods[0][1]["profit_margin_percent"]
        self.assertIsNone(cell.value)
        self.assertIn("zero", cell.reason)
        self.assertEqual(e.periods[0][1]["profit"].value, -10.0)

    def test_growth_requires_consecutive_periods(self):
        rows = [{"period": "2026-01", "revenue": "100", "expenses": "50"}, {"period": "2026-04", "revenue": "150", "expenses": "60"}]
        e = kpis.compute_kpis(dataset(rows)).entities[0]
        self.assertIsNone(e.growth["revenue_change_latest_percent"].value)
        self.assertIn("not consecutive", e.growth["revenue_change_latest_percent"].reason)
        self.assertEqual(e.growth["revenue_change_overall_percent"].value, 50.0)

    def test_single_period_has_no_growth(self):
        e = kpis.compute_kpis(dataset([{"period": "2026-01", "revenue": "100", "expenses": "50"}])).entities[0]
        self.assertEqual(e.growth, {})

    def test_consolidated_view_sums_entities(self):
        rows = [{"period": "2026-01", "entity": "A", "revenue": "100", "expenses": "60"},
                {"period": "2026-01", "entity": "B", "revenue": "300", "expenses": "200"}]
        report = kpis.compute_kpis(dataset(rows))
        self.assertEqual([e.name for e in report.entities], ["A", "B", kpis.CONSOLIDATED])
        total = report.entities[2].periods[0][1]
        self.assertEqual(total["profit"].value, 140.0)
        self.assertEqual(total["profit_margin_percent"].value, 35.0)

    def test_consolidated_skips_a_field_missing_for_any_entity(self):
        rows = [{"period": "2026-01", "entity": "A", "revenue": "100", "expenses": "60"},
                {"period": "2026-01", "entity": "B", "revenue": "300", "expenses": ""}]
        total = kpis.compute_kpis(dataset(rows)).entities[2].periods[0][1]
        self.assertIsNone(total["profit"].value)

    def test_unusable_dataset_is_refused(self):
        with self.assertRaises(ValueError):
            kpis.compute_kpis(dataset([{"revenue": "1"}]))

    def test_consolidated_ratios_are_recomputed_not_averaged(self):
        # A: revenue 100, expenses 50 (margin 50%); B: revenue 900, expenses 810 (margin 10%).
        # Averaging the margins would give 30%; the correct consolidated margin is 140 / 1000 = 14%.
        rows = [{"period": "2026-01", "entity": "A", "revenue": "100", "expenses": "50"},
                {"period": "2026-01", "entity": "B", "revenue": "900", "expenses": "810"}]
        report = kpis.compute_kpis(dataset(rows))
        consolidated = report.entities[2]
        self.assertEqual(consolidated.periods[0][1]["profit_margin_percent"].value, 14.0)
        self.assertEqual(consolidated.totals["profit_margin_percent"].value, 14.0)

    def test_headcount_is_summed_across_entities_but_averaged_across_periods(self):
        rows = [{"period": p, "entity": e, "revenue": "1200", "expenses": "100", "headcount": h}
                for p, e, h in (("2026-01", "A", "10"), ("2026-01", "B", "5"),
                                ("2026-02", "A", "10"), ("2026-02", "B", "9"))]
        consolidated = kpis.compute_kpis(dataset(rows)).entities[2]
        self.assertEqual(consolidated.periods[0][1]["revenue_per_employee"].value, round(2400 / 15, 2))       # 10 + 5 people
        self.assertEqual(consolidated.periods[1][1]["revenue_per_employee"].value, round(2400 / 19, 2))
        # all-period total: total revenue / AVERAGE headcount of (15, 19) = 17, never the sum 34
        self.assertEqual(consolidated.totals["revenue_per_employee"].value, round(4800 / 17, 2))
        entity_a = kpis.compute_kpis(dataset(rows)).entities[0]
        self.assertEqual(entity_a.totals["revenue_per_employee"].value, 2400 / 10)                  # avg(10, 10) = 10

    def test_utilization_total_is_weighted_by_capacity(self):
        rows = [{"period": "2026-01", "revenue": "1", "customers": "10", "capacity": "100"},
                {"period": "2026-02", "revenue": "1", "customers": "90", "capacity": "900"},
                {"period": "2026-03", "revenue": "1", "customers": "50", "capacity": "500"}]
        e = kpis.compute_kpis(dataset(rows)).entities[0]
        self.assertEqual(e.totals["capacity_utilization_percent"].value, 10.0)     # 150 / 1500, not a mean of period rates

    def test_percent_change_from_zero_or_negative_base_is_not_calculated(self):
        rows = [{"period": "2026-01", "revenue": "100", "expenses": "150"}, {"period": "2026-02", "revenue": "100", "expenses": "120"}]
        e = kpis.compute_kpis(dataset(rows)).entities[0]       # profit goes from -50 to -20: not "+60%"
        cell = e.growth["profit_change_latest_percent"]
        self.assertIsNone(cell.value)
        self.assertIn("zero or negative", cell.reason)
        self.assertEqual(e.growth["revenue_change_latest_percent"].value, 0.0)

    def test_negative_revenue_gives_no_margin_but_keeps_profit(self):
        e = kpis.compute_kpis(dataset([{"period": "2026-01", "revenue": "-100", "expenses": "20"}])).entities[0]
        cells = e.periods[0][1]
        self.assertEqual(cells["profit"].value, -120.0)
        self.assertIsNone(cells["profit_margin_percent"].value)
        self.assertIn("negative", cells["profit_margin_percent"].reason)

    def test_gapped_periods_get_a_totals_note(self):
        rows = [{"period": "2026-01", "revenue": "1"}, {"period": "2026-04", "revenue": "1"}]
        self.assertTrue(any("missing" in n for n in kpis.compute_kpis(dataset(rows)).entities[0].notes))

    def test_text_and_log_entry(self):
        report = kpis.compute_kpis(dataset(DATA))
        text = report.to_text()
        for expected in ("DATASET:", "FIELDS NOT PROVIDED:", "DATA QUALITY", "=== A ===", "NOT CALCULABLE:", "2026-02"):
            self.assertIn(expected, text)
        entry = report.to_log_entries()[0]
        self.assertEqual(entry["tool"], "python_kpi_engine")
        self.assertEqual(entry["result"]["A"]["periods"]["2026-01"]["profit"], 20000.0)
        self.assertNotIn("gross_profit", entry["result"]["A"]["periods"]["2026-01"])    # only real values are logged


if __name__ == "__main__":
    unittest.main(verbosity=2)
