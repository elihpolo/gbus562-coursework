"""Original analysis context, stored beside (never inside) the run log.

The run log keeps its required seven fields (timestamp, model, input, output, input_tokens, output_tokens,
seconds). Everything else we know about an analysis when it is run (company, reporting period, entities,
categories, the question, the KPI snapshot, data-quality notes) is written here, one JSON line per run, in
runs/analysis_context.jsonl. A context record is matched to a run-log record by its timestamp, model AND the
SHA-256 of the exact input the agents received, so a report can never be given another run's context.
Runs made before this file existed have no context: they are labelled "not available", never guessed.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

CONTEXT_PATH = Path(__file__).resolve().parent.parent / "runs" / "analysis_context.jsonl"
FIELDS = ("recorded_at", "run_timestamp", "model", "input_sha256", "company", "dataset", "scope", "period",
          "entities", "categories", "question", "kpis", "data_quality")


def input_hash(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def record_context(run_timestamp: str | None, model: str, run_input: str, *, company: str = "", dataset: str = "",
                   scope: str = "", period: str = "", entities: str = "", categories: list[str] | None = None,
                   question: str = "", kpis: list[tuple[str, str]] | None = None,
                   data_quality: list[str] | None = None, path: Path | None = None) -> dict | None:
    """Append the context of one finished run. Returns None (and writes nothing) if the run was not logged."""
    if not run_timestamp:
        return None
    rec = {"recorded_at": datetime.now().isoformat(timespec="seconds"), "run_timestamp": run_timestamp,
           "model": model, "input_sha256": input_hash(run_input), "company": company, "dataset": dataset,
           "scope": scope, "period": period, "entities": entities, "categories": list(categories or []),
           "question": question, "kpis": [list(k) for k in (kpis or [])], "data_quality": list(data_quality or [])}
    assert tuple(rec) == FIELDS
    target = path or CONTEXT_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:                       # append only
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load_contexts(path: Path | None = None) -> list[dict]:
    target = path or CONTEXT_PATH
    if not target.exists():
        return []
    out = []
    for line in target.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and all(k in rec for k in FIELDS):
            out.append(rec)
    return out


def find_context(run_timestamp: str | None, model: str, run_input: str, path: Path | None = None) -> dict | None:
    """The stored context of exactly this run, or None. All three of timestamp, model and input hash must match."""
    if not run_timestamp:
        return None
    digest = input_hash(run_input)
    matches = [c for c in load_contexts(path) if c["run_timestamp"] == run_timestamp and c["model"] == model
               and c["input_sha256"] == digest]
    return matches[-1] if matches else None
