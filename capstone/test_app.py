"""Offline tests of the Streamlit dashboard using Streamlit's headless test harness. The AI call is always mocked:
these tests make no API calls and write nothing to capstone/runs/ (the log and approvals files are redirected).

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B capstone\\test_app.py
"""

from __future__ import annotations

import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
logging.disable(logging.CRITICAL)

from streamlit.testing.v1 import AppTest  # noqa: E402

import agents  # noqa: E402
import analyst  # noqa: E402
import runlog  # noqa: E402
from services import approvals, datasets  # noqa: E402
from services import context as run_context  # noqa: E402
from ui import page_ai, state  # noqa: E402

APP = str(HERE / "app.py")
REAL_RUNS = HERE / "runs"
LABELS = list(datasets.SAMPLES)


def fake_result(report: dict | None = None, ts: str = "2026-01-01T10:00:00") -> analyst.AnalysisResult:
    report = report or {"executive_summary": "Lakeside margin trails Downtown.", "findings": ["Finding one costs $5."],
                        "calculations": [{"metric": "margin", "inputs": "a", "result": "8.48%"}],
                        "recommendations": ["Review labor scheduling."], "limitations": ["One year of data."],
                        "approval_status": analyst.APPROVAL_PENDING}
    return analyst.AnalysisResult(report, "claude-haiku-5-5", 46805, 16976, 73.0,
                                  {"qa_reviewer": {"calls": 1, "input_tokens": 1, "output_tokens": 1}}, "req", ts)


def app_module_pages() -> list[str]:
    """The page names registered in app.py (parsed, so importing it does not start the dashboard)."""
    import ast
    tree = ast.parse((HERE / "app.py").read_text(encoding="utf-8"))
    pages = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PAGES")
    return [k.value for k in pages.value.keys]


class AppCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        key = tmp / "fake-key-file.txt"
        key.write_text("not a real key", encoding="utf-8")
        self.calls: list[dict] = []

        def fake_analyze(request, **kw):
            self.calls.append({"request": request, **kw})
            return fake_result()

        patches = [mock.patch.object(runlog, "LOG_PATH", tmp / "log.jsonl"),
                   mock.patch.object(approvals, "APPROVALS_PATH", tmp / "approvals.jsonl"),
                   mock.patch.object(run_context, "CONTEXT_PATH", tmp / "analysis_context.jsonl"),
                   mock.patch.object(agents, "KEY_PATH", key),
                   mock.patch.object(analyst, "analyze_detailed", side_effect=fake_analyze)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.before = {p: p.read_bytes() for p in REAL_RUNS.glob("*.jsonl")}
        self.addCleanup(self.assert_real_files_untouched)

    def assert_real_files_untouched(self):
        after = {p: p.read_bytes() for p in REAL_RUNS.glob("*.jsonl")}
        self.assertEqual(after, self.before, "a test modified a real file in capstone/runs/")

    def app(self, nav: str, label: str | None = None) -> AppTest:
        at = AppTest.from_file(APP, default_timeout=60)
        at.session_state["nav_request"] = nav
        if label:
            at.session_state["dataset"] = datasets.load_sample(label)
            at.session_state["dataset_label"] = label
            at.session_state["dataset_id"] = 1
            at.session_state["company_name"] = state.company_from_label(label)
        return at.run()

    def assert_clean(self, at: AppTest, msg: str = ""):
        self.assertEqual([str(e.value)[:200] for e in at.exception], [], msg)


class NavigationAndRenderingTests(AppCase):
    def test_there_are_exactly_the_eight_required_sections(self):
        self.assertEqual(state.SECTIONS, ["Executive Overview", "Data Management", "Financial Analysis",
                                          "Operational Analysis", "AI Business Analyst", "Executive Reports",
                                          "Analysis History", "Settings & Methodology"])
        at = self.app(state.SECTIONS[0])
        from ui import navigation                                  # native sidebar navigation, in the same order
        self.assertEqual(navigation.SECTIONS, state.SECTIONS)
        self.assertEqual(list(app_module_pages()), state.SECTIONS)

    def test_every_page_renders_without_data(self):
        for nav in state.SECTIONS:
            with self.subTest(nav=nav):
                self.assert_clean(self.app(nav))

    def test_every_page_renders_with_every_sample(self):
        for label in LABELS:
            for nav in state.SECTIONS:
                with self.subTest(label=label[:12], nav=nav):
                    self.assert_clean(self.app(nav, label))
        self.assertEqual(self.calls, [])                       # looking at pages never calls the AI

    def test_dashboards_show_kpis_and_charts(self):
        at = self.app("Executive Overview", LABELS[0])
        html = " ".join(m.value for m in at.markdown)
        for label in ("Net Profit", "Profit Margin", "Total Revenue"):
            self.assertIn(label, html)
        self.assertEqual(len(at.get("plotly_chart")), 2)
        self.assertEqual(len(self.app("Financial Analysis", LABELS[0]).get("plotly_chart")), 6)

    def test_empty_state_offers_a_way_to_load_data(self):
        at = self.app("Executive Overview")
        self.assertIn("quick_" + LABELS[0], [b.key for b in at.button])
        at.button(key="quick_" + LABELS[0]).click().run()
        self.assert_clean(at)
        self.assertIsNotNone(at.session_state["dataset"])


class FilterTests(AppCase):
    def test_entity_filter_changes_the_kpis_and_charts(self):
        at = self.app("Financial Analysis", LABELS[0])
        full = " ".join(m.value for m in at.markdown)
        at.multiselect(key="flt_entities_1").set_value(["Lakeside"]).run()
        self.assert_clean(at)
        one = " ".join(m.value for m in at.markdown)
        self.assertNotEqual(full, one)
        self.assertIn("<span>Lakeside</span>", " ".join(m.value for m in at.markdown))      # context bar

    def test_period_filter(self):
        at = self.app("Executive Overview", LABELS[0])
        at.select_slider(key="flt_periods_1").set_value(("2025-03", "2025-05")).run()
        self.assert_clean(at)
        self.assertIn("2025-03 to 2025-05 (3 periods)", " ".join(m.value for m in at.markdown))

    def test_filters_that_leave_nothing_do_not_crash(self):
        at = self.app("Executive Overview", LABELS[0])
        at.multiselect(key="flt_entities_1").set_value([]).run()
        self.assert_clean(at)


class DataManagementTests(AppCase):
    def test_loading_a_sample_sets_the_dataset(self):
        at = self.app("Data Management")
        at.button(key=f"load_{LABELS[2]}").click().run()
        self.assert_clean(at)
        self.assertEqual(at.session_state["dataset_label"], LABELS[2])
        self.assertTrue(at.session_state["dataset"].usable)

    def test_validation_results_are_shown(self):
        at = self.app("Data Management", LABELS[2])
        text = " ".join(w.value for w in list(at.warning) + list(at.info))
        self.assertIn("headcount", text)                              # the blank headcount cells in the Excel sample

    def test_unusable_manual_data_is_reported_not_crashed(self):
        at = self.app("Data Management")
        at.button(key="use_manual").click().run()
        self.assert_clean(at)
        self.assertFalse(at.session_state["dataset"].usable)


class AiAnalystTests(AppCase):
    def test_the_ai_is_never_called_without_a_click(self):
        at = self.app("AI Business Analyst", LABELS[0])
        self.assert_clean(at)
        self.assertEqual(self.calls, [])
        at.selectbox(key="model").select("claude-sonnet-5").run()      # changing options does not run anything either
        at.text_area(key="ai_question").set_value("Why?").run()
        self.assertEqual(self.calls, [])

    def test_the_button_runs_one_analysis_and_shows_the_result(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.radio(key="ai_mode").set_value(page_ai.FOCUSED).run()
        at.multiselect(key="ai_categories").set_value(["Profitability"]).run()
        at.text_area(key="ai_question").set_value("Which store needs attention?")
        at.selectbox(key="model").select("claude-sonnet-5")
        at.button(key="run_ai").click().run()
        self.assert_clean(at)
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call["request"], "Which store needs attention?")
        self.assertEqual(call["categories"], ["Profitability"])
        self.assertTrue(call["data"].usable)
        self.assertEqual(agents.MODEL, "claude-sonnet-5")
        text = " ".join(m.value for m in at.markdown)
        self.assertIn("Lakeside margin trails Downtown.", text)
        self.assertIn("DRAFT", text)                                   # pending human approval
        self.assertEqual(len(at.session_state["results"]), 1)
        self.assertIn("Estimated cost", " ".join(m.label for m in at.metric))
        self.assertIn("$0.0132", " ".join(m.value for m in at.metric))

    def test_the_run_uses_the_filtered_view(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.multiselect(key="flt_entities_1").set_value(["Downtown"]).run()
        at.button(key="run_ai").click().run()
        self.assertEqual(self.calls[0]["data"].entities, ["Downtown"])

    def test_free_text_without_data(self):
        at = self.app("AI Business Analyst")
        self.assertTrue(at.button(key="run_ai").disabled)              # nothing to analyze yet
        at.text_area(key="ai_question").set_value("Revenue $100 expenses $80").run()
        self.assertFalse(at.button(key="run_ai").disabled)
        at.button(key="run_ai").click().run()
        self.assertIsNone(self.calls[0]["data"])

    def test_missing_api_key_disables_the_button(self):
        with mock.patch.object(agents, "KEY_PATH", Path(self._tmp.name) / "absent.txt"):
            at = self.app("AI Business Analyst", LABELS[0])
        self.assertTrue(at.button(key="run_ai").disabled)
        self.assertIn("API key", " ".join(e.value for e in at.error))

    def test_analysis_errors_are_shown_cleanly(self):
        with mock.patch.object(analyst, "analyze_detailed", side_effect=agents.AnalysisError("rate limited")):
            at = self.app("AI Business Analyst", LABELS[0])
            at.button(key="run_ai").click().run()
        self.assert_clean(at)
        self.assertIn("rate limited", " ".join(e.value for e in at.error))
        self.assertEqual(at.session_state["results"], [])

    def test_stale_results_are_flagged_when_the_scope_changes(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        at.multiselect(key="flt_entities_1").set_value(["Lakeside"]).run()
        self.assertIn("filters have changed", " ".join(m.value for m in at.markdown))


class ReviewWorkflowTests(AppCase):
    def run_one(self) -> AppTest:
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        return at

    def key(self, at, prefix: str) -> str:
        return next(w.key for w in list(at.text_input) + list(at.text_area) + list(at.checkbox)
                    if w.key and w.key.startswith(prefix))

    def test_disclosure_is_shown_and_status_starts_as_draft(self):
        at = self.run_one()
        self.assertIn("not authenticated", " ".join(i.value for i in at.info))
        self.assertIn("DRAFT", " ".join(m.value for m in at.markdown))

    def test_approval_requires_the_confirmation_and_a_name(self):
        at = self.run_one()
        at.text_input(key=self.key(at, "rv_name_")).set_value("Pat Lee")
        buttons = [b for b in at.button if b.label == "Approve report"]
        buttons[0].click().run()
        self.assertIn("Tick the confirmation", " ".join(e.value for e in at.error))
        self.assertEqual(approvals.read_decisions(), [])

    def test_a_signed_off_report_is_recorded_separately_and_shown_as_approved(self):
        at = self.run_one()
        at.text_input(key=self.key(at, "rv_name_")).set_value("Pat Lee")
        at.checkbox(key=self.key(at, "rv_ack_")).check()
        [b for b in at.button if b.label == "Approve report"][0].click().run()
        self.assert_clean(at)
        decisions = approvals.read_decisions()
        self.assertEqual(len(decisions), 1)
        self.assertEqual((decisions[0]["reviewer"], decisions[0]["decision"], decisions[0]["reviewer_authenticated"]),
                         ("Pat Lee", "APPROVED", False))
        self.assertIn("Approved by Pat Lee", " ".join(m.value for m in at.markdown))
        report = at.session_state["results"][0]["result"].report
        self.assertEqual(report["approval_status"], analyst.APPROVAL_PENDING)    # the report itself never changes

    def test_blocked_placeholder_reports_cannot_be_signed_off(self):
        blocked = analyst.enforce_human_approval({"approval_status": "APPROVED"})
        with mock.patch.object(analyst, "analyze_detailed", return_value=fake_result(blocked)):
            at = self.app("AI Business Analyst", LABELS[0])
            at.button(key="run_ai").click().run()
        self.assert_clean(at)
        self.assertEqual([b for b in at.button if b.label == "Approve report"], [])
        self.assertIn("nothing to approve", " ".join(w.value for w in at.warning))


class ReportsAndHistoryTests(AppCase):
    def test_reports_page_offers_session_and_logged_runs(self):
        at = self.app("AI Business Analyst", LABELS[0])
        at.button(key="run_ai").click().run()
        at.session_state["nav_request"] = "Executive Reports"
        at.run()
        self.assert_clean(at)
        labels = at.selectbox(key="report_pick").options
        self.assertTrue(labels[0].startswith("This session"))
        self.assertEqual(len(at.get("download_button")), 3)
        self.assertIn("Executive Summary", " ".join(m.value for m in at.markdown))

    def test_reports_page_without_any_analysis(self):
        at = self.app("Executive Reports", LABELS[0])
        self.assertIn("No completed analyses", " ".join(i.value for i in at.info))

    def test_history_lists_runs_from_the_log(self):
        import json
        log = runlog.LOG_PATH
        log.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"timestamp": "2026-01-01T10:00:00", "model": "claude-haiku-5-5", "input": "x", "seconds": 5.0,
                 "output": json.dumps(fake_result().report), "input_tokens": 1000, "output_tokens": 500},
                {"timestamp": "2026-01-01T11:00:00", "model": "claude-haiku-5-5", "input": "x", "seconds": 5.0,
                 "output": "AnalysisError: boom", "input_tokens": 100, "output_tokens": 0}]
        log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        at = self.app("Analysis History")
        self.assert_clean(at)
        import re
        cards = dict(re.findall(r"bq-kpi-label'>([^<]+)</div><div class='bq-kpi-value'>([^<]+)<",
                                " ".join(m.value for m in at.markdown)))
        self.assertEqual((cards["Total Runs"], cards["Completed Executions"], cards["Failed Executions"],
                          cards["Distinct Requests"]), ("2", "1", "1", "1"))
        at.selectbox(key="hist_pick").select("2026-01-01T11:00:00 · Request: x").run()
        self.assertIn("This run failed: AnalysisError: boom", " ".join(e.value for e in at.error))
        self.assertEqual(self.app("Executive Reports").selectbox(key="report_pick").options,
                         ["Run log · 2026-01-01T10:00:00 · Claude Haiku 5.5 · Request: x"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
