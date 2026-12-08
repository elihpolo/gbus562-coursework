"""Offline tests for the dashboard's service layer: dataset sources, filters, categories, costing, run history,
review sign-offs and report exports. No API calls; nothing is written outside temporary folders.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B capstone\\test_services.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import agents  # noqa: E402
import analyst  # noqa: E402
import data_loader  # noqa: E402
import kpis  # noqa: E402
from services import approvals, costing, datasets, filtering, formatting, history, reporting, summary  # noqa: E402
from test_pipeline import RETAIL, Harness, model_report  # noqa: E402

RETAIL_LABEL = next(k for k in datasets.SAMPLES if k.startswith("Retail"))
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5": (2.00, 10.00)}


def good_report(**extra) -> dict:
    return {**model_report(), **extra}


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)


class DatasetSourceTests(unittest.TestCase):
    def test_every_sample_loads_and_is_usable(self):
        for label in datasets.SAMPLES:
            with self.subTest(label=label):
                ds = datasets.load_sample(label)
                self.assertTrue(ds.usable)
                self.assertEqual(ds.errors(), [])
        with self.assertRaises(KeyError):
            datasets.load_sample("nope")

    def test_suggested_mapping_uses_aliases_and_ignores_unknowns_and_repeats(self):
        m = datasets.suggest_mapping(["Month", "Store", "Net Sales", "Sales", "Notes"])
        self.assertEqual(m, {"Month": "period", "Store": "entity", "Net Sales": "revenue",
                             "Sales": datasets.IGNORE, "Notes": datasets.IGNORE})

    def test_apply_mapping_renames_and_drops_columns(self):
        raw = pd.DataFrame({"When": ["2026-01", "2026-02"], "Money in": ["100", "120"], "Money out": ["80", "90"],
                            "Comment": ["a", "b"]})
        ds = datasets.apply_mapping(raw, {"When": "period", "Money in": "revenue", "Money out": "expenses",
                                          "Comment": datasets.IGNORE}, "x", "x.csv")
        self.assertTrue(ds.usable)
        self.assertEqual(ds.numeric_present, ["revenue", "expenses"])
        self.assertEqual(list(ds.frame["revenue"]), [100.0, 120.0])

    def test_apply_mapping_rejects_two_columns_for_one_field(self):
        raw = pd.DataFrame({"a": ["2026-01"], "b": ["1"], "c": ["2"]})
        with self.assertRaises(ValueError):
            datasets.apply_mapping(raw, {"a": "period", "b": "revenue", "c": "revenue"}, "x", "x")

    def test_unmapped_period_gives_an_unusable_dataset_not_a_crash(self):
        raw = pd.DataFrame({"a": ["2026-01"], "b": ["1"]})
        ds = datasets.apply_mapping(raw, {"a": datasets.IGNORE, "b": "revenue"}, "x", "x")
        self.assertFalse(ds.usable)

    def test_manual_entry_keeps_blanks_missing_and_skips_empty_rows(self):
        df = datasets.blank_manual_frame(4)
        df.loc[0, ["period", "entity", "revenue", "expenses"]] = ["2026-01", "Shop", 100.0, 60.0]
        df.loc[1, ["period", "entity", "revenue"]] = ["2026-02", "Shop", 110.0]      # expenses left blank
        ds = datasets.dataset_from_manual(df)
        self.assertEqual(len(ds.frame), 2)                                           # the two empty rows are skipped
        self.assertTrue(pd.isna(ds.frame["expenses"].iloc[1]))
        self.assertEqual(ds.source, "manual entry")
        self.assertIn("missing_values", {i.code for i in ds.issues})

    def test_manual_entry_with_nothing_is_unusable(self):
        self.assertFalse(datasets.dataset_from_manual(datasets.blank_manual_frame(3)).usable)

    def test_template_csv_loads_cleanly(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            path.write_text(datasets.template_csv(), encoding="utf-8")
            ds = data_loader.load_dataset(path)
        self.assertTrue(ds.usable)
        self.assertEqual(ds.errors(), [])

    def test_upload_of_file_objects(self):
        import io
        raw, label = data_loader.read_upload(io.BytesIO(b"period,revenue\n2026-01,5\n"), "up.csv")
        self.assertEqual((len(raw), label), (1, "up.csv"))
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            pd.DataFrame({"period": ["2026-01"], "revenue": [5]}).to_excel(w, sheet_name="S1", index=False)
        self.assertEqual(data_loader.excel_sheet_names(buf), ["S1"])
        raw, label = data_loader.read_upload(buf, "up.xlsx", "S1")
        self.assertEqual(label, "up.xlsx[S1]")
        with self.assertRaises(data_loader.DataError):
            data_loader.read_upload(io.BytesIO(b"x"), "up.pdf")


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.ds = datasets.load_sample(RETAIL_LABEL)

    def test_periods_are_chronological(self):
        p = filtering.periods_of(self.ds)
        self.assertEqual((p[0], p[-1], len(p)), ("2025-01", "2025-12", 12))

    def test_entity_and_period_filters(self):
        v = filtering.filter_dataset(self.ds, ["Lakeside"], "2025-03", "2025-06")
        self.assertEqual(v.entities, ["Lakeside"])
        self.assertEqual(filtering.periods_of(v), ["2025-03", "2025-04", "2025-05", "2025-06"])
        self.assertIn("filtered", v.source)
        self.assertEqual(len(self.ds.frame), 24)                           # the original is untouched

    def test_no_filter_returns_equivalent_data(self):
        v = filtering.filter_dataset(self.ds, self.ds.entities, "2025-01", "2025-12")
        self.assertEqual(len(v.frame), 24)
        self.assertNotIn("filtered", v.source)

    def test_filtered_kpis_are_recomputed_not_sliced(self):
        v = filtering.filter_dataset(self.ds, ["Downtown"], "2025-01", "2025-03")
        e = kpis.compute_kpis(v).entities[0]
        rows = self.ds.frame[(self.ds.frame.entity == "Downtown") & (self.ds.frame.period <= "2025-03")]
        self.assertEqual(e.totals["profit"].value, round(float((rows.revenue - rows.expenses).sum()), 2))
        self.assertEqual(len(kpis.compute_kpis(v).entities), 1)            # one entity: no consolidated view

    def test_empty_selection_is_unusable(self):
        self.assertFalse(filtering.filter_dataset(self.ds, [], None, None).usable)
        self.assertFalse(filtering.filter_dataset(self.ds, ["Nobody"], None, None).usable)


class CategoryTests(unittest.TestCase):
    def test_metric_keys(self):
        self.assertIsNone(kpis.metric_keys_for(None))
        self.assertIsNone(kpis.metric_keys_for([]))
        self.assertIsNone(kpis.metric_keys_for(["Profitability", "Process Improvement"]))
        keys = kpis.metric_keys_for(["Budget Performance", "Customer & Capacity"])
        self.assertEqual(set(keys), {"revenue_variance", "revenue_variance_percent", "expense_variance",
                                     "expense_variance_percent", "revenue_per_customer", "capacity_utilization_percent"})
        with self.assertRaises(ValueError):
            kpis.metric_keys_for(["Astrology"])

    def test_text_is_limited_to_the_selected_metrics(self):
        report = kpis.compute_kpis(datasets.load_sample(RETAIL_LABEL))
        full = report.to_text()
        part = report.to_text(metric_keys=kpis.metric_keys_for(["Budget Performance"]))
        self.assertIn("gross_margin_percent", full)
        self.assertNotIn("gross_margin_percent", part)
        self.assertIn("revenue_variance_percent", part)
        self.assertLess(len(part), len(full))
        entry = report.to_log_entries(metric_keys=["profit"])[0]["result"]["Downtown"]
        self.assertEqual(set(entry["periods"]["2025-01"]), {"profit"})

    def test_default_text_is_unchanged_by_the_new_parameter(self):
        report = kpis.compute_kpis(datasets.load_sample(RETAIL_LABEL))
        self.assertEqual(report.to_text(), report.to_text(metric_keys=None))

    def test_categories_reach_the_agents_with_a_focus_line(self):
        h = Harness(log_path=Path(tempfile.mkdtemp()) / "log.jsonl")
        h("Which store?", data=RETAIL, categories=["Budget Performance"])
        req = h.seen["analyst_request"]
        self.assertIn("Focus areas selected by the user: Budget Performance.", req)
        self.assertNotIn("gross_margin_percent", req)
        self.assertIn("revenue_variance_percent", req)

    def test_unknown_category_is_an_analysis_error_before_any_agent_runs(self):
        h = Harness(log_path=Path(tempfile.mkdtemp()) / "log.jsonl")
        with self.assertRaises(agents.AnalysisError):
            h("x", data=RETAIL, categories=["Astrology"])
        self.assertNotIn("analyst_request", h.seen)


class AnalyzeDetailedTests(TempCase):
    def test_returns_report_and_run_details(self):
        res = Harness(log_path=self.dir / "log.jsonl")("Revenue $1 expenses $1", detailed=True)
        self.assertEqual(res.report["approval_status"], analyst.APPROVAL_PENDING)
        self.assertEqual((res.input_tokens, res.output_tokens), (500, 250))
        self.assertEqual(res.model, agents.MODEL)
        self.assertGreaterEqual(res.seconds, 0)
        self.assertEqual(res.run_timestamp, json.loads((self.dir / "log.jsonl").read_text().splitlines()[0])["timestamp"])
        self.assertEqual(set(res.by_agent), {"data_analyst", "operations_analyst", "process_consultant", "qa_reviewer"})

    def test_progress_messages_are_reported(self):
        steps = []
        Harness(log_path=self.dir / "log.jsonl")("Revenue $1 expenses $1", detailed=True, on_step=steps.append)
        self.assertTrue(any("[1/4]" in s for s in steps) and any("[4/4]" in s for s in steps))

    def test_executive_summary_is_optional_and_must_be_text(self):
        agents.check_shape(model_report())                                      # still valid without it
        agents.check_shape({**model_report(), "executive_summary": "Short."})
        with self.assertRaises(ValueError):
            agents.check_shape({**model_report(), "executive_summary": ["not text"]})

    def test_guardrail_placeholder_has_no_executive_summary_and_is_not_reviewable(self):
        blocked = analyst.enforce_human_approval({**model_report("APPROVED"), "executive_summary": "x"})
        self.assertNotIn("executive_summary", blocked)
        self.assertFalse(approvals.can_review(blocked)[0])


class CostingTests(unittest.TestCase):
    def test_cost_matches_prices(self):
        self.assertAlmostEqual(costing.cost_usd("claude-haiku-5-5", 46805, 16976, PRICES), 0.0131685, places=9)
        self.assertAlmostEqual(costing.cost_usd("claude-sonnet-5", 1_000_000, 1_000_000, PRICES), 12.0)
        self.assertIsNone(costing.cost_usd("claude-unknown", 1, 1, PRICES))

    def test_real_price_file_has_both_models(self):
        prices = costing.load_prices()
        self.assertEqual(prices["claude-haiku-5-5"], (0.10, 0.50))
        self.assertEqual(prices["claude-sonnet-5"], (2.00, 10.00))

    def test_estimate_uses_earlier_runs_of_the_same_model(self):
        runs = [{"model": "claude-haiku-5-5", "input": "x STRUCTURED DATA", "output": "{}", "input_tokens": t,
                 "output_tokens": t // 2} for t in (10000, 20000, 30000)]
        runs.append({"model": "claude-sonnet-5", "input": "STRUCTURED DATA", "output": "{}", "input_tokens": 999999,
                     "output_tokens": 999999})
        est = costing.estimate_run("claude-haiku-5-5", runs, PRICES)
        self.assertEqual(est["tokens"], (20000, 10000))
        self.assertIn("3 earlier runs", est["basis"])

    def test_estimate_ignores_failed_and_free_text_runs_and_falls_back(self):
        runs = [{"model": "claude-haiku-5-5", "input": "STRUCTURED DATA", "output": "AnalysisError: boom",
                 "input_tokens": 5, "output_tokens": 5},
                {"model": "claude-haiku-5-5", "input": "free text", "output": "{}", "input_tokens": 5, "output_tokens": 5}]
        est = costing.estimate_run("claude-haiku-5-5", runs, PRICES)
        self.assertEqual(est["tokens"], costing.BASELINE_TOKENS)
        self.assertIsNone(costing.estimate_run("claude-unknown", [], PRICES)["cost"])


class ApprovalTests(TempCase):
    def setUp(self):
        super().setUp()
        self.path = self.dir / "approvals.jsonl"

    def test_signoff_is_recorded_separately_and_never_changes_the_report(self):
        report = good_report()
        before = json.dumps(report, sort_keys=True)
        rec = approvals.record_decision(report, "  Pat  Lee ", approvals.APPROVED, "ok", "2026-01-01T00:00:00", self.path)
        self.assertEqual(json.dumps(report, sort_keys=True), before)
        self.assertEqual(report["approval_status"], analyst.APPROVAL_PENDING)
        self.assertEqual(rec["reviewer"], "Pat Lee")
        self.assertIs(rec["reviewer_authenticated"], False)
        self.assertEqual(list(rec), list(approvals.FIELDS))
        label = approvals.status_label(report, self.path)
        self.assertIn("Approved by Pat Lee", label)
        self.assertIn("not authenticated", label)

    def test_unreviewed_report_is_a_draft(self):
        self.assertIn("DRAFT", approvals.status_label(good_report(), self.path))

    def test_editing_a_report_removes_its_approval(self):
        report = good_report()
        approvals.record_decision(report, "Pat", approvals.APPROVED, path=self.path)
        edited = {**report, "recommendations": report["recommendations"] + ["Buy a yacht."]}
        self.assertIsNotNone(approvals.latest_decision(report, self.path))
        self.assertIsNone(approvals.latest_decision(edited, self.path))
        self.assertIn("DRAFT", approvals.status_label(edited, self.path))

    def test_latest_decision_wins_and_the_log_is_append_only(self):
        report = good_report()
        approvals.record_decision(report, "Pat", approvals.APPROVED, path=self.path)
        first = self.path.read_text().splitlines()[0]
        approvals.record_decision(report, "Sam", approvals.REJECTED, "numbers off", path=self.path)
        lines = self.path.read_text().splitlines()
        self.assertEqual((len(lines), lines[0]), (2, first))
        self.assertIn("Rejected by Sam", approvals.status_label(report, self.path))

    def test_only_genuine_pending_reports_can_be_signed_off(self):
        for bad in (analyst.enforce_human_approval({**model_report("APPROVED")}), model_report("APPROVED"), None,
                    {"findings": []}):
            with self.subTest(bad=bad), self.assertRaises(approvals.ApprovalError):
                approvals.record_decision(bad, "Pat", approvals.APPROVED, path=self.path)
        self.assertFalse(self.path.exists())

    def test_invalid_reviewer_or_decision_is_refused(self):
        for reviewer, decision in (("", approvals.APPROVED), ("   ", approvals.APPROVED), ("x" * 81, approvals.APPROVED),
                                   ("Pat", "MAYBE"), ("Pat", "approved")):
            with self.subTest(reviewer=reviewer[:5], decision=decision), self.assertRaises(approvals.ApprovalError):
                approvals.record_decision(good_report(), reviewer, decision, path=self.path)
        self.assertFalse(self.path.exists())

    def test_damaged_lines_are_ignored(self):
        self.path.write_text("not json\n", encoding="utf-8")
        approvals.record_decision(good_report(), "Pat", approvals.APPROVED, path=self.path)
        self.assertEqual(len(approvals.read_decisions(self.path)), 1)


class HistoryTests(TempCase):
    def write_log(self, *records):
        path = self.dir / "log.jsonl"
        path.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in records) + "\n", encoding="utf-8")
        return path

    def rec(self, output, **kw):
        base = {"timestamp": "2026-01-01T10:00:00", "model": "claude-haiku-5-5", "input": "in", "output": output,
                "input_tokens": 1000, "output_tokens": 500, "seconds": 12.3}
        return {**base, **kw}

    def test_completed_and_failed_runs_are_described(self):
        ok = self.rec(json.dumps(good_report()))
        failed = self.rec("AnalysisError: rate limited", timestamp="2026-01-01T11:00:00")
        rows, bad = history.load_history(self.write_log(ok, failed), self.dir / "none.jsonl")
        self.assertEqual(bad, 0)
        self.assertEqual([r["status"] for r in rows], ["Completed", "Failed"])
        self.assertIsNone(rows[1]["report"])
        self.assertEqual(rows[1]["error"], "AnalysisError: rate limited")
        self.assertAlmostEqual(rows[0]["cost"], (1000 * 0.10 + 500 * 0.50) / 1e6)
        self.assertEqual(rows[0]["review"], "Pending")

    def test_review_decision_shows_in_history(self):
        report = good_report()
        path = self.dir / "a.jsonl"
        approvals.record_decision(report, "Pat", approvals.APPROVED, path=path)
        rows, _ = history.load_history(self.write_log(self.rec(json.dumps(report))), path)
        self.assertEqual(rows[0]["review"], "Approved by Pat")

    def test_damaged_and_incomplete_lines_are_skipped_and_counted(self):
        log = self.write_log(self.rec(json.dumps(good_report())), "{broken", json.dumps({"timestamp": "x"}))
        rows, bad = history.load_history(log, self.dir / "none.jsonl")
        self.assertEqual((len(rows), bad), (1, 2))

    def test_missing_log_is_empty(self):
        self.assertEqual(history.load_runs(self.dir / "nope.jsonl"), ([], 0))


class FormattingAndSummaryTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(formatting.money(-1234.5), "-$1,234")
        self.assertEqual(formatting.percent(12.345), "12.3%")
        self.assertEqual(formatting.metric_value("profit_margin_percent", 8.48), "8.48%")
        self.assertEqual(formatting.metric_value("profit", 312666), "$312,666")
        self.assertEqual(formatting.metric_value("units_per_labor_hour", 3.09), "3.09")
        self.assertEqual(formatting.metric_value("profit", None), "n/a")
        self.assertEqual(formatting.delta_points(10.0, 7.5), "+2.5 pts")

    def test_cards_come_from_the_kpi_engine(self):
        e = kpis.compute_kpis(datasets.load_sample(RETAIL_LABEL)).headline_entity()
        cards = {c.label: c for c in summary.overview_cards(e)}
        self.assertEqual(cards["Net Profit"].value, formatting.money(e.totals["profit"].value))
        self.assertEqual(cards["Total Revenue"].value, formatting.money(e.totals_inputs["revenue"]))
        visible, hidden = summary.split(summary.operational_cards(e))
        self.assertEqual([c.label for c in hidden], ["Capacity Utilization"])          # capacity is not in the retail file
        self.assertTrue(all(c.ok for c in visible))
        self.assertIn("capacity", hidden[0].tip)

    def test_snapshot_and_period_table(self):
        report = kpis.compute_kpis(datasets.load_sample(RETAIL_LABEL))
        self.assertTrue(any(k.startswith("Net Profit") for k, _ in summary.snapshot(report)))
        t = summary.period_table(report.entities[0], summary.FINANCIAL_KEYS)
        self.assertEqual(len(t), 12)
        self.assertIn("Profit ($)", t.columns)


class ChartTests(unittest.TestCase):
    def test_charts_build_for_every_sample(self):
        from ui import charts
        for label in datasets.SAMPLES:
            with self.subTest(label=label):
                report = kpis.compute_kpis(datasets.load_sample(label))
                e = report.headline_entity()
                self.assertIsNotNone(charts.revenue_expense_profit(e))
                self.assertIsNotNone(charts.metric_lines(report, "profit_margin_percent", "t"))
                self.assertIsNotNone(charts.entity_totals(report, "profit", "t"))
                self.assertEqual(charts.entity_options(report)[0], kpis.CONSOLIDATED)

    def test_chart_values_are_the_engine_values(self):
        from ui import charts
        report = kpis.compute_kpis(datasets.load_sample(RETAIL_LABEL))
        e = report.entity("Lakeside")
        fig = charts.revenue_expense_profit(e)
        profit = next(t for t in fig.data if t.name == "Profit")
        self.assertEqual(list(profit.y), [cells["profit"].value for _, cells in e.periods])

    def test_missing_inputs_give_no_chart_not_a_broken_one(self):
        from ui import charts
        ds = data_loader.build_dataset(pd.DataFrame([{"period": "2026-01", "labor_hours": "5"}]))
        report = kpis.compute_kpis(ds)
        self.assertIsNone(charts.revenue_expense_profit(report.entities[0]))
        self.assertIsNone(charts.utilization_heatmap(report))


class ReportExportTests(TempCase):
    def setUp(self):
        super().setUp()
        self.apath = self.dir / "approvals.jsonl"
        self.report = good_report(executive_summary="Margin fell. <b>Act</b> now.",
                                  findings=["Profit fell by $15,000 — “big”.", "<script>x</script>", "A" * 400],
                                  calculations=[{"metric": "profit", "inputs": "a|b", "result": "15000"}])

    def data(self):
        return reporting.build_report_data(self.report, self.apath, dataset="Retail (2 entities)", focus="Profitability",
                                           model="claude-haiku-5-5", input_tokens=1000, output_tokens=500, seconds=12.3,
                                           cost=0.0004, run_timestamp="2026-01-01T10:00:00",
                                           kpis=[("Net Profit", "$100")], data_quality=["[WARNING] x"])

    def test_markdown_has_every_section_and_the_disclosure(self):
        md = reporting.to_markdown(self.data())
        for part in ("# BusinessIQ AI", "DRAFT", "## Executive Summary", "## Key Performance Indicators", "## Findings",
                     "## Calculations", "## Recommendations", "## Limitations", "## Data Quality Notes",
                     "## Run Details", "not authenticated", "claude-haiku-5-5", "$0.0004"):
            self.assertIn(part, md)
        self.assertIn("a\\|b", md)                                           # table cells are escaped

    def test_html_escapes_everything(self):
        out = reporting.to_html(self.data())
        self.assertNotIn("<script>", out)
        self.assertNotIn("<b>Act</b>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertTrue(out.startswith("<!DOCTYPE html>"))

    def test_pdf_is_a_valid_pdf_even_with_unicode_and_long_words(self):
        pdf = reporting.to_pdf(self.data())
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
        self.assertGreater(len(pdf), 1500)

    def test_exports_minimal_report(self):
        rd = reporting.build_report_data({"approval_status": analyst.APPROVAL_PENDING}, self.apath)
        self.assertIn("DRAFT", reporting.to_markdown(rd))
        self.assertTrue(reporting.to_pdf(rd).startswith(b"%PDF"))
        self.assertIn("<html", reporting.to_html(rd))

    def test_exports_follow_the_sign_off_and_ignore_edited_reports(self):
        approvals.record_decision(self.report, "Pat Lee", approvals.APPROVED, path=self.apath)
        self.assertIn("Approved by Pat Lee", reporting.to_markdown(self.data()))
        self.assertIn("not authenticated", reporting.to_html(self.data()))
        self.report = {**self.report, "recommendations": ["Different."]}
        self.assertIn("DRAFT", reporting.to_markdown(self.data()))
        self.assertNotIn("Approved by", reporting.to_markdown(self.data()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
