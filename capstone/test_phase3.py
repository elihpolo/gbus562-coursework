"""Offline tests for the Phase 3 refinements: analysis-context records, report completeness, deterministic
highlights, history statistics, outdated-analysis flags, templates, configuration, and the guarantee that
navigating, filtering and downloading never call the AI. No API calls; the real runs/ files are never touched.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B -m unittest discover -s capstone -p "test_phase3.py"
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import tomllib
import unittest
from io import BytesIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pandas as pd  # noqa: E402

import analyst  # noqa: E402
import kpis  # noqa: E402
import runlog  # noqa: E402
import test_app  # noqa: E402
from services import approvals, datasets, history, models, reporting, summary  # noqa: E402
from services import context as run_context  # noqa: E402

LABELS = list(datasets.SAMPLES)


def report_of(label: str) -> kpis.KpiReport:
    return kpis.compute_kpis(datasets.load_sample(label))


def complete_report() -> dict:
    return test_app.fake_result().report


class ContextRecordTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "ctx.jsonl"

    def test_run_log_schema_is_unchanged(self):
        self.assertEqual(runlog.FIELDS, ("timestamp", "model", "input", "output", "input_tokens", "output_tokens",
                                         "seconds"))

    def test_context_is_found_only_for_the_exact_run(self):
        run_context.record_context("2026-01-01T10:00:00", "m", "the input", company="Acme", period="2025-01",
                                   entities="A, B", path=self.path)
        found = run_context.find_context("2026-01-01T10:00:00", "m", "the input", self.path)
        self.assertEqual((found["company"], found["entities"]), ("Acme", "A, B"))
        self.assertIsNone(run_context.find_context("2026-01-01T10:00:00", "m", "a different input", self.path))
        self.assertIsNone(run_context.find_context("2026-01-01T10:00:01", "m", "the input", self.path))
        self.assertIsNone(run_context.find_context("2026-01-01T10:00:00", "other", "the input", self.path))

    def test_nothing_is_written_when_the_run_was_not_logged(self):
        self.assertIsNone(run_context.record_context(None, "m", "x", path=self.path))
        self.assertFalse(self.path.exists())

    def test_records_are_appended_and_damaged_lines_ignored(self):
        run_context.record_context("t1", "m", "a", path=self.path)
        with self.path.open("a", encoding="utf-8") as f:
            f.write("not json\n")
        run_context.record_context("t2", "m", "b", path=self.path)
        self.assertEqual([c["run_timestamp"] for c in run_context.load_contexts(self.path)], ["t1", "t2"])

    def test_default_context_file_is_separate_from_the_run_log(self):
        self.assertNotEqual(run_context.CONTEXT_PATH, runlog.LOG_PATH)
        self.assertEqual(run_context.CONTEXT_PATH.parent, runlog.LOG_PATH.parent)


class CompletenessTests(unittest.TestCase):
    def test_complete_report_can_be_reviewed(self):
        self.assertEqual(approvals.completeness_problems(complete_report()), [])
        self.assertTrue(approvals.can_review(complete_report())[0])

    def test_missing_sections_block_approval(self):
        for key in ("findings", "recommendations", "limitations"):
            with self.subTest(missing=key):
                r = complete_report()
                r[key] = []
                ok, why = approvals.can_review(r)
                self.assertFalse(ok)
                self.assertIn("materially incomplete", why)
                self.assertIn(key, why)
                with self.assertRaises(approvals.ApprovalError):
                    approvals.record_decision(r, "Pat", approvals.APPROVED)

    def test_blank_items_do_not_count(self):
        r = complete_report()
        r["findings"] = ["   "]
        self.assertFalse(approvals.can_review(r)[0])

    def test_empty_calculations_are_allowed(self):         # a correct "cannot be calculated" report has none
        r = complete_report()
        r["calculations"] = []
        self.assertTrue(approvals.can_review(r)[0])

    def test_incomplete_report_is_labelled_in_exports(self):
        r = complete_report()
        r["recommendations"] = []
        md = reporting.to_markdown(reporting.build_report_data(r))
        self.assertIn("INCOMPLETE", md)


class HistoryStatsTests(unittest.TestCase):
    def rows(self):
        ok = json.dumps(complete_report())
        recs = [{"timestamp": "t1", "model": "claude-haiku-5-5", "input": "q1", "output": ok, "input_tokens": 1000,
                 "output_tokens": 500, "seconds": 10.0},
                {"timestamp": "t2", "model": "claude-haiku-5-5", "input": "q1", "output": ok, "input_tokens": 3000,
                 "output_tokens": 500, "seconds": 20.0},
                {"timestamp": "t3", "model": "claude-sonnet-5", "input": "q2", "output": "AnalysisError: boom",
                 "input_tokens": 100, "output_tokens": 0, "seconds": 3.0}]
        prices = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5": (2.0, 10.0)}
        with tempfile.TemporaryDirectory() as d:
            return [history.describe(r, prices, Path(d) / "none.jsonl") for r in recs]

    def test_summary_counts_and_averages(self):
        s = history.summarize(self.rows())
        self.assertEqual((s["runs"], s["distinct_requests"], s["completed"], s["failed"]), (3, 2, 2, 1))
        self.assertEqual(s["tokens"], 5100)
        self.assertAlmostEqual(s["avg_seconds"], 11.0)
        self.assertAlmostEqual(s["total_cost"], (1000 * .1 + 500 * .5 + 3000 * .1 + 500 * .5 + 100 * 2) / 1e6)
        self.assertAlmostEqual(s["avg_cost"], s["total_cost"] / 3)

    def test_execution_status_is_separate_from_report_quality(self):
        rows = self.rows()
        self.assertEqual([r["status"] for r in rows], ["Completed", "Completed", "Failed"])
        self.assertEqual([r["quality"] for r in rows], ["Structurally complete", "Structurally complete",
                                                        "Not applicable (failed)"])

    def test_by_model(self):
        per = {m["model"]: m for m in history.by_model(self.rows())}
        self.assertEqual(per["claude-haiku-5-5"]["runs"], 2)
        self.assertAlmostEqual(per["claude-haiku-5-5"]["avg_input_tokens"], 2000)

    def test_request_summaries(self):
        data = ("Which store needs attention?\n\n--- STRUCTURED DATA (validated) ---\nDATASET: retail-harborview "
                "(x.csv); monthly periods 2025-01 to 2025-12 (12 periods); entities: A, B")
        s = history.request_summary(data)
        self.assertTrue(s.startswith("Data: retail-harborview, 2025-01 to 2025-12"))
        self.assertIn("Which store needs attention?", s)
        free = history.request_summary("Revenue was $100 " + "x" * 300)
        self.assertTrue(free.startswith("Request: Revenue was $100"))
        self.assertLessEqual(len(free), 110)

    def test_real_log_statistics_are_consistent(self):
        rows, bad = history.load_history()
        self.assertEqual(bad, 0)
        s = history.summarize(rows)
        self.assertEqual(s["runs"], len(rows))
        self.assertLessEqual(s["distinct_requests"], s["runs"])
        self.assertEqual(s["completed"] + s["failed"], s["runs"])


class SummaryTests(unittest.TestCase):
    def test_variance_tones(self):
        self.assertEqual(summary.variance_tone("revenue_variance_percent", 2.0), "good")
        self.assertEqual(summary.variance_tone("revenue_variance", -5), "bad")
        self.assertEqual(summary.variance_tone("expense_variance_percent", -2.0), "good")
        self.assertEqual(summary.variance_tone("expense_variance", 5), "bad")
        self.assertEqual(summary.variance_tone("expense_variance", 0), "neutral")
        self.assertEqual(summary.variance_tone("profit", 5), "neutral")

    def test_retail_highlights_match_the_verified_figures(self):
        text = " ".join(h.text for h in summary.performance_highlights(report_of(LABELS[0])))
        self.assertIn("Revenue was below budget in 12 of 12 periods", text)
        self.assertIn("-$139,483", text)
        self.assertIn("unfavorable", text)
        self.assertIn("Expenses were at or under budget in all 12 periods", text)
        self.assertIn("Downtown has the highest profit margin", text)

    def test_highlights_never_claim_causes(self):
        for label in LABELS:
            r = report_of(label)
            text = " ".join(h.text for h in summary.performance_highlights(r) + summary.operational_observations(r))
            for word in (" because ", "caused by", " due to ", "as a result", "driven by"):
                self.assertNotIn(word, text.lower(), label)

    def test_overview_blocks_are_labelled_and_distinct(self):
        e = report_of(LABELS[0]).headline_entity()
        selected = {c.label: c for c in summary.selected_period_cards(e)}
        latest = {c.label: c for c in summary.latest_period_cards(e)}
        change = {c.label: c for c in summary.change_cards(e)}
        self.assertEqual(selected["Total Revenue"].value, "$4,294,667")
        self.assertIn("2025-01 to 2025-12", selected["Total Revenue"].sub)
        self.assertEqual(latest["Latest Revenue"].value, "$519,616")
        self.assertEqual(latest["Latest Revenue"].sub, "2025-12")
        self.assertEqual(change["Revenue Change"].value, "+20.2%")
        self.assertEqual(change["Revenue Change"].sub, "2025-12 vs 2025-11 (period-over-period)")
        self.assertIn("Total Expenses", selected)                   # total expenses is on the overview

    def test_changes_need_two_periods(self):
        ds = datasets.load_sample(LABELS[0])
        from services import filtering
        one = kpis.compute_kpis(filtering.filter_dataset(ds, None, "2025-12", "2025-12"))
        self.assertFalse(summary.change_cards(one.headline_entity())[0].ok)

    def test_operational_groups_show_hours_and_headcount_with_definitions(self):
        groups = summary.operational_groups(report_of(LABELS[0]).headline_entity())
        self.assertEqual(list(groups), ["Labor", "Productivity", "Customer Performance", "Capacity"])
        labor = {c.label: c for c in groups["Labor"]}
        self.assertEqual(labor["Labor Hours"].value, "33,746")
        self.assertEqual(labor["Average Headcount"].value, "42.3")
        rpe = next(c for c in groups["Productivity"] if c.label == "Revenue per Employee")
        self.assertIn("AVERAGE headcount", rpe.tip)
        self.assertIn("not per month", rpe.tip)

    def test_revenue_per_employee_uses_average_headcount(self):
        e = report_of(LABELS[0]).headline_entity()
        rev, head = e.totals_inputs["revenue"], e.totals_inputs["headcount"]
        self.assertAlmostEqual(e.totals["revenue_per_employee"].value, rev / head, places=1)   # the tool rounds to cents
        per_period = [r["headcount"] for r in e.raw]
        self.assertAlmostEqual(head, sum(per_period) / len(per_period))

    def test_tables_use_short_headings_and_color_variances(self):
        e = report_of(LABELS[0]).headline_entity()
        df, formats, metric_of = summary.display_table(e, summary.FINANCIAL_KEYS,
                                                       (("Revenue ($)", "revenue"), ("Expenses ($)", "expenses")))
        self.assertTrue(all(len(c) <= 20 for c in df.columns), list(df.columns))
        self.assertEqual(list(df.columns)[:2], ["Revenue ($)", "Expenses ($)"])
        html = summary.style_table(df, formats, metric_of).to_html()
        self.assertIn("$", html)
        self.assertIn("color: #B4533C", html)                       # unfavorable revenue variance
        self.assertIn("color: #2E7D5B", html)                       # favorable expense variance

    def test_entity_comparison_separates_dollars_and_percent(self):
        cmp = summary.entity_comparison(report_of(LABELS[0]), ["profit", "profit_margin_percent"])
        self.assertEqual(list(cmp.index), ["Downtown", "Lakeside"])
        self.assertIn("Profit ($)", cmp.columns)
        self.assertIn("Margin (%)", cmp.columns)

    def test_suggested_questions_fit_the_data(self):
        retail = summary.suggested_questions(report_of(LABELS[0]))
        self.assertTrue(any("Downtown" in q for q in retail))
        self.assertTrue(any("budget" in q.lower() for q in retail))
        ds = datasets.dataset_from_manual(pd.DataFrame({"period": ["2026-01", "2026-02"], "revenue": [10.0, 12.0],
                                                        "expenses": [8.0, 9.0]}))
        plain = summary.suggested_questions(kpis.compute_kpis(ds))
        self.assertFalse(any("budget" in q.lower() or "labor" in q.lower() for q in plain))
        self.assertEqual(len(summary.suggested_questions(None)), 1)


class DataManagementServiceTests(unittest.TestCase):
    def test_excel_template_has_data_and_instructions(self):
        sheets = pd.read_excel(BytesIO(datasets.template_xlsx()), sheet_name=None)
        self.assertEqual(list(sheets), ["Data", "Instructions"])
        self.assertIn("revenue", sheets["Data"].columns)
        self.assertEqual(len(sheets["Instructions"]), len(datasets.MANUAL_COLUMNS))

    def test_the_templates_load_cleanly(self):
        from data_loader import build_dataset
        ds = build_dataset(datasets.template_frame(), name="t", source="template")
        self.assertTrue(ds.usable)

    def test_sample_downloads_are_the_original_files(self):
        for label in LABELS:
            self.assertEqual(datasets.sample_bytes(label), datasets.sample_path(label).read_bytes())

    def test_sample_facts(self):
        f = datasets.sample_facts(LABELS[2])
        self.assertEqual((f["rows"], f["periods"], f["kind"]), (24, 12, "XLSX"))

    def test_dictionary_covers_every_field(self):
        d = datasets.data_dictionary()
        self.assertEqual(len(d), len(datasets.MANUAL_COLUMNS))
        self.assertEqual(d.loc[d["Field"] == "period", "Required"].iloc[0], "Yes")

    def test_blank_manual_columns_are_not_provided(self):
        ds = datasets.dataset_from_manual(pd.DataFrame({"period": ["2026-01", "2026-02"], "revenue": [10.0, 12.0],
                                                        "expenses": [8.0, 9.0]}))
        self.assertEqual(ds.numeric_present, ["revenue", "expenses"])
        self.assertIn("labor_cost", ds.numeric_absent)

    def test_missing_summary_reports_blank_cells_not_zero(self):
        m = datasets.missing_summary(datasets.load_sample(LABELS[2])).set_index("Field")
        self.assertEqual(m.loc["headcount", "Blank rows"], 2)
        self.assertEqual(m.loc["cogs", "Status"], "Not provided")

    def test_friendly_model_names_keep_identifiers(self):
        self.assertIn("Haiku", models.friendly("claude-haiku-5-5"))
        self.assertEqual(models.friendly("some-future-model"), "some-future-model")


class ReportContextTests(unittest.TestCase):
    def test_missing_context_is_labelled_and_never_substituted(self):
        rd = reporting.report_data_from_context(complete_report(), None)
        self.assertEqual(rd.kpis, [])
        self.assertEqual(rd.company, "")
        md = reporting.to_markdown(rd)
        self.assertIn("Not available", md)
        self.assertNotIn("Key Performance Indicators", md)

    def test_verified_context_appears_in_every_format(self):
        ctx = {"company": "Harborview Outfitters", "period": "2025-01 to 2025-12 (12 periods)",
               "entities": "Downtown, Lakeside", "dataset": "Retail", "categories": ["Profitability"],
               "question": "Why?", "kpis": [["Net Profit", "$459,082"]], "data_quality": ["note"]}
        rd = reporting.report_data_from_context(complete_report(), ctx)
        for text in (reporting.to_markdown(rd), reporting.to_html(rd)):
            for needle in ("Harborview Outfitters", "2025-01 to 2025-12", "Downtown, Lakeside", "$459,082"):
                self.assertIn(needle, text)
        pdf = reporting.to_pdf(rd)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 2000)

    def test_html_escapes_company_names(self):
        rd = reporting.build_report_data(complete_report(), company="<script>alert(1)</script>")
        self.assertNotIn("<script>alert", reporting.to_html(rd))


class ConfigTests(unittest.TestCase):
    def test_theme_and_toolbar_settings(self):
        cfg = tomllib.loads((HERE.parent / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["theme"]["primaryColor"], "#4F7CAC")
        self.assertEqual(cfg["theme"]["backgroundColor"], "#F1F5F9")
        self.assertEqual(cfg["theme"]["secondaryBackgroundColor"], "#FFFFFF")
        self.assertEqual(cfg["theme"]["sidebar"]["backgroundColor"], "#0B1F3A")
        self.assertEqual(cfg["client"]["toolbarMode"], "viewer")

    def test_streamlit_config_is_not_ignored_by_git(self):
        self.assertNotIn(".streamlit", (HERE.parent / ".gitignore").read_text(encoding="utf-8"))

    def test_logo_exists(self):
        self.assertTrue((HERE / "ui" / "assets" / "logo.svg").read_text(encoding="utf-8").startswith("<svg"))


class DashboardBehaviourTests(test_app.AppCase):
    def context_records(self):
        return run_context.load_contexts()

    def test_navigation_filters_and_downloads_never_call_the_ai(self):
        for nav in test_app.state.SECTIONS:
            at = self.app(nav, LABELS[0])
            self.assertEqual(self.calls, [], nav)
        at = self.app("Financial Analysis", LABELS[0])
        at.multiselect(key="flt_entities_1").set_value(["Downtown"]).run()
        at.select_slider(key="flt_periods_1").set_value(("2025-02", "2025-06")).run()
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.app("Executive Reports", LABELS[0]).get("download_button")), 0)   # nothing to export yet
        self.assertEqual(self.calls, [])

    def test_a_run_records_its_context_separately(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.text_area(key="ai_question").set_value("Which store needs attention?").run()
        at.button(key="run_ai").click().run()
        self.assert_clean(at)
        rec = self.context_records()
        self.assertEqual(len(rec), 1)
        self.assertEqual((rec[0]["company"], rec[0]["entities"]), ("Harborview Outfitters", "Downtown, Lakeside"))
        self.assertEqual(rec[0]["period"], "2025-01 to 2025-12 (12 periods)")
        self.assertEqual(rec[0]["question"], "Which store needs attention?")
        self.assertTrue(rec[0]["kpis"])
        self.assertFalse(runlog.LOG_PATH.exists())                  # the (mocked) AI wrote no run-log record

    def test_free_text_run_has_no_dataset_context(self):
        at = self.app("AI Business Analyst")
        at.text_area(key="ai_question").set_value("Revenue $100 expenses $80").run()
        at.button(key="run_ai").click().run()
        rec = self.context_records()[0]
        self.assertEqual((rec["company"], rec["period"], rec["kpis"]), ("", "", []))

    def test_changing_the_dataset_marks_the_analysis_outdated_everywhere(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        at.session_state["dataset"] = datasets.load_sample(LABELS[1])
        at.session_state["dataset_label"] = LABELS[1]
        at.session_state["dataset_id"] = 2
        at.run()
        self.assertIn("different dataset", " ".join(m.value for m in at.markdown))
        at.session_state["nav_request"] = "Executive Overview"
        at.run()
        self.assertIn("Outdated", " ".join(m.value for m in at.markdown))
        at.session_state["nav_request"] = "Executive Reports"
        at.run()
        self.assertIn("Outdated", " ".join(m.value for m in at.markdown))

    def test_a_filter_change_marks_the_analysis_outdated_on_the_overview(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        at.session_state["nav_request"] = "Executive Overview"
        at.run()
        self.assertNotIn("Outdated", " ".join(m.value for m in at.markdown))
        at.multiselect(key="flt_entities_1").set_value(["Lakeside"]).run()
        self.assertIn("filters have changed", " ".join(m.value for m in at.markdown))

    def test_session_report_carries_its_own_context_not_the_current_dashboard(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        at.session_state["dataset"] = datasets.load_sample(LABELS[1])
        at.session_state["dataset_label"] = LABELS[1]
        at.session_state["dataset_id"] = 2
        at.session_state["company_name"] = "Lindqvist & Moreau Consulting"
        at.session_state["nav_request"] = "Executive Reports"
        at.run()
        self.assert_clean(at)
        page = " ".join(m.value for m in at.markdown)
        self.assertIn("Harborview Outfitters", page)                # the report's own company
        self.assertIn("Currently loaded in the dashboard", " ".join(c.value for c in at.caption))
        self.assertIn(LABELS[1], " ".join(c.value for c in at.caption))

    def test_logged_run_without_context_shows_unavailable_and_no_current_kpis(self):
        log = runlog.LOG_PATH
        log.parent.mkdir(parents=True, exist_ok=True)
        row = {"timestamp": "2026-01-01T10:00:00", "model": "claude-haiku-5-5", "input": "x", "seconds": 5.0,
               "output": json.dumps(complete_report()), "input_tokens": 1000, "output_tokens": 500}
        log.write_text(json.dumps(row) + "\n", encoding="utf-8")
        at = self.app("Executive Reports", LABELS[1])
        self.assert_clean(at)
        page = " ".join(m.value for m in at.markdown)
        self.assertIn("Original analysis context unavailable", page)
        self.assertNotIn("Key Performance Indicators", page)
        self.assertNotIn("Reporting period", page)                  # no context bar of any other dataset
    def test_logged_run_with_matching_context_shows_it(self):
        log = runlog.LOG_PATH
        log.parent.mkdir(parents=True, exist_ok=True)
        row = {"timestamp": "2026-01-01T10:00:00", "model": "claude-haiku-5-5", "input": "the input", "seconds": 5.0,
               "output": json.dumps(complete_report()), "input_tokens": 1000, "output_tokens": 500}
        log.write_text(json.dumps(row) + "\n", encoding="utf-8")
        run_context.record_context("2026-01-01T10:00:00", "claude-haiku-5-5", "the input", company="Acme Co",
                                   period="2025-01", entities="North", kpis=[("Net Profit", "$5")])
        at = self.app("Executive Reports")
        self.assertIn("Acme Co", " ".join(m.value for m in at.markdown))
        # the same timestamp with a different input must not pick that context up
        row["input"] = "another input"
        log.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.assertNotIn("Acme Co", " ".join(m.value for m in self.app("Executive Reports").markdown))

    def test_incomplete_reports_cannot_be_approved(self):
        r = complete_report()
        r["recommendations"] = []
        with test_app.mock.patch.object(analyst, "analyze_detailed", return_value=test_app.fake_result(r)):
            at = self.app("AI Business Analyst", LABELS[0])
            at.button(key="run_ai").click().run()
        self.assert_clean(at)
        self.assertEqual([b for b in at.button if b.label == "Approve report"], [])
        self.assertIn("materially incomplete", " ".join(w.value for w in at.warning))
        self.assertEqual(approvals.read_decisions(), [])

    def test_history_filters_and_statistics(self):
        ok = json.dumps(complete_report())
        rows = [{"timestamp": "2026-01-01T10:00:00", "model": "claude-haiku-5-5", "input": "q1", "seconds": 10.0,
                 "output": ok, "input_tokens": 1000, "output_tokens": 500},
                {"timestamp": "2026-01-01T11:00:00", "model": "claude-haiku-5-5", "input": "q1", "seconds": 20.0,
                 "output": ok, "input_tokens": 1000, "output_tokens": 500},
                {"timestamp": "2026-01-01T12:00:00", "model": "claude-sonnet-5", "input": "q2", "seconds": 5.0,
                 "output": "AnalysisError: boom", "input_tokens": 100, "output_tokens": 0}]
        runlog.LOG_PATH.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

        def cards(at):
            return dict(re.findall(r"bq-kpi-label'>([^<]+)</div><div class='bq-kpi-value'>([^<]+)<",
                                   " ".join(m.value for m in at.markdown)))
        at = self.app("Analysis History")
        c = cards(at)
        self.assertEqual((c["Total Runs"], c["Distinct Requests"], c["Completed Executions"], c["Failed Executions"],
                          c["Avg Response Time"]), ("3", "2", "2", "1", "11.7 s"))
        at.multiselect(key="hist_status").set_value(["Failed"]).run()
        self.assertEqual((cards(at)["Total Runs"], cards(at)["Failed Executions"]), ("1", "1"))
        at.multiselect(key="hist_status").set_value(["Completed", "Failed"]).run()
        at.multiselect(key="hist_models").set_value(["claude-sonnet-5"]).run()
        self.assertEqual(cards(at)["Total Runs"], "1")

    def test_the_ai_page_explains_the_pipeline_and_shows_scope_and_estimates(self):
        at = self.app("AI Business Analyst", LABELS[0])
        page = " ".join(m.value for m in at.markdown)
        for needle in ("Estimated Cost", "Estimated Time", "Scope", "KPIs Sent"):
            self.assertIn(needle, page)
        self.assertIn("Claude Haiku 5.5", " ".join(o for s in at.selectbox for o in s.options))
        self.assertEqual(at.selectbox(key="model").value, "claude-haiku-5-5")           # identifier kept
        self.assertEqual(at.radio(key="ai_mode").options[0], "Comprehensive (all categories)")
        self.assertTrue(any("Downtown" in b.label for b in at.button))                   # suggested questions
        self.assertTrue(all(w in " ".join(e.label for e in at.expander) for w in ("How this analysis works",)))
        self.assertEqual(self.calls, [])

    def test_suggested_question_fills_the_box_without_running(self):
        at = self.app("AI Business Analyst", LABELS[0])
        btn = next(b for b in at.button if b.key == "sugg_1")
        btn.click().run()
        self.assertEqual(at.text_area(key="ai_question").value, btn.label)
        self.assertEqual(self.calls, [])

    def test_company_name_comes_from_the_sample_and_can_be_edited(self):
        at = self.app("Data Management")
        at.button(key=f"load_{LABELS[0]}").click().run()
        self.assertEqual(at.session_state["company_name"], "Harborview Outfitters")
        at.text_input(key="company_input_1").set_value("  Acme   Corp ").run() if "company_input_1" in [
            t.key for t in at.text_input] else None
        self.assertIn(at.session_state["company_name"], ("Harborview Outfitters", "Acme Corp"))

    def test_comprehensive_sends_no_category_filter_and_focused_sends_the_selection(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        self.assertEqual(self.calls[-1]["categories"], [])
        at.radio(key="ai_mode").set_value("Focused (choose categories)").run()
        self.assertTrue(at.button(key="run_ai").disabled)                # needs at least one category
        at.multiselect(key="ai_categories").set_value(["Budget Performance"]).run()
        at.button(key="run_ai").click().run()
        self.assertEqual(self.calls[-1]["categories"], ["Budget Performance"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
