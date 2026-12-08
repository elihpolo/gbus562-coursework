"""Deterministic Python calculation tools for BusinessIQ AI.

Every number in a report comes from these functions, not from the model's own arithmetic.
TOOL_SPECS describes them to the model; run_tool() runs one and always returns a dict
(with an "error" key when the inputs are unusable, e.g. non-numeric, non-finite or a zero divisor).
The same functions are used by kpis.py to compute metrics for uploaded datasets, so there is one
implementation of each formula.

Ratios over revenue (margins, labor cost %, expense ratio) are undefined for zero or negative revenue.
Conventions: percentages are returned as numbers (25.0 means 25%), money is rounded to cents,
variance = actual - budget (positive means the actual is above budget; whether that is good depends on
whether the line is revenue or an expense).
"""

from __future__ import annotations

import math
from typing import Any, Callable


def _num(args: dict, *names: str) -> list[float]:
    values = []
    for n in names:
        v = args.get(n)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"'{n}' is missing or not a number")
        if not math.isfinite(v):
            raise ValueError(f"'{n}' is not a finite number")
        values.append(float(v))
    return values


def _nonzero(value: float, label: str, what: str) -> None:
    if value == 0:
        raise ValueError(f"{label} is zero, so {what} is undefined")


def _positive_revenue(revenue: float, what: str) -> None:
    """A ratio over revenue is only meaningful when revenue is positive (net negative revenue means returns
    or credits exceeded sales)."""
    _nonzero(revenue, "revenue", what)
    if revenue < 0:
        raise ValueError(f"revenue is negative, so {what} is not meaningful")


# ---------------------------------------------------------------------------
# Original tools (behavior unchanged)
# ---------------------------------------------------------------------------

def profit(args: dict) -> dict:
    revenue, expenses = _num(args, "revenue", "expenses")
    return {"profit": round(revenue - expenses, 2)}


def profit_margin(args: dict) -> dict:
    revenue, expenses = _num(args, "revenue", "expenses")
    _positive_revenue(revenue, "profit margin")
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


# ---------------------------------------------------------------------------
# Phase 1 additions
# ---------------------------------------------------------------------------

def gross_profit(args: dict) -> dict:
    revenue, cogs = _num(args, "revenue", "cogs")
    return {"gross_profit": round(revenue - cogs, 2)}


def gross_margin(args: dict) -> dict:
    revenue, cogs = _num(args, "revenue", "cogs")
    _positive_revenue(revenue, "gross margin")
    return {"gross_margin_percent": round((revenue - cogs) / revenue * 100, 2)}


def budget_variance(args: dict) -> dict:
    actual, budget = _num(args, "actual", "budget")
    _nonzero(budget, "budget", "variance percent")
    return {"variance": round(actual - budget, 2),
            "variance_percent": round((actual - budget) / abs(budget) * 100, 2)}


def revenue_per_employee(args: dict) -> dict:
    revenue, headcount = _num(args, "revenue", "headcount")
    if headcount <= 0:
        raise ValueError("headcount must be greater than zero")
    return {"revenue_per_employee": round(revenue / headcount, 2)}


def labor_cost_percent(args: dict) -> dict:
    labor_cost, revenue = _num(args, "labor_cost", "revenue")
    _positive_revenue(revenue, "labor cost percent")
    return {"labor_cost_percent": round(labor_cost / revenue * 100, 2)}


def revenue_per_labor_hour(args: dict) -> dict:
    revenue, hours = _num(args, "revenue", "labor_hours")
    if hours <= 0:
        raise ValueError("labor_hours must be greater than zero")
    return {"revenue_per_labor_hour": round(revenue / hours, 2)}


def cost_per_unit(args: dict) -> dict:
    expenses, units = _num(args, "expenses", "units")
    if units <= 0:
        raise ValueError("units must be greater than zero")
    return {"cost_per_unit": round(expenses / units, 2)}


def revenue_per_customer(args: dict) -> dict:
    revenue, customers = _num(args, "revenue", "customers")
    if customers <= 0:
        raise ValueError("customers must be greater than zero")
    return {"revenue_per_customer": round(revenue / customers, 2)}


def capacity_utilization(args: dict) -> dict:
    used, capacity = _num(args, "used", "capacity")
    if capacity <= 0:
        raise ValueError("capacity must be greater than zero")
    return {"capacity_utilization_percent": round(used / capacity * 100, 2)}


def expense_ratio(args: dict) -> dict:
    expenses, revenue = _num(args, "expenses", "revenue")
    _positive_revenue(revenue, "expense ratio")
    return {"expense_ratio_percent": round(expenses / revenue * 100, 2)}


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


TOOLS: dict[str, Callable[[dict], dict]] = {
    "profit": profit,
    "profit_margin": profit_margin,
    "percent_change": percent_change,
    "labor_productivity": labor_productivity,
    "gross_profit": gross_profit,
    "gross_margin": gross_margin,
    "budget_variance": budget_variance,
    "revenue_per_employee": revenue_per_employee,
    "labor_cost_percent": labor_cost_percent,
    "revenue_per_labor_hour": revenue_per_labor_hour,
    "cost_per_unit": cost_per_unit,
    "revenue_per_customer": revenue_per_customer,
    "capacity_utilization": capacity_utilization,
    "expense_ratio": expense_ratio,
}

TOOL_SPECS = [
    _spec("profit", "Profit = revenue - expenses for one period.",
          {"revenue": "Revenue in dollars", "expenses": "Operating expenses in dollars"}),
    _spec("profit_margin", "Profit margin as a percentage of revenue.",
          {"revenue": "Revenue in dollars", "expenses": "Operating expenses in dollars"}),
    _spec("percent_change", "Percent change from an old value to a new value (also use it for growth rates).",
          {"old": "Earlier value", "new": "Later value"}),
    _spec("labor_productivity", "Output units per labor hour.",
          {"output_units": "Units produced", "labor_hours": "Labor hours worked"}),
    _spec("gross_profit", "Gross profit = revenue - cost of goods sold.",
          {"revenue": "Revenue in dollars", "cogs": "Cost of goods sold in dollars"}),
    _spec("gross_margin", "Gross margin as a percentage of revenue.",
          {"revenue": "Revenue in dollars", "cogs": "Cost of goods sold in dollars"}),
    _spec("budget_variance", "Variance = actual - budget, in dollars and as a percent of the budget.",
          {"actual": "Actual amount", "budget": "Budgeted amount"}),
    _spec("revenue_per_employee", "Revenue divided by headcount.",
          {"revenue": "Revenue in dollars", "headcount": "Number of employees"}),
    _spec("labor_cost_percent", "Labor cost as a percentage of revenue.",
          {"labor_cost": "Labor cost in dollars", "revenue": "Revenue in dollars"}),
    _spec("revenue_per_labor_hour", "Revenue divided by labor hours.",
          {"revenue": "Revenue in dollars", "labor_hours": "Labor hours worked"}),
    _spec("cost_per_unit", "Operating expenses divided by units produced or sold.",
          {"expenses": "Operating expenses in dollars", "units": "Units produced or sold"}),
    _spec("revenue_per_customer", "Revenue divided by customers, transactions, or visits.",
          {"revenue": "Revenue in dollars", "customers": "Customers, transactions, or visits"}),
    _spec("capacity_utilization", "Used capacity as a percentage of available capacity.",
          {"used": "Capacity used (for example visits or booked hours)", "capacity": "Capacity available"}),
    _spec("expense_ratio", "Operating expenses as a percentage of revenue.",
          {"expenses": "Operating expenses in dollars", "revenue": "Revenue in dollars"}),
]


def run_tool(name: str, args: Any) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"unknown tool {name!r}"}
    try:
        return fn(args if isinstance(args, dict) else {})
    except ValueError as e:
        return {"error": str(e)}
