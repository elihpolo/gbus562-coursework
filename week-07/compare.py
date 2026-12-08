"""Compare models on the capstone using the Week 6 test cases and evaluation code.

For every selected model, every case in week-06/test-cases.csv is run through the unchanged four-agent
workflow and judged exactly as in week-06/evaluate.py (automated checks, then manual PASS/FAIL).
After each case, one JSON line is APPENDED to week-07/runs/compare.jsonl with the fields:
  timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds, result
The log is opened in append mode only; earlier lines are never rewritten. The final table is computed
from the whole log (every saved run of each selected model), not from memory.

Run (from the repository root, with the repository's .venv):
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-sonnet-5 claude-haiku-5-5

The API key is read inside capstone/agents.py (API-Key.txt above the repository); this program never sees it.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

WEEK_DIR = Path(__file__).resolve().parent
ROOT = WEEK_DIR.parent
sys.path.insert(0, str(ROOT / "week-06"))      # evaluate.py (it puts capstone/ on the path itself)

import evaluate  # noqa: E402
import agents  # noqa: E402

PRICES_PATH = WEEK_DIR / "prices.csv"
LOG_PATH = WEEK_DIR / "runs" / "compare.jsonl"
PRICE_HEADER = ["model", "input_per_million", "output_per_million"]
FIELDS = ["timestamp", "model", "case_id", "input", "output", "input_tokens", "output_tokens", "seconds", "result"]


def read_prices(path: Path = PRICES_PATH) -> dict[str, tuple[float, float]]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != PRICE_HEADER:
        raise SystemExit(f"ERROR: {path} must start with the header {','.join(PRICE_HEADER)}.")
    return {r[0]: (float(r[1]), float(r[2])) for r in rows[1:] if r}


def total_tokens(token_usage: dict | None) -> tuple[int, int]:
    """Whole-number totals across every API call of the case (all agents)."""
    usage = (token_usage or {}).values()
    return sum(int(u["input_tokens"]) for u in usage), sum(int(u["output_tokens"]) for u in usage)


def log_record(model: str, case: dict, result: dict) -> dict:
    tokens_in, tokens_out = total_tokens(result["token_usage"])
    output = result["error"] if result["error"] else json.dumps(result["response"], ensure_ascii=False)
    return {"timestamp": datetime.now().isoformat(timespec="seconds"), "model": model, "case_id": case["id"],
            "input": case["request"], "output": output, "input_tokens": tokens_in, "output_tokens": tokens_out,
            "seconds": result["seconds"],        # time spent in analyze(); manual grading is not included
            "result": result["verdict"]}


def append_record(record: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:          # append only
        f.write(json.dumps({k: record[k] for k in FIELDS}, ensure_ascii=False) + "\n")
        f.flush()


def read_log() -> list[dict]:
    if not LOG_PATH.exists():
        return []
    with LOG_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def print_table(models: list[str], prices: dict[str, tuple[float, float]]) -> None:
    rows = read_log()
    header = f"{'Model':<20}{'Runs':>6}{'Passed':>9}{'Avg cost/run':>16}{'Avg seconds/run':>18}"
    print("\n" + "=" * len(header))
    print("Comparison (computed from week-07/runs/compare.jsonl, all saved runs of these models)")
    print(header)
    print("-" * len(header))
    for model in models:
        mine = [r for r in rows if r["model"] == model]
        if not mine:
            print(f"{model:<20}{0:>6}{'-':>9}{'-':>16}{'-':>18}")
            continue
        price_in, price_out = prices[model]
        costs = [(r["input_tokens"] * price_in + r["output_tokens"] * price_out) / 1e6 for r in mine]
        passed = sum(1 for r in mine if r["result"] == "PASS")
        print(f"{model:<20}{len(mine):>6}{f'{passed} of {len(mine)}':>9}"
              f"{f'${sum(costs) / len(mine):.4f}':>16}{sum(r['seconds'] for r in mine) / len(mine):>18.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare models on the capstone with the Week 6 test cases.")
    parser.add_argument("--models", nargs="+", required=True, help="model ids listed in prices.csv")
    args = parser.parse_args()

    prices = read_prices()
    unknown = [m for m in args.models if m not in prices]
    if unknown:
        raise SystemExit(f"ERROR: not in {PRICES_PATH.name}: {', '.join(unknown)}")
    cases = evaluate.read_cases()
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Models: {', '.join(args.models)}; {len(cases)} cases each. Appending to {LOG_PATH}.")

    try:
        for model in args.models:
            agents.MODEL = model
            agents._client = None                      # fresh client; the model is passed on every call
            print("\n" + "#" * 78 + f"\nMODEL {model}")
            for case in cases:
                result = evaluate.run_case(case)       # the unchanged Week 6 run, automated checks and manual grading
                append_record(log_record(model, case, result))
                reason = f": {result['reason']}" if result["verdict"] == "FAIL" else ""
                print(f"\n>>> {model} {case['id']} {result['verdict']}{reason}")
    except (EOFError, KeyboardInterrupt):
        print("\nStopped early; cases already graded are saved in the log.")
    print_table(args.models, prices)


if __name__ == "__main__":
    main()
