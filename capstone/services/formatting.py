"""Number formatting shared by the dashboard and the exported reports."""

from __future__ import annotations

NA = "n/a"
_MONEY = {"profit", "gross_profit", "revenue_per_employee", "revenue_per_labor_hour", "cost_per_unit",
          "revenue_per_customer", "revenue_variance", "expense_variance"}


def kind_of(metric: str) -> str:
    if metric.endswith("_percent"):
        return "percent"
    if metric in _MONEY:
        return "money"
    return "number"


def money(v: float | None) -> str:
    if v is None:
        return NA
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def money2(v: float | None) -> str:
    if v is None:
        return NA
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def percent(v: float | None, digits: int = 1) -> str:
    return NA if v is None else f"{v:.{digits}f}%"


def number(v: float | None, digits: int = 2) -> str:
    return NA if v is None else f"{v:,.{digits}f}"


def metric_value(metric: str, v: float | None) -> str:
    """Format a KPI value for display according to its unit."""
    kind = kind_of(metric)
    if v is None:
        return NA
    if kind == "percent":
        return percent(v, 2 if abs(v) < 10 else 1)
    if kind == "money":
        return money2(v) if abs(v) < 1000 else money(v)
    return number(v)


def delta_points(latest: float | None, prior: float | None) -> str:
    if latest is None or prior is None:
        return ""
    d = latest - prior
    return f"{'+' if d >= 0 else '−'}{abs(d):.1f} pts"
