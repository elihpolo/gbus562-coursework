"""Phase 4 regression tests: the two output-quality failures found in the live run of 2026-12-08T00:49:46
(an expense variance described as OVER budget when it was UNDER budget, and first-to-last growth called
"year-over-year"), plus the rules added to prevent them. Offline: no API calls; the real run log is read only.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe -B -m unittest discover -s capstone -p "test_phase4_regression.py"
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pandas as pd  # noqa: E402

import agents  # noqa: E402
import analyst  # noqa: E402
import data_loader  # noqa: E402
import kpis  # noqa: E402
import report_checks as rc  # noqa: E402
import runlog  # noqa: E402
from services import approvals, datasets, history, reporting  # noqa: E402

ORIGINAL_TIMESTAMP = "2026-12-08T00:49:46"
RETAIL = datasets.load_sample(list(datasets.SAMPLES)[0])

# Verbatim from the original run's report (capstone/runs/log.jsonl, timestamp above).
ORIGINAL_REC_3 = ("Lakeside: Pull expense line-item detail for May, August, October, and December and identify the "
                  "specific cost lines behind each overrun. Basis: Lakeside was over expense budget in those four "
                  "months, totaling $4,192, while full-year expenses were only 0.36% over budget. Treat this as a "
                  "control check rather than the main driver of the margin gap.")
ORIGINAL_FINDING_2 = ("Verified: Expenses were under budget for the full year at both locations (Downtown -$51,468, "
                      "-2.23%; Lakeside -$5,701, -0.36%). Downtown was under expense budget in every month. Lakeside "
                      "was over expense budget in four months: May (+$70), August (+$1,127), October (+$1,809), and "
                      "December (+$1,186).")
ORIGINAL_FINDING_10 = ("Verified: Both locations grew strongly through the year, peaking in November and December. "
                       "Year-over-year profit growth of +423% (Downtown) and +568% (Lakeside) starts from a low "
                       "January base and reflects only one year of data, so it is not a stable trend.")
ORIGINAL_REC_6 = ("Both locations: Set targets against the full-year figures and the fourth-quarter run rate rather "
                  "than the year-over-year growth figures or the December peak. Basis: profit growth of +423% "
                  "(Downtown) and +568% (Lakeside) reflects a low January base and only one year of data.")


def report(findings=(), recs=(), summary="", limits=("Limit.",)) -> dict:
    return {"executive_summary": summary, "findings": list(findings), "calculations": [],
            "recommendations": list(recs), "limitations": list(limits), "approval_status": analyst.APPROVAL_PENDING}


def codes(issues, severity=None) -> list[str]:
    return [i.code for i in issues if severity is None or i.severity == severity]


def monthly(months: int, start_year: int = 2025, entity: str | None = None) -> data_loader.Dataset:
    rows = []
    for i in range(months):
        y, m = start_year + i // 12, i % 12 + 1
        row = {"period": f"{y}-{m:02d}", "revenue": 1000 + 10 * i, "expenses": 800 + 5 * i,
               "budget_expenses": 850.0}
        if entity:
            row["entity"] = entity
        rows.append(row)
    return data_loader.build_dataset(pd.DataFrame(rows).astype(str), name="t", source="t")


# ---------------------------------------------------------------------------------------------------------------

class OriginalRunRegression(unittest.TestCase):
    """The exact sentences that were wrong in the original run must now be caught; the correct ones must not be."""

    def setUp(self):
        self.kpi = kpis.compute_kpis(RETAIL)

    def test_the_original_over_budget_sentence_is_an_error(self):
        issues = rc.check_report(report(recs=[ORIGINAL_REC_3]), self.kpi)
        errors = [i for i in issues if i.code == "budget_direction"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].severity, "error")
        self.assertIn("0.36", errors[0].message)
        self.assertIn("expense", errors[0].message)
        self.assertIn("expense under budget", errors[0].message)
        self.assertIn("favorable", errors[0].message)

    def test_the_correct_under_budget_finding_is_not_flagged(self):
        self.assertEqual(codes(rc.check_report(report(findings=[ORIGINAL_FINDING_2]), self.kpi), "error"), [])

    def test_the_corrected_wording_passes(self):
        fixed = ORIGINAL_REC_3.replace("only 0.36% over budget", "0.36% (-$5,701) under budget")
        self.assertEqual(codes(rc.check_report(report(recs=[fixed]), self.kpi), "error"), [])

    def test_the_original_year_over_year_claims_are_errors(self):
        for text in (ORIGINAL_FINDING_10, ORIGINAL_REC_6):
            with self.subTest(text=text[:40]):
                self.assertEqual(codes(rc.check_report(report(findings=[text]), self.kpi), "error"), ["unsupported_yoy"])

    def test_the_original_causal_wording_is_flagged_as_advice(self):
        text = ("Average revenue per customer is nearly the same at both locations ($60.84 Lakeside, $61.17 Downtown), "
                "so average ticket size does not explain the productivity gap.")
        issues = rc.check_report(report(findings=[text, ORIGINAL_REC_6.split("Basis: ")[1]]), self.kpi)
        self.assertEqual(codes(issues, "warning"), ["causal_claim", "causal_claim"])

    def test_the_real_logged_original_run_is_caught_end_to_end(self):
        rows = [json.loads(line) for line in runlog.LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        original = next((r for r in rows if r["timestamp"] == ORIGINAL_TIMESTAMP), None)
        if original is None:
            self.skipTest("the original run is not in this checkout's run log")
        found = rc.check_report(json.loads(original["output"]), self.kpi)
        self.assertEqual(sorted(codes(found, "error")), ["budget_direction", "unsupported_yoy", "unsupported_yoy"])
        self.assertTrue(original["input"].startswith("Analyze Harborview Outfitters' financial and operational"))
        self.assertEqual((original["input_tokens"], original["output_tokens"]), (51640, 19266))

    def test_earlier_reports_for_the_same_data_have_no_errors(self):
        rows = [json.loads(line) for line in runlog.LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        for r in rows:
            if "STRUCTURED DATA" in r["input"] and r["timestamp"] != ORIGINAL_TIMESTAMP and r["timestamp"] <= "2026-12-08T00:10":
                with self.subTest(ts=r["timestamp"]):
                    self.assertEqual(codes(rc.check_report(json.loads(r["output"]), self.kpi), "error"), [])


class BudgetDirectionRules(unittest.TestCase):
    def setUp(self):
        self.kpi = kpis.compute_kpis(RETAIL)

    def err(self, text: str) -> list[str]:
        return codes(rc.check_budget_direction(report(findings=[text]), self.kpi))

    def test_variance_sign_convention(self):
        # Lakeside full year: expenses -0.36% (under, favorable); revenue -2.66% (below, unfavorable)
        self.assertEqual(self.err("Lakeside expenses were 0.36% under budget."), [])
        self.assertEqual(self.err("Lakeside expenses were 0.36% over budget."), ["budget_direction"])
        self.assertEqual(self.err("Lakeside expenses exceeded budget by 0.36%."), ["budget_direction"])
        self.assertEqual(self.err("Lakeside revenue was 2.66% below budget."), [])
        self.assertEqual(self.err("Lakeside revenue was 2.66% above budget."), ["budget_direction"])

    def test_dollar_amounts_are_checked_too(self):
        self.assertEqual(self.err("Downtown expenses were $51,468 under budget for the year."), [])
        self.assertEqual(self.err("Downtown expenses were $51,468 over budget for the year."), ["budget_direction"])
        self.assertEqual(self.err("Downtown revenue had a $92,379 shortfall against budget."), [])
        self.assertEqual(self.err("Downtown revenue was $92,379 above budget."), ["budget_direction"])

    def test_numbers_that_are_not_variances_are_ignored(self):
        self.assertEqual(self.err("Lakeside expenses were 91.52% of revenue, over the three-point threshold."), [])
        self.assertEqual(self.err("Revenue was over budget in 4 months and under budget in 8."), [])

    def test_entity_in_the_sentence_selects_the_matching_figure(self):
        self.assertEqual(self.err("Downtown expenses were 2.23% under budget; Lakeside expenses were 0.36% under budget."), [])

    def test_free_text_requests_have_no_kpis_to_check_against(self):
        self.assertEqual(rc.check_budget_direction(report(findings=["Expenses were 5% over budget."]), None), [])

    def test_error_messages_state_the_favorable_or_unfavorable_meaning(self):
        issue = rc.check_budget_direction(report(findings=["Lakeside revenue was 2.66% above budget."]), self.kpi)[0]
        self.assertIn("below budget (unfavorable)", issue.message)


class YearOverYearRules(unittest.TestCase):
    def setUp(self):
        self.kpi = kpis.compute_kpis(RETAIL)               # 12 months of one year: no prior-year period

    def flagged(self, text: str, kpi=None) -> bool:
        return bool(rc.check_yoy(report(findings=[text]), kpi or self.kpi))

    def test_unsupported_phrasings_are_flagged(self):
        for text in ("Profit grew 423% year-over-year.", "Year over year, margins improved.", "YoY growth was strong.",
                     "Revenue is up 72% compared with last year.", "Annual growth reached 72%.",
                     "Profit rose versus the prior year."):
            with self.subTest(text=text):
                self.assertTrue(self.flagged(text))

    def test_statements_that_deny_a_comparison_are_allowed(self):
        for text in ("No year-over-year comparison is possible with one year of data.",
                     "Year-over-year growth cannot be calculated.",
                     "Without prior-year data, year-over-year growth is not available."):
            with self.subTest(text=text):
                self.assertFalse(self.flagged(text))

    def test_correct_terms_are_allowed(self):
        for text in ("Profit rose 467.8% from January to December (first-to-last).",
                     "December revenue was 20.2% above November (period-over-period).",
                     "A prior-year comparison is not possible with this data."):
            with self.subTest(text=text):
                self.assertFalse(self.flagged(text))

    def test_allowed_when_the_data_really_has_year_over_year(self):
        two_years = kpis.compute_kpis(monthly(24))
        self.assertTrue(two_years.has_yoy())
        self.assertFalse(self.flagged("Revenue grew 12% year-over-year.", two_years))

    def test_free_text_requests_are_not_checked(self):
        self.assertEqual(rc.check_yoy(report(findings=["Profit grew 10% year-over-year."]), None), [])


class YearOverYearCalculation(unittest.TestCase):
    def test_twelve_months_have_no_year_over_year(self):
        r = kpis.compute_kpis(monthly(12))
        e = r.entities[0]
        self.assertFalse(r.has_yoy())
        self.assertFalse(e.growth["revenue_change_yoy_percent"].ok)
        self.assertIn("no prior-year period", e.growth["revenue_change_yoy_percent"].reason)
        self.assertIn("year-over-year", e.growth["revenue_change_overall_percent"].reason or "year-over-year") \
            if not e.growth["revenue_change_overall_percent"].ok else None
        self.assertIn("NOT CALCULABLE", r.to_text())

    def test_monthly_year_over_year_is_latest_versus_same_month_last_year(self):
        r = kpis.compute_kpis(monthly(24))
        e = r.entities[0]
        dec_2026, dec_2025 = 1000 + 10 * 23, 1000 + 10 * 11
        self.assertAlmostEqual(e.growth["revenue_change_yoy_percent"].value, (dec_2026 / dec_2025 - 1) * 100, places=1)
        self.assertEqual(e.growth_basis["revenue_change_yoy_percent"], "2026-12 vs 2025-12 (year-over-year)")
        # the three growth kinds are different numbers with different bases
        latest, overall = e.growth["revenue_change_latest_percent"], e.growth["revenue_change_overall_percent"]
        self.assertEqual(len({round(latest.value, 3), round(overall.value, 3),
                              round(e.growth["revenue_change_yoy_percent"].value, 3)}), 3)
        self.assertIn("period-over-period", e.growth_basis["revenue_change_latest_percent"])
        self.assertIn("first-to-last, not year-over-year", e.growth_basis["revenue_change_overall_percent"])

    def test_thirteen_months_is_enough(self):
        self.assertTrue(kpis.compute_kpis(monthly(13)).has_yoy())

    def test_quarterly_and_annual_steps(self):
        q = data_loader.build_dataset(pd.DataFrame({"period": [f"{2024 + i // 4}-Q{i % 4 + 1}" for i in range(5)],
                                                    "revenue": [str(100 + i) for i in range(5)]}), name="q", source="q")
        self.assertTrue(kpis.compute_kpis(q).has_yoy())
        a = data_loader.build_dataset(pd.DataFrame({"period": ["2023", "2024"], "revenue": ["100", "120"]}),
                                      name="a", source="a")
        e = kpis.compute_kpis(a).entities[0]
        self.assertAlmostEqual(e.growth["revenue_change_yoy_percent"].value, 20.0)

    def test_a_gap_in_the_data_means_no_year_over_year(self):
        rows = [{"period": p, "revenue": "100"} for p in ("2025-01", "2025-02", "2026-02")]
        e = kpis.compute_kpis(data_loader.build_dataset(pd.DataFrame(rows), name="g", source="g")).entities[0]
        self.assertTrue(e.growth["revenue_change_yoy_percent"].ok)        # 2026-02 vs 2025-02 exists
        rows = [{"period": p, "revenue": "100"} for p in ("2025-01", "2025-03", "2026-02")]
        e = kpis.compute_kpis(data_loader.build_dataset(pd.DataFrame(rows), name="g", source="g")).entities[0]
        self.assertFalse(e.growth["revenue_change_yoy_percent"].ok)

    def test_single_period_has_no_growth_at_all(self):
        self.assertEqual(kpis.compute_kpis(monthly(1)).entities[0].growth, {})

    def test_consolidated_year_over_year(self):
        a, b = monthly(24, entity="A"), monthly(24, entity="B")
        both = data_loader.build_dataset(pd.concat([a.frame, b.frame])[["period", "entity", "revenue", "expenses"]]
                                         .astype(str), name="ab", source="ab")
        r = kpis.compute_kpis(both)
        self.assertTrue(r.entity(kpis.CONSOLIDATED).growth["revenue_change_yoy_percent"].ok)


class ConventionsInTheAgentInput(unittest.TestCase):
    def setUp(self):
        self.kpi = kpis.compute_kpis(RETAIL)
        self.text = self.kpi.to_text()

    def test_sign_convention_is_printed(self):
        for needle in ("actual minus budget", "NEGATIVE = revenue BELOW budget", "NEGATIVE = expenses UNDER budget",
                       "expense_variance_percent=-0.36 means expenses were 0.36% UNDER budget"):
            self.assertIn(needle, self.text)

    def test_growth_terms_are_defined(self):
        for needle in ("period-over-period", "first-to-last", "it is NOT year-over-year", "_yoy_percent"):
            self.assertIn(needle, self.text)

    def test_year_over_year_status_is_explicit(self):
        self.assertIn("YEAR-OVER-YEAR: NOT CALCULABLE", self.text)
        self.assertIn("12 monthly period(s), 2025-01 to 2025-12", self.text)
        two = kpis.compute_kpis(monthly(24)).to_text()
        self.assertIn("YEAR-OVER-YEAR: calculated", two)
        self.assertNotIn("YEAR-OVER-YEAR: NOT CALCULABLE", two)

    def test_every_growth_figure_names_its_basis(self):
        line = next(x for x in self.text.splitlines() if x.startswith("Growth"))
        self.assertIn("[2025-12 vs 2025-11 (period-over-period)]", line)
        self.assertIn("[2025-01 to 2025-12 (first-to-last, not year-over-year)]", line)

    def test_the_qa_reviewer_receives_the_conventions_too(self):
        entry = self.kpi.to_log_entries()[0]["result"]
        self.assertTrue(any("UNDER budget" in c for c in entry["conventions"]))
        self.assertTrue(any("NOT CALCULABLE" in c for c in entry["conventions"]))

    def test_conventions_do_not_change_any_number(self):
        e = self.kpi.entity("Lakeside")
        self.assertAlmostEqual(e.totals["expense_variance_percent"].value, -0.36, places=2)
        self.assertAlmostEqual(e.totals["expense_variance"].value, -5701, places=0)


class PromptRules(unittest.TestCase):
    def prompt(self, name: str) -> str:
        return (HERE / "prompts" / f"{name}.txt").read_text(encoding="utf-8")

    def test_qa_reviewer_rules(self):
        p = self.prompt("qa_reviewer")
        for needle in ("SIGN CONVENTION", "negative means UNDER budget", "re-read every sentence that mentions a variance",
                       "must never state opposite directions", "Period-over-period", "First-to-last",
                       "ONLY if the verified results contain a calculated year-over-year figure",
                       "do not state or imply causes", "hypothesis"):
            self.assertIn(needle.lower(), p.lower(), needle)
        self.assertIn("executive_summary first", p)                 # earlier rules are still there
        self.assertIn("Never mention the other agents", p)
        self.assertIn("no derived dollar estimates", p)

    def test_upstream_agents_follow_the_conventions(self):
        for name in ("operations_analyst", "process_consultant"):
            p = self.prompt(name)
            self.assertIn("CONVENTIONS", p)
            self.assertIn("UNDER budget", p)
            self.assertIn("year-over-year", p)

    def test_qa_prompt_still_defines_the_json_shape(self):
        p = self.prompt("qa_reviewer")
        self.assertIn('"approval_status"', p)
        self.assertIn("single JSON object", p)


class CausalRules(unittest.TestCase):
    def advice(self, text: str) -> list[str]:
        return codes(rc.check_causal(report(findings=[text])))

    def test_unsupported_causal_statements_are_flagged(self):
        for text in ("Lakeside margin is lower because labor costs are higher.",
                     "The gap is due to scheduling.", "Staffing explains the productivity gap.",
                     "Labor is the main driver of the margin gap.", "The growth reflects a low January base.",
                     "Weak September revenue led to the margin drop."):
            with self.subTest(text=text):
                self.assertEqual(self.advice(text), ["causal_claim"])

    def test_descriptions_hypotheses_and_denials_are_not_flagged(self):
        for text in ("Lakeside labor cost was higher than Downtown in all 12 months.",
                     "A possible cause is scheduling; test whether hours follow volume.",
                     "Identify the cause of each overrun and document it.",
                     "No causes have been established for any variance.",
                     "The cause is not identified in the data.",
                     "Profitability cannot be calculated because expenses were not provided."):
            with self.subTest(text=text):
                self.assertEqual(self.advice(text), [])

    def test_causal_notes_are_advice_not_errors(self):
        issues = rc.check_causal(report(findings=["Staffing explains the gap."]))
        self.assertEqual({i.severity for i in issues}, {"warning"})


class ValidationInThePipeline(unittest.TestCase):
    """analyze() attaches the code-generated check; the run log keeps its seven fields."""

    def run_analyze(self, qa_report: dict, data=RETAIL):
        calls = []

        def usage_add(usage, agent):
            usage.add(agent, SimpleNamespace(usage=SimpleNamespace(input_tokens=100, output_tokens=50)))

        def data_analyst(req, snippets, usage):
            usage_add(usage, "data_analyst")
            return "notes", []

        def ops(req, snippets, notes, usage):
            usage_add(usage, "operations_analyst")
            return "ops"

        def consultant(req, snippets, notes, ops_notes, usage):
            usage_add(usage, "process_consultant")
            return "recs"

        def qa(req, snippets, calc_log, notes, ops_notes, recs, usage):
            calls.append(calc_log)
            usage_add(usage, "qa_reviewer")
            return json.loads(json.dumps(qa_report))

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(analyst.rag, "retrieve", return_value=[]), \
                mock.patch.object(analyst.rag, "format_snippets", return_value=""), \
                mock.patch.object(agents, "data_analyst", side_effect=data_analyst), \
                mock.patch.object(agents, "operations_analyst", side_effect=ops), \
                mock.patch.object(agents, "process_consultant", side_effect=consultant), \
                mock.patch.object(agents, "qa_reviewer", side_effect=qa), \
                mock.patch.object(agents, "_get_client", side_effect=AssertionError("API must not be called")), \
                mock.patch.object(runlog, "LOG_PATH", Path(d) / "log.jsonl"):
            result = analyst.analyze_detailed("Analyze.", data=data)
            logged = runlog.read_runs()
        return result, logged, calls

    def test_the_original_mistakes_are_recorded_on_the_report(self):
        result, logged, _ = self.run_analyze(report(recs=[ORIGINAL_REC_3], findings=[ORIGINAL_FINDING_10]))
        v = result.report["validation"]
        self.assertEqual(v["errors"], 2)
        self.assertEqual(sorted(i["code"] for i in v["issues"] if i["severity"] == "error"),
                         ["budget_direction", "unsupported_yoy"])
        self.assertTrue(v["kpi_data_available"])
        self.assertEqual(list(logged[0]), ["timestamp", "model", "input", "output", "input_tokens", "output_tokens",
                                           "seconds"])
        self.assertEqual(json.loads(logged[0]["output"])["validation"]["errors"], 2)

    def test_a_clean_report_has_zero_errors(self):
        result, _, calls = self.run_analyze(report(findings=[ORIGINAL_FINDING_2], recs=["Review labor scheduling."]))
        self.assertEqual(result.report["validation"]["errors"], 0)
        self.assertTrue(any("conventions" in c["result"] for c in calls[0] if c["tool"] == "python_kpi_engine"))

    def test_the_guardrail_placeholder_is_left_alone(self):
        bad = report(findings=["x"], recs=["y"])
        bad["approval_status"] = "APPROVED"
        result, _, _ = self.run_analyze(bad)
        self.assertNotIn("validation", result.report)
        self.assertEqual(result.report["approval_status"], analyst.APPROVAL_PENDING)

    def test_free_text_requests_get_only_wording_checks(self):
        result, _, _ = self.run_analyze(report(findings=["Staffing explains the gap."], recs=["Hire."]), data=None)
        v = result.report["validation"]
        self.assertFalse(v["kpi_data_available"])
        self.assertEqual((v["errors"], v["warnings"]), (0, 1))

    def test_the_status_stays_pending_whatever_the_checks_find(self):
        result, _, _ = self.run_analyze(report(recs=[ORIGINAL_REC_3], findings=["x"]))
        self.assertEqual(result.report["approval_status"], analyst.APPROVAL_PENDING)


class ApprovalAndDisplay(unittest.TestCase):
    def failing_report(self) -> dict:
        return rc.attach_validation(report(findings=["x"], recs=[ORIGINAL_REC_3]), kpis.compute_kpis(RETAIL))

    def test_a_report_with_errors_cannot_be_approved_but_can_be_rejected(self):
        r = self.failing_report()
        self.assertTrue(approvals.approval_blockers(r))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.jsonl"
            with self.assertRaises(approvals.ApprovalError) as ctx:
                approvals.record_decision(r, "Pat", approvals.APPROVED, path=path)
            self.assertIn("consistency check", str(ctx.exception))
            self.assertEqual(approvals.read_decisions(path), [])
            approvals.record_decision(r, "Pat", approvals.REJECTED, "wrong direction", path=path)
            self.assertEqual(approvals.read_decisions(path)[0]["decision"], approvals.REJECTED)

    def test_a_clean_report_can_be_approved(self):
        r = rc.attach_validation(report(findings=["x"], recs=["y"]), kpis.compute_kpis(RETAIL))
        self.assertEqual(approvals.approval_blockers(r), [])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(approvals.record_decision(r, "Pat", approvals.APPROVED, path=Path(d) / "a.jsonl")["decision"],
                             approvals.APPROVED)

    def test_history_separates_execution_success_from_consistency(self):
        rec = {"timestamp": "t", "model": "claude-haiku-5-5", "input": "q", "seconds": 1.0, "input_tokens": 10,
               "output_tokens": 5, "output": json.dumps(self.failing_report())}
        with tempfile.TemporaryDirectory() as d:
            row = history.describe(rec, {"claude-haiku-5-5": (0.1, 0.5)}, Path(d) / "none.jsonl")
        self.assertEqual((row["status"], row["quality"]), ("Completed", "Failed consistency check"))
        self.assertEqual(history.summarize([row])["failed_checks"], 1)

    def test_exports_include_the_consistency_check(self):
        rd = reporting.build_report_data(self.failing_report())
        md = reporting.to_markdown(rd)
        self.assertIn("## Automated Consistency Check", md)
        self.assertIn("budget_direction" in md or "over budget", md)
        self.assertIn("Automated Consistency Check", reporting.to_html(rd))
        self.assertTrue(reporting.to_pdf(rd).startswith(b"%PDF-"))

    def test_reports_without_a_check_export_unchanged(self):
        md = reporting.to_markdown(reporting.build_report_data(report(findings=["x"], recs=["y"])))
        self.assertNotIn("Automated Consistency Check", md)


class RealLogIsUntouched(unittest.TestCase):
    def test_the_original_run_is_still_in_the_log_with_its_exact_input(self):
        rows = [json.loads(line) for line in runlog.LOG_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        original = next((r for r in rows if r["timestamp"] == ORIGINAL_TIMESTAMP), None)
        if original is None:
            self.skipTest("the original run is not in this checkout's run log")
        self.assertEqual(original["model"], "claude-haiku-5-5")
        self.assertEqual(len(original["input"]), 10227)
        self.assertNotIn("validation", json.loads(original["output"]))       # the original record is as it was logged


if __name__ == "__main__":
    unittest.main(verbosity=2)
