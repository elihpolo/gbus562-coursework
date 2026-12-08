"""Read-only view of the run log (runs/log.jsonl) for the Analysis History page and report picker."""

from __future__ import annotations

import json
from pathlib import Path

import report_checks
import runlog
from services import approvals, costing

STATUS_OK, STATUS_FAILED = "Completed", "Failed"


def _parse(line: str) -> dict | None:
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    return rec if isinstance(rec, dict) and all(k in rec for k in runlog.FIELDS) else None


def load_runs(log_path: Path | None = None) -> tuple[list[dict], int]:
    """(valid records in file order, number of damaged lines skipped)."""
    target = log_path or runlog.LOG_PATH
    if not target.exists():
        return [], 0
    runs, bad = [], 0
    for line in target.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = _parse(line)
        if rec is None:
            bad += 1
        else:
            runs.append(rec)
    return runs, bad


DATA_MARKER = "--- STRUCTURED DATA (validated) ---"


def request_summary(run_input: str, width: int = 110) -> str:
    """A short label for a logged request: the data it covered (if any) and the question or focus."""
    text = str(run_input)
    if DATA_MARKER in text:
        head, _, data = text.partition(DATA_MARKER)
        first = data.strip().splitlines()[0] if data.strip() else ""
        # "DATASET: name (source); monthly periods 2025-01 to 2025-12 (12 periods); entities: A, B"
        name = first.removeprefix("DATASET: ").split(" (", 1)[0]
        span = first.split("periods ", 1)[1].split(" (", 1)[0] if "periods " in first else ""
        question = " ".join(head.split())
        if question.startswith("Analyze the business data provided"):
            question = ""
        label = f"Data: {name}" + (f", {span}" if span else "") + (f" - {question}" if question else "")
    else:
        label = "Request: " + " ".join(text.split())
    return label if len(label) <= width else label[:width - 3].rstrip() + "..."


def describe(rec: dict, prices: dict | None = None, approvals_path: Path | None = None) -> dict:
    """A display row for one log record: status, cost, the report (if it completed) and its review decision."""
    report = None
    try:
        parsed = json.loads(rec["output"])
        if isinstance(parsed, dict) and "approval_status" in parsed:
            report = parsed
    except (ValueError, TypeError):
        pass
    cost = costing.cost_usd(rec["model"], rec["input_tokens"], rec["output_tokens"], prices)
    problems = approvals.completeness_problems(report) if report else []
    checks = report_checks.validation_errors(report) if report else []
    quality = ("Not applicable (failed)" if not report else "Incomplete" if problems else
               "Failed consistency check" if checks else "Structurally complete")
    decision = approvals.latest_decision(report, approvals_path) if report else None
    return {"timestamp": rec["timestamp"], "model": rec["model"],
            "status": STATUS_OK if report else STATUS_FAILED,
            "input_tokens": rec["input_tokens"], "output_tokens": rec["output_tokens"],
            "seconds": rec["seconds"], "cost": cost, "report": report,
            "error": None if report else rec["output"], "input": rec["input"],
            "request": request_summary(rec["input"]), "quality": quality, "quality_problems": problems,
            "review": (decision["decision"].title() + " by " + decision["reviewer"]) if decision else
                      ("Pending" if report else "—")}


def load_history(log_path: Path | None = None, approvals_path: Path | None = None) -> tuple[list[dict], int]:
    runs, bad = load_runs(log_path)
    prices = costing.load_prices()
    return [describe(r, prices, approvals_path) for r in runs], bad


def summarize(rows: list[dict]) -> dict:
    """Aggregate statistics over display rows from load_history(). Execution status (did it finish?) is kept
    separate from analytical quality (a person must still review the report)."""
    n = len(rows)
    costs = [r["cost"] for r in rows if r["cost"] is not None]
    return {"runs": n, "distinct_requests": len({r["input"] for r in rows}),
            "completed": sum(r["status"] == STATUS_OK for r in rows),
            "failed": sum(r["status"] == STATUS_FAILED for r in rows),
            "incomplete_reports": sum(r["quality"] == "Incomplete" for r in rows),
            "failed_checks": sum(r["quality"] == "Failed consistency check" for r in rows),
            "tokens": sum(r["input_tokens"] + r["output_tokens"] for r in rows),
            "avg_seconds": (sum(r["seconds"] for r in rows) / n) if n else None,
            "total_cost": sum(costs), "avg_cost": (sum(costs) / len(costs)) if costs else None,
            "priced_runs": len(costs)}


def by_model(rows: list[dict]) -> list[dict]:
    """Per-model run counts and averages (cost from the logged token counts and prices.csv)."""
    out = []
    for model in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == model]
        costs = [r["cost"] for r in mine if r["cost"] is not None]
        out.append({"model": model, "runs": len(mine), "avg_input_tokens": sum(r["input_tokens"] for r in mine) / len(mine),
                    "avg_output_tokens": sum(r["output_tokens"] for r in mine) / len(mine),
                    "avg_seconds": sum(r["seconds"] for r in mine) / len(mine),
                    "total_cost": sum(costs), "avg_cost": (sum(costs) / len(costs)) if costs else None})
    return out
