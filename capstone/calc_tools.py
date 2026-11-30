"""Python calculation tools for the Data Analyst agent.

Every number in a report comes from these functions, not from the model's own arithmetic.
TOOL_SPECS describes them to the model; run_tool() runs one and always returns a dict
(with an "error" key when the inputs are unusable, e.g. non-numeric or a zero divisor).
"""

from __future__ import annotations

from typing import Any


def _num(args: dict, *names: str) -> list[float]:
    values = []
    for n in names:
        v = args.get(n)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"'{n}' is missing or not a number")
        values.append(float(v))
    return values


def profit(args: dict) -> dict:
    revenue, expenses = _num(args, "revenue", "expenses")
    return {"profit": round(revenue - expenses, 2)}


def profit_margin(args: dict) -> dict:
    revenue, expenses = _num(args, "revenue", "expenses")
    if revenue == 0:
        raise ValueError("revenue is zero, so profit margin is undefined")
    return {"profit_margin_percent": round((revenue - expenses) / revenue * 100, 2)}


def percent_change(args: dict) -> dict:
    old, new = _num(args, "old", "new")
    if old == 0:
        raise ValueError("old value is zero, so percent change is undefined")
    return {"percent_change": round((new - old) / abs(old) * 100, 2)}


def labor_productivity(args: dict) -> dict:
    output, hours = _num(args, "output_units", "labor_hours")
    if hours <= 0:
        raise ValueError("labor_hours must be greater than zero")
    return {"units_per_labor_hour": round(output / hours, 3)}


def _spec(name: str, description: str, fields: dict[str, str]) -> dict:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": "number", "description": d} for k, d in fields.items()},
            "required": list(fields),
        },
    }


TOOLS = {
    "profit": profit,
    "profit_margin": profit_margin,
    "percent_change": percent_change,
    "labor_productivity": labor_productivity,
}

TOOL_SPECS = [
    _spec("profit", "Profit = revenue - expenses for one period.",
          {"revenue": "Revenue in dollars", "expenses": "Operating expenses in dollars"}),
    _spec("profit_margin", "Profit margin as a percentage of revenue.",
          {"revenue": "Revenue in dollars", "expenses": "Operating expenses in dollars"}),
    _spec("percent_change", "Percent change from an old value to a new value.",
          {"old": "Earlier value", "new": "Later value"}),
    _spec("labor_productivity", "Output units per labor hour.",
          {"output_units": "Units produced", "labor_hours": "Labor hours worked"}),
]


def run_tool(name: str, args: Any) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"unknown tool {name!r}"}
    try:
        return fn(args if isinstance(args, dict) else {})
    except ValueError as e:
        return {"error": str(e)}
