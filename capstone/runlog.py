"""Append-only run log for BusinessIQ AI: capstone/runs/log.jsonl.

analyze() writes exactly one JSON line per completed analysis request, with exactly these fields:
  timestamp, model, input, output, input_tokens, output_tokens, seconds
Tokens and seconds are totals across every Claude call made for that request. The file is only ever opened
in append mode; nothing in this project rewrites, edits or creates records by hand. Tests must redirect
LOG_PATH to a temporary file.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent / "runs" / "log.jsonl"
FIELDS = ("timestamp", "model", "input", "output", "input_tokens", "output_tokens", "seconds")


class RunLogError(Exception):
    """The run record could not be written."""


def append_run(model: str, request: str, output: str, input_tokens: int, output_tokens: int,
               seconds: float, path: Path | None = None) -> dict:
    """Append one record and return it. `request` is the full input the agents received; `output` is the
    final report as JSON text."""
    record = {"timestamp": datetime.now().isoformat(timespec="seconds"), "model": model, "input": request,
              "output": output, "input_tokens": int(input_tokens), "output_tokens": int(output_tokens),
              "seconds": round(float(seconds), 1)}
    assert tuple(record) == FIELDS
    target = path or LOG_PATH                       # LOG_PATH is read at call time so tests can redirect it
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:           # append only
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
    except OSError as e:
        raise RunLogError(f"Could not append to the run log {target} ({e.__class__.__name__}).") from None
    return record


def read_runs(path: Path | None = None) -> list[dict]:
    target = path or LOG_PATH
    if not target.exists():
        return []
    with target.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
