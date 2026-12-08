"""Local human-review sign-off records (runs/approvals.jsonl).

Important: reviewer names are typed in by whoever uses the dashboard and are NOT authenticated. A record here
is a local sign-off, not verified authorization. The report itself always keeps approval_status
PENDING_HUMAN_APPROVAL (set and enforced in analyst.py); this file is a separate, append-only record that links
a reviewer's decision to the exact report text by SHA-256 hash, so an edited report never inherits an approval.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import analyst
import report_checks

APPROVALS_PATH = Path(__file__).resolve().parent.parent / "runs" / "approvals.jsonl"
APPROVED, REJECTED = "APPROVED", "REJECTED"
FIELDS = ("timestamp", "run_timestamp", "report_sha256", "reviewer", "reviewer_authenticated", "decision", "comment")

DISCLOSURE = ("Reviewer identities are not authenticated. The name entered below is recorded as typed, so this "
              "sign-off is a local record of review, not verified authorization. Until a trusted approval process "
              "exists, treat every AI report as a draft that needs a qualified person's judgment.")


class ApprovalError(ValueError):
    """The decision could not be recorded."""


def report_hash(report: dict) -> str:
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


REQUIRED_LISTS = (("findings", "findings"), ("recommendations", "recommendations"), ("limitations", "limitations"))


def completeness_problems(report: object) -> list[str]:
    """Reasons a report is materially incomplete as a business analysis (empty list = structurally complete).
    This checks structure only; it says nothing about whether the analysis is correct."""
    if not isinstance(report, dict):
        return ["there is no report"]
    problems = []
    if report.get("findings") == [analyst.BLOCKED_MESSAGE]:
        problems.append("the guardrail withheld the report's content")
    for key, label in REQUIRED_LISTS:
        items = report.get(key)
        if not isinstance(items, list) or not [i for i in items if str(i).strip()]:
            problems.append(f"it has no {label}")
    return problems


def can_review(report: dict) -> tuple[bool, str]:
    """A report can be signed off only if it is a genuine pending report that is not materially incomplete:
    not the guardrail's placeholder, and with findings, recommendations and limitations."""
    if not isinstance(report, dict) or report.get("approval_status") != analyst.APPROVAL_PENDING:
        return False, "This report does not carry the required pending status and cannot be signed off."
    if report.get("findings") == [analyst.BLOCKED_MESSAGE]:
        return False, "The guardrail withheld this report's content, so there is nothing to approve. Re-run the analysis."
    problems = completeness_problems(report)
    if problems:
        return False, ("This report is materially incomplete (" + "; ".join(problems) + ") and cannot be approved "
                       "as a complete business analysis. Re-run the analysis.")
    return True, ""


def approval_blockers(report: dict) -> list[str]:
    """Why this report cannot be APPROVED (it can still be rejected): consistency errors found by the
    deterministic checks, for example a budget variance described with the wrong direction."""
    return [i.get("message", "") for i in report_checks.validation_errors(report)]


def record_decision(report: dict, reviewer: str, decision: str, comment: str = "",
                    run_timestamp: str | None = None, path: Path | None = None) -> dict:
    ok, why = can_review(report)
    if not ok:
        raise ApprovalError(why)
    if decision == APPROVED and approval_blockers(report):
        raise ApprovalError("This report failed the automated consistency check and cannot be approved. Re-run the "
                            "analysis, or reject it: " + " ".join(approval_blockers(report)[:2]))
    reviewer = " ".join(str(reviewer).split())
    if not reviewer:
        raise ApprovalError("Enter the reviewer's name.")
    if len(reviewer) > 80:
        raise ApprovalError("The reviewer name is too long (80 characters maximum).")
    if decision not in (APPROVED, REJECTED):
        raise ApprovalError(f"Decision must be {APPROVED} or {REJECTED}.")
    record = {"timestamp": datetime.now().isoformat(timespec="seconds"), "run_timestamp": run_timestamp,
              "report_sha256": report_hash(report), "reviewer": reviewer, "reviewer_authenticated": False,
              "decision": decision, "comment": " ".join(str(comment).split())[:500]}
    target = path or APPROVALS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:                      # append only
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_decisions(path: Path | None = None) -> list[dict]:
    target = path or APPROVALS_PATH
    if not target.exists():
        return []
    out = []
    for line in target.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue                                                   # ignore a damaged line
        if isinstance(rec, dict):
            out.append(rec)
    return out


def latest_decision(report: dict, path: Path | None = None) -> dict | None:
    """The most recent decision recorded for exactly this report text, or None."""
    digest = report_hash(report)
    matches = [r for r in read_decisions(path) if r.get("report_sha256") == digest]
    return matches[-1] if matches else None


def status_label(report: dict, path: Path | None = None) -> str:
    """Human-readable review status for display and exports. The report's own status is never changed."""
    rec = latest_decision(report, path)
    if rec is None:
        return "DRAFT — pending human approval"
    verb = "Approved" if rec["decision"] == APPROVED else "Rejected"
    return f"{verb} by {rec['reviewer']} on {rec['timestamp'][:10]} (reviewer identity not authenticated)"
