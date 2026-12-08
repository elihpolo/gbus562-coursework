"""Token-to-dollar costing from week-07/prices.csv, and a pre-run cost estimate for the dashboard."""

from __future__ import annotations

import csv
import statistics
from pathlib import Path

PRICES_PATH = Path(__file__).resolve().parent.parent.parent / "week-07" / "prices.csv"

# A typical structured-data run (the first live Haiku run on the retail sample): used only when there is no
# earlier run of the chosen model to learn from.
BASELINE_TOKENS = (46805, 16976)
BASELINE_SECONDS = 70.0


def load_prices(path: Path | None = None) -> dict[str, tuple[float, float]]:
    """{model: (dollars per million input tokens, per million output tokens)}"""
    with (path or PRICES_PATH).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {r["model"]: (float(r["input_per_million"]), float(r["output_per_million"])) for r in rows}


def cost_usd(model: str, input_tokens: int, output_tokens: int, prices: dict | None = None) -> float | None:
    """Estimated dollars, or None if the model has no price in prices.csv."""
    prices = prices if prices is not None else load_prices()
    if model not in prices:
        return None
    price_in, price_out = prices[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1e6


def estimate_run(model: str, runs: list[dict] | None = None, prices: dict | None = None) -> dict:
    """{'cost': float|None, 'basis': str}. Uses the median token use of earlier successful structured-data runs
    of the same model when there are any (runs = records from runs/log.jsonl), else the baseline above."""
    mine = [r for r in (runs or []) if r.get("model") == model and "STRUCTURED DATA" in r.get("input", "")
            and not r.get("output", "").startswith(("AnalysisError", "KeyboardInterrupt"))
            and r.get("input_tokens", 0) > 0]
    if mine:
        tokens = (int(statistics.median(r["input_tokens"] for r in mine)),
                  int(statistics.median(r["output_tokens"] for r in mine)))
        basis = f"median of {len(mine)} earlier run{'s' if len(mine) != 1 else ''} on this model"
        seconds = float(statistics.median(r.get("seconds", BASELINE_SECONDS) for r in mine))
    else:
        seconds = BASELINE_SECONDS
        tokens = BASELINE_TOKENS
        basis = "a typical run (about 47,000 input and 17,000 output tokens)"
    return {"cost": cost_usd(model, *tokens, prices=prices), "basis": basis, "tokens": tokens, "seconds": seconds}
