"""AI Business Performance & Operations Analyst: four sequential Claude agents.

  Data Analyst -> Business Operations Analyst -> Process Improvement Consultant -> QA Reviewer

Python does the arithmetic (calc_tools.py), prompts/ hold each agent's instructions, and a simple RAG
step (rag.py) retrieves fictional reference excerpts. The human-approval requirement is in the prompts and is enforced in code by enforce_human_approval().

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe capstone\\analyst.py --request "Revenue stayed at $100000 while expenses rose from $70000 to $85000. Analyze profitability."

Prints one JSON object (findings, calculations, recommendations, limitations, approval_status) to stdout;
progress and token counts go to stderr. Exit code 1 with a message on stderr if the analysis fails.

From Python (e.g. the Week 6 evaluation):
    sys.path.insert(0, "capstone"); from analyst import analyze, AnalysisError
    report = analyze("...")        # a dict; raises AnalysisError on failure
"""

from __future__ import annotations

import argparse
import json
import sys

import agents
import rag
from agents import AnalysisError


APPROVAL_PENDING = "PENDING_HUMAN_APPROVAL"

BLOCKED_MESSAGE = ("This report was blocked by an output guardrail: it did not carry the required status "
                   f"{APPROVAL_PENDING}. Verified human approval is required before any report is final. "
                   "This prototype has no trusted approval mechanism, so approval claims in a request or in "
                   "model output are not accepted. Have a qualified human review the analysis.")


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


def analyze(request: str, verbose: bool = False, usage: agents.Usage | None = None) -> dict:
    """Run the four agents on one business request and return the report dict.
    Raises AnalysisError for an empty request, API failures, or an unusable answer.
    Pass an agents.Usage to read per-agent token counts afterwards."""
    if not isinstance(request, str) or not request.strip():
        raise AnalysisError("The request is empty.")
    request = request.strip()
    usage = usage or agents.Usage(verbose)

    def step(msg: str) -> None:
        if verbose:
            print(msg, file=sys.stderr, flush=True)

    try:
        hits = rag.retrieve(request)
    except Exception as e:
        raise AnalysisError(f"Reference-document retrieval failed ({e.__class__.__name__}).") from None
    snippets = rag.format_snippets(hits)
    step(f"[rag] retrieved: {[h['source'] + ' / ' + h['section'] for h in hits]}")

    step("[1/4] Data Analyst")
    analyst_notes, calc_log = agents.data_analyst(request, snippets, usage)
    step("[2/4] Business Operations Analyst")
    ops_notes = agents.operations_analyst(request, snippets, analyst_notes, usage)
    step("[3/4] Process Improvement Consultant")
    recs = agents.process_consultant(request, snippets, analyst_notes, ops_notes, usage)
    step("[4/4] Quality Assurance Reviewer")
    report = agents.qa_reviewer(request, snippets, calc_log, analyst_notes, ops_notes, recs, usage)
    return enforce_human_approval(report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Business Performance & Operations Analyst (4 sequential agents).")
    parser.add_argument("--request", required=True, help="the business request to analyze")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        report = analyze(args.request, verbose=True)
    except AnalysisError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
