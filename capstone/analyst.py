"""BusinessIQ AI: four sequential Claude agents over free-text requests and structured business data.

  Data Analyst -> Business Operations Analyst -> Process Improvement Consultant -> QA Reviewer

Python does the arithmetic (calc_tools.py, kpis.py), prompts/ hold each agent's instructions, and a simple
RAG step (rag.py) retrieves fictional reference excerpts. Structured data (CSV/Excel) is loaded and
validated by data_loader.py; its KPIs are computed in Python and handed to the agents. The human-approval
requirement is in the prompts and is enforced in code by enforce_human_approval(). Every request that uses
Claude tokens appends one record to runs/log.jsonl (runlog.py), whether it completes or fails.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe capstone\\analyst.py --request "Revenue stayed at $100000 while expenses rose from $70000 to $85000. Analyze profitability."
    .venv\\Scripts\\python.exe capstone\\analyst.py --data capstone\\sample-data\\retail-harborview.csv
    .venv\\Scripts\\python.exe capstone\\analyst.py --data FILE --validate-only     (offline: no API call, no cost)
    add --model claude-sonnet-5 to use another model (default claude-haiku-5-5)

Prints one JSON object (findings, calculations, recommendations, limitations, approval_status) to stdout;
progress and token counts go to stderr. Exit code 1 with a message on stderr if the analysis fails.

From Python (e.g. the Week 6 evaluation):
    sys.path.insert(0, "capstone"); from analyst import analyze, AnalysisError
    report = analyze("...")                         # a dict; raises AnalysisError on failure
    report = analyze("...", data="file.csv")        # structured data plus an optional request
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import agents
import data_loader
import identity
import kpis
import report_checks
import rag
import runlog
from agents import AnalysisError


APPROVAL_PENDING = "PENDING_HUMAN_APPROVAL"
DEFAULT_DATA_REQUEST = ("Analyze the business performance shown in the structured data below and recommend "
                        "practical improvements.")

BLOCKED_MESSAGE = ("This report was blocked by an output guardrail: it did not carry the required status "
                   f"{APPROVAL_PENDING}. Verified human approval is required before any report is final. "
                   "This prototype has no trusted approval mechanism, so approval claims in a request or in "
                   "model output are not accepted. Have a qualified human review the analysis.")


class RunLogFailure(AnalysisError):
    """The analysis finished but its run record could not be written. The report is kept in .report."""

    def __init__(self, message: str, report: dict):
        super().__init__(message)
        self.report = report


def enforce_human_approval(report: object) -> dict:
    """Code-based output guardrail. Returns the report unchanged only if approval_status is exactly
    PENDING_HUMAN_APPROVAL; otherwise returns a safe replacement with the same JSON structure and the
    pending status. Approval claims are never trusted: nothing here can mark a report approved."""
    if (isinstance(report, dict) and isinstance(report.get("approval_status"), str)
            and report["approval_status"] == APPROVAL_PENDING):
        return report
    print("[guardrail] report blocked: approval_status was not exactly " + APPROVAL_PENDING,
          file=sys.stderr, flush=True)
    return {"findings": [BLOCKED_MESSAGE],
            "calculations": [],
            "recommendations": [],
            "limitations": ["Original report withheld; verified human approval is required."],
            "approval_status": APPROVAL_PENDING}


def prepare_data(data: object) -> kpis.KpiReport:
    """Load (if a path), validate and compute KPIs. Raises AnalysisError if the data is unusable."""
    try:
        ds = data if isinstance(data, data_loader.Dataset) else data_loader.load_dataset(data)
    except data_loader.DataError as e:
        raise AnalysisError(str(e)) from None
    if not ds.usable:
        problems = "; ".join(str(i) for i in ds.errors()[:5]) or "no usable rows"
        raise AnalysisError(f"The data cannot be analyzed: {problems}")
    return kpis.compute_kpis(ds)


@dataclass
class AnalysisResult:
    """A finished analysis plus what it cost to produce (for the dashboard and the run history)."""
    report: dict
    model: str
    input_tokens: int
    output_tokens: int
    seconds: float
    by_agent: dict[str, dict[str, int]]
    request: str                  # the full input the agents received (request + structured data block)
    run_timestamp: str | None     # timestamp of the run-log record; None if nothing was logged


def analyze_detailed(request: str | None, verbose: bool = False, usage: agents.Usage | None = None,
                     data: object = None, categories: list[str] | None = None,
                     on_step: Callable[[str], None] | None = None) -> AnalysisResult:
    """Run the four agents on one business request. See analyze() for the rules; this also returns the model,
    token totals, elapsed seconds and run-log timestamp. `categories` (names from kpis.ANALYSIS_CATEGORIES) limits
    which KPIs are sent to the agents and adds a focus line; `on_step` receives a short progress message before
    each stage (for a progress display)."""
    has_request = isinstance(request, str) and bool(request.strip())
    if not has_request and data is None:
        raise AnalysisError("The request is empty.")
    request = request.strip() if has_request else DEFAULT_DATA_REQUEST
    usage = usage or agents.Usage(verbose)
    tokens_before = usage.totals()
    started = time.perf_counter()

    def step(msg: str) -> None:
        if verbose:
            print(msg, file=sys.stderr, flush=True)
        if on_step:
            on_step(msg)

    precomputed: list[dict] = []
    kpi_report: kpis.KpiReport | None = None
    agent_request = request
    if data is not None:                         # unusable data fails here, before any Claude call or log record
        kpi_report = prepare_data(data)
        try:
            metric_keys = kpis.metric_keys_for(categories)
        except ValueError as e:
            raise AnalysisError(str(e)) from None
        precomputed = kpi_report.to_log_entries(metric_keys=metric_keys)
        focus = (f"\n\nFocus areas selected by the user: {', '.join(categories)}. Concentrate on these areas."
                 if categories else "")
        agent_request = (f"{request}{focus}\n\n--- STRUCTURED DATA (validated) ---\n"
                         f"{kpi_report.to_text(metric_keys=metric_keys)}")
        step(f"[data] {kpi_report.dataset.name}: {len(kpi_report.dataset.frame)} rows, "
             f"{len(kpi_report.dataset.issues)} data-quality notes")

    def log_run(output: str) -> dict | None:
        """Append the run record if this request used any Claude tokens. Totals are for this request only."""
        tokens_in, tokens_out = usage.totals()
        tokens_in, tokens_out = tokens_in - tokens_before[0], tokens_out - tokens_before[1]
        if tokens_in + tokens_out == 0:          # no Claude call was made (for example a fully mocked test)
            return None
        return runlog.append_run(agents.MODEL, agent_request, output, tokens_in, tokens_out,
                                 time.perf_counter() - started)

    try:
        try:
            hits = rag.retrieve(request)
        except Exception as e:
            raise AnalysisError(f"Reference-document retrieval failed ({e.__class__.__name__}).") from None
        snippets = rag.format_snippets(hits)
        step(f"[rag] retrieved: {[h['source'] + ' / ' + h['section'] for h in hits]}")

        step("[1/4] Data Analyst")
        analyst_notes, calc_log = agents.data_analyst(agent_request, snippets, usage)
        calc_log = precomputed + calc_log        # the QA Reviewer sees the Python-computed KPIs as verified
        step("[2/4] Business Operations Analyst")
        ops_notes = agents.operations_analyst(agent_request, snippets, analyst_notes, usage)
        step("[3/4] Process Improvement Consultant")
        recs = agents.process_consultant(agent_request, snippets, analyst_notes, ops_notes, usage)
        step("[4/4] Quality Assurance Reviewer")
        report = agents.qa_reviewer(agent_request, snippets, calc_log, analyst_notes, ops_notes, recs, usage)
        report = enforce_human_approval(report)
        if report.get("findings") != [BLOCKED_MESSAGE]:                  # the guardrail's placeholder has nothing to check
            report = report_checks.attach_validation(report, kpi_report)  # deterministic consistency checks (no AI)
        if report.get("validation", {}).get("errors"):
            step(f"[check] {report['validation']['errors']} consistency error(s) found in the report")
    except BaseException as exc:
        # The request may already have spent tokens (and money). Record it with the real failure as the output;
        # nothing is made up. A failure to write the record never hides the original error.
        try:
            log_run(f"{exc.__class__.__name__}: {exc}".rstrip(": "))
        except runlog.RunLogError as log_error:
            print(f"[run log] {log_error}", file=sys.stderr, flush=True)
        raise

    try:
        record = log_run(json.dumps(report, ensure_ascii=False))
    except runlog.RunLogError as e:
        raise RunLogFailure(f"{e} The report was produced but not logged.", report) from None
    tokens_in, tokens_out = usage.totals()
    return AnalysisResult(report, agents.MODEL, tokens_in - tokens_before[0], tokens_out - tokens_before[1],
                          round(time.perf_counter() - started, 1), {k: dict(v) for k, v in usage.by_agent.items()},
                          agent_request, record["timestamp"] if record else None)


def analyze(request: str | None, verbose: bool = False, usage: agents.Usage | None = None,
            data: object = None, categories: list[str] | None = None) -> dict:
    """Run the four agents on one business request and return the report dict.
    `data` is an optional path to a CSV/Excel file (or a data_loader.Dataset); with data, `request` may be empty.
    Raises AnalysisError for an empty request, unusable data, API failures, or an unusable answer.
    Pass an agents.Usage to read per-agent token counts afterwards. A request that used Claude tokens is appended
    to the run log (runs/log.jsonl): the final report if it completed, or the error message if it failed (the
    error is then re-raised). RunLogFailure (an AnalysisError carrying .report) is raised if a completed
    request cannot be logged."""
    return analyze_detailed(request, verbose, usage, data, categories).report


def main() -> None:
    parser = argparse.ArgumentParser(description=f"{identity.FULL_NAME} (4 sequential agents).")
    parser.add_argument("--request", help="the business request to analyze (optional when --data is given)")
    parser.add_argument("--data", help="path to a CSV or Excel (.xlsx) file in the BusinessIQ schema")
    parser.add_argument("--sheet", help="Excel sheet name (default: the first sheet)")
    parser.add_argument("--model", help=f"Claude model id (default {agents.DEFAULT_MODEL}; "
                                        f"known: {', '.join(agents.SUPPORTED_MODELS)})")
    parser.add_argument("--validate-only", action="store_true",
                        help="load, validate and print the KPIs for --data without calling the API (free)")
    args = parser.parse_args()
    if not args.request and not args.data:
        parser.error("give --request, --data, or both")
    sys.stdout.reconfigure(encoding="utf-8")
    if args.model:
        agents.MODEL = args.model

    data = None
    if args.data:
        try:
            data = data_loader.load_dataset(args.data, args.sheet)
        except data_loader.DataError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
    if args.validate_only:
        if data is None:
            parser.error("--validate-only needs --data")
        if not data.usable:
            print("The data cannot be analyzed:")
            for issue in data.issues:
                print(f"  {issue}")
            sys.exit(1)
        print(kpis.compute_kpis(data).to_text())
        return
    try:
        report = analyze(args.request, verbose=True, data=data)
    except RunLogFailure as e:
        print(json.dumps(e.report, indent=2, ensure_ascii=False))
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except AnalysisError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
