"""Deterministic KPI engine: turns a validated Dataset into metrics, using only calc_tools.

Every value comes from calc_tools.run_tool (the same functions the Data Analyst agent can call). A metric
is calculated only when all of its inputs are present and valid; otherwise it is reported as not
calculable with the reason. Nothing is estimated.

For each entity (and a consolidated "ALL ENTITIES" view when there are several):
  - periods: every row metric for every reporting period
  - totals:  the same metrics over all periods. Money, units, hours, customers and capacity are summed over
             periods; headcount is a point-in-time count, so it is averaged over periods (never summed). Ratios
             are always recomputed from these totals, never averaged. A total input is only available if every
             period has a value for that field.
  - growth:  percent change latest-vs-previous period (only if consecutive) and first-to-last period,
             for revenue, expenses and profit.
KpiReport.to_text() renders the prompt block for the agents; to_log_entries() the verified-results entry
passed to the QA Reviewer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

import calc_tools
from data_loader import Dataset

CONSOLIDATED = "ALL ENTITIES"
MAX_PERIODS_SHOWN = 12
MAX_ISSUES_SHOWN = 25

# (key, label, tool, {tool argument: dataset field}, key in the tool's result)
ROW_METRICS: tuple[tuple[str, str, str, dict[str, str], str], ...] = (
    ("profit", "Profit ($)", "profit", {"revenue": "revenue", "expenses": "expenses"}, "profit"),
    ("profit_margin_percent", "Profit margin (%)", "profit_margin",
     {"revenue": "revenue", "expenses": "expenses"}, "profit_margin_percent"),
    ("expense_ratio_percent", "Expenses as % of revenue", "expense_ratio",
     {"expenses": "expenses", "revenue": "revenue"}, "expense_ratio_percent"),
    ("gross_profit", "Gross profit ($)", "gross_profit", {"revenue": "revenue", "cogs": "cogs"}, "gross_profit"),
    ("gross_margin_percent", "Gross margin (%)", "gross_margin",
     {"revenue": "revenue", "cogs": "cogs"}, "gross_margin_percent"),
    ("labor_cost_percent", "Labor cost as % of revenue", "labor_cost_percent",
     {"labor_cost": "labor_cost", "revenue": "revenue"}, "labor_cost_percent"),
    ("revenue_per_employee", "Revenue per employee ($)", "revenue_per_employee",
     {"revenue": "revenue", "headcount": "headcount"}, "revenue_per_employee"),
    ("revenue_per_labor_hour", "Revenue per labor hour ($)", "revenue_per_labor_hour",
     {"revenue": "revenue", "labor_hours": "labor_hours"}, "revenue_per_labor_hour"),
    ("units_per_labor_hour", "Units per labor hour", "labor_productivity",
     {"output_units": "units_output", "labor_hours": "labor_hours"}, "units_per_labor_hour"),
    ("cost_per_unit", "Cost per unit ($)", "cost_per_unit",
     {"expenses": "expenses", "units": "units_output"}, "cost_per_unit"),
    ("revenue_per_customer", "Revenue per customer ($)", "revenue_per_customer",
     {"revenue": "revenue", "customers": "customers"}, "revenue_per_customer"),
    ("capacity_utilization_percent", "Capacity utilization (%)", "capacity_utilization",
     {"used": "customers", "capacity": "capacity"}, "capacity_utilization_percent"),
    ("revenue_variance", "Revenue vs budget ($, actual - budget)", "budget_variance",
     {"actual": "revenue", "budget": "budget_revenue"}, "variance"),
    ("revenue_variance_percent", "Revenue vs budget (%)", "budget_variance",
     {"actual": "revenue", "budget": "budget_revenue"}, "variance_percent"),
    ("expense_variance", "Expenses vs budget ($, actual - budget)", "budget_variance",
     {"actual": "expenses", "budget": "budget_expenses"}, "variance"),
    ("expense_variance_percent", "Expenses vs budget (%)", "budget_variance",
     {"actual": "expenses", "budget": "budget_expenses"}, "variance_percent"),
)
LABELS = {key: label for key, label, *_ in ROW_METRICS}

GROWTH_SERIES = ("revenue", "expenses", "profit")
YOY_STEP = {"monthly": 12, "quarterly": 4, "annual": 1}      # periods between a period and its prior-year counterpart

# Printed in the agents' input (and given to the QA Reviewer) so that signs and growth terms are never guessed.
BUDGET_CONVENTION = (
    "BUDGET VARIANCE SIGN CONVENTION: every variance = actual minus budget. revenue_variance and "
    "revenue_variance_percent: NEGATIVE = revenue BELOW budget (unfavorable), POSITIVE = ABOVE budget (favorable). "
    "expense_variance and expense_variance_percent: NEGATIVE = expenses UNDER budget (favorable), POSITIVE = expenses "
    "OVER budget (unfavorable). Example: expense_variance_percent=-0.36 means expenses were 0.36% UNDER budget.")
GROWTH_CONVENTION = (
    "GROWTH TERMS: 'latest' (e.g. revenue_change_latest_percent) = the last period versus the period just before it "
    "(period-over-period). 'overall' (e.g. profit_change_overall_percent) = the first period versus the last period "
    "of the data shown (first-to-last); it is NOT year-over-year. 'yoy' (e.g. revenue_change_yoy_percent) = the latest "
    "period versus the same period one year earlier. Use these terms exactly; never call a first-to-last or "
    "period-over-period change 'year-over-year' or 'annual' growth.")
PER_EMPLOYEE_CONVENTION = (
    "revenue_per_employee in a per-period row is that single period's revenue per employee; in the Totals line it is "
    "revenue for all periods shown divided by average headcount. The two are not comparable.")


@dataclass
class Cell:
    value: float | None
    reason: str = ""                       # why it could not be calculated
    inputs: dict[str, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.value is not None


@dataclass
class EntityKpis:
    name: str
    periods: list[tuple[str, dict[str, Cell]]]       # ordered, one entry per reporting period
    totals: dict[str, Cell]
    growth: dict[str, Cell]
    growth_basis: dict[str, str]
    notes: list[str] = field(default_factory=list)
    totals_inputs: dict[str, float] = field(default_factory=dict)     # summed inputs (NaN = incomplete), for display
    raw: list[dict] = field(default_factory=list)                     # the per-period input rows, for charts


@dataclass
class KpiReport:
    dataset: Dataset
    entities: list[EntityKpis]

    # -- rendering ----------------------------------------------------------------------------------

    def to_text(self, max_periods: int = MAX_PERIODS_SHOWN, metric_keys: list[str] | None = None) -> str:
        ds = self.dataset
        periods = sorted(set(ds.frame["period"]), key=lambda p: ds.frame.loc[ds.frame["period"] == p, "ordinal"].iloc[0])
        lines = [f"DATASET: {ds.name} ({ds.source}); {ds.granularity} periods {periods[0]} to {periods[-1]} "
                 f"({len(periods)} periods); entities: {', '.join(ds.entities)}",
                 f"FIELDS PROVIDED: {', '.join(ds.numeric_present)}",
                 "FIELDS NOT PROVIDED: " + (", ".join(ds.numeric_absent) or "none")]
        shown_issues = sorted(ds.issues, key=lambda i: i.severity == "info")      # errors and warnings first
        lines.append(f"DATA QUALITY ({len(ds.errors())} errors, "
                     f"{sum(i.severity == 'warning' for i in ds.issues)} warnings):" if ds.issues else "DATA QUALITY: no issues found")
        lines += [f"  - {i}" for i in shown_issues[:MAX_ISSUES_SHOWN]]
        if len(shown_issues) > MAX_ISSUES_SHOWN:
            lines.append(f"  - ... {len(shown_issues) - MAX_ISSUES_SHOWN} more issues not shown")
        lines.append("All figures below were computed and validated by deterministic Python tools. Dollar amounts "
                     "are in dollars; metrics ending in (%) are percentages. n/a = not calculable.")
        lines += self.conventions()
        for e in self.entities:
            lines += ["", f"=== {e.name} ==="] + _entity_text(e, max_periods, metric_keys)
        return "\n".join(lines)

    def has_yoy(self) -> bool:
        """True if at least one entity has a calculable year-over-year growth figure."""
        return any(c.ok for e in self.entities for k, c in e.growth.items() if k.endswith("_yoy_percent"))

    def conventions(self) -> list[str]:
        """Sign and terminology rules printed with the data, so the agents never have to guess them."""
        ds = self.dataset
        periods = sorted(set(ds.frame["period"]), key=lambda p: ds.frame.loc[ds.frame["period"] == p, "ordinal"].iloc[0])
        if self.has_yoy():
            yoy = ("YEAR-OVER-YEAR: calculated (keys ending _yoy_percent) for the latest period versus the same period "
                   "one year earlier.")
        else:
            yoy = (f"YEAR-OVER-YEAR: NOT CALCULABLE. The data covers {len(periods)} {ds.granularity} period(s), "
                   f"{periods[0]} to {periods[-1]}, with no prior-year counterpart. Do not describe any change as "
                   "year-over-year, annual or compared with last year.")
        return ["CONVENTIONS (apply exactly):", "  - " + BUDGET_CONVENTION, "  - " + GROWTH_CONVENTION, "  - " + yoy,
                "  - " + PER_EMPLOYEE_CONVENTION]

    def to_log_entries(self, max_periods: int = MAX_PERIODS_SHOWN, metric_keys: list[str] | None = None) -> list[dict]:
        """One entry in the format of the Data Analyst's tool-call log, for the QA Reviewer."""
        result: dict = {}
        for e in self.entities:
            shown = e.periods[-max_periods:]
            result[e.name] = {
                "periods": {p: _ok_values(cells, metric_keys) for p, cells in shown},
                "totals_all_periods": _ok_values(e.totals, metric_keys),
                "growth": {k: {"basis": e.growth_basis.get(k, ""), "value": c.value}
                           for k, c in e.growth.items() if c.ok},
            }
        ds = self.dataset
        result["conventions"] = self.conventions()
        return [{"tool": "python_kpi_engine", "inputs": {"dataset": ds.name, "source": ds.source,
                                                         "rows_used": len(ds.frame)}, "result": result}]


    # -- tables for the dashboard --------------------------------------------------------------------

    def to_frame(self) -> pd.DataFrame:
        """Long table of every calculable per-period metric: entity, period, metric, label, value."""
        rows = [{"entity": e.name, "period": p, "metric": k, "label": LABELS[k], "value": c.value}
                for e in self.entities for p, cells in e.periods for k, c in cells.items() if c.ok]
        return pd.DataFrame(rows, columns=["entity", "period", "metric", "label", "value"])

    def entity(self, name: str) -> EntityKpis | None:
        return next((e for e in self.entities if e.name == name), None)

    def headline_entity(self) -> EntityKpis:
        """The consolidated view when there is one, otherwise the only entity."""
        return self.entity(CONSOLIDATED) or self.entities[0]


# Analysis categories the user can select; each limits which metrics are sent to the agents.
ANALYSIS_CATEGORIES: dict[str, list[str] | None] = {
    "Profitability": ["profit", "profit_margin_percent", "expense_ratio_percent", "gross_profit", "gross_margin_percent"],
    "Labor & Productivity": ["labor_cost_percent", "revenue_per_employee", "revenue_per_labor_hour",
                             "units_per_labor_hour", "cost_per_unit"],
    "Budget Performance": ["revenue_variance", "revenue_variance_percent", "expense_variance", "expense_variance_percent"],
    "Customer & Capacity": ["revenue_per_customer", "capacity_utilization_percent"],
    "Growth & Trends": ["profit", "profit_margin_percent"],
    "Process Improvement": None,                     # None = every metric
}


def metric_keys_for(categories: list[str] | None) -> list[str] | None:
    """The union of the selected categories' metrics, or None (all metrics) if none are selected."""
    if not categories:
        return None
    keys: list[str] = []
    for c in categories:
        if c not in ANALYSIS_CATEGORIES:
            raise ValueError(f"unknown analysis category {c!r}")
        if ANALYSIS_CATEGORIES[c] is None:
            return None
        keys += [k for k in ANALYSIS_CATEGORIES[c] if k not in keys]
    return [k for k, *_ in ROW_METRICS if k in keys]


def _ok_values(cells: dict[str, Cell], keys: list[str] | None = None) -> dict[str, float]:
    return {k: c.value for k, c in cells.items() if c.ok and (keys is None or k in keys)}


def _fmt(v: float | None) -> str:
    if v is None:
        return "n/a"
    text = f"{v:.2f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def _entity_text(e: EntityKpis, max_periods: int, metric_keys: list[str] | None = None) -> list[str]:
    shown = e.periods[-max_periods:]
    wanted = [k for k, *_ in ROW_METRICS if metric_keys is None or k in metric_keys]
    keys = [k for k in wanted if any(cells[k].ok for _, cells in shown)]
    lines = []
    if keys:
        head = f"Per-period metrics (latest {len(shown)} of {len(e.periods)} periods):"
        lines += [head, "| period | " + " | ".join(keys) + " |", "|" + "---|" * (len(keys) + 1)]
        for p, cells in shown:
            lines.append(f"| {p} | " + " | ".join(_fmt(cells[k].value) for k in keys) + " |")
    total_ok = [f"{k}={_fmt(c.value)}" for k, c in e.totals.items() if c.ok and k in wanted]
    if total_ok:
        lines.append(f"Totals over all {len(e.periods)} periods (headcount = average): " + "; ".join(total_ok))
    growth_ok = [f"{k} [{e.growth_basis.get(k, '')}]={_fmt(c.value)}" for k, c in e.growth.items() if c.ok]
    if growth_ok:
        lines.append("Growth (percent change; the basis of each figure is in brackets): " + "; ".join(growth_ok))
    never = {}
    for k in wanted:
        if not any(cells[k].ok for _, cells in e.periods):
            reasons = {cells[k].reason for _, cells in e.periods if cells[k].reason}
            never[k] = sorted(reasons)[0] if reasons else "not calculable"
    for k, c in e.growth.items():
        if not c.ok:
            never[k] = c.reason
    if never:
        lines.append("NOT CALCULABLE: " + "; ".join(f"{k} ({r})" for k, r in never.items()))
    lines += [f"NOTE: {n}" for n in e.notes]
    return lines


# ---------------------------------------------------------------------------
# Computation
# ---------------------------------------------------------------------------

def _present(values: dict[str, float], f: str) -> bool:
    return f in values and not math.isnan(values[f])


def row_metrics(values: dict[str, float], absent: set[str]) -> dict[str, Cell]:
    """All row metrics for one period's values. `absent` = fields the file did not provide at all."""
    cells: dict[str, Cell] = {}
    for key, _label, tool, args, result_key in ROW_METRICS:
        missing = [f for f in args.values() if not _present(values, f)]
        if missing:
            why = ", ".join(f"{f} not provided" if f in absent else f"{f} is blank or invalid" for f in missing)
            cells[key] = Cell(None, "missing input: " + why)
            continue
        inputs = {f: values[f] for f in args.values()}
        out = calc_tools.run_tool(tool, {a: values[f] for a, f in args.items()})
        cells[key] = Cell(None, out["error"], inputs) if "error" in out else Cell(out[result_key], "", inputs)
    return cells


def _change(old: float | None, new: float | None, what: str) -> Cell:
    if old is None or new is None:
        return Cell(None, f"{what}: a required value is missing")
    if old <= 0:           # a percent change from a zero or negative base is misleading (a loss "improving" shows +)
        return Cell(None, f"{what}: the starting value is zero or negative, so a percent change is not meaningful")
    out = calc_tools.run_tool("percent_change", {"old": old, "new": new})
    if "error" in out:
        return Cell(None, f"{what}: {out['error']}")
    return Cell(out["percent_change"], "", {"old": old, "new": new})


def _entity_kpis(name: str, rows: list[dict], absent: set[str], numeric: list[str],
                 yoy_step: int | None = None) -> EntityKpis:
    """rows: dicts with period, ordinal and the numeric fields (NaN = missing), already sorted by ordinal."""
    periods = [(r["period"], row_metrics(r, absent)) for r in rows]

    # Totals: a field's total exists only if every period has a value for it.
    totals_in: dict[str, float] = {}
    for f in numeric:
        vals = [r[f] for r in rows]
        if any(math.isnan(v) for v in vals):
            totals_in[f] = float("nan")
        else:
            totals_in[f] = sum(vals) / len(vals) if f == "headcount" else sum(vals)
    totals = row_metrics(totals_in, absent)

    # Growth for revenue, expenses, profit.
    series: dict[str, list[float | None]] = {
        "revenue": [None if math.isnan(r.get("revenue", float("nan"))) else r["revenue"] for r in rows],
        "expenses": [None if math.isnan(r.get("expenses", float("nan"))) else r["expenses"] for r in rows],
        "profit": [cells["profit"].value for _, cells in periods],
    }
    growth: dict[str, Cell] = {}
    basis: dict[str, str] = {}
    if len(rows) >= 2:
        last, prev = rows[-1], rows[-2]
        consecutive = last["ordinal"] - prev["ordinal"] == 1
        basis["latest"] = f"{last['period']} vs {prev['period']} (period-over-period)"
        basis["overall"] = f"{rows[0]['period']} to {last['period']} (first-to-last, not year-over-year)"
        for s in GROWTH_SERIES:
            growth[f"{s}_change_latest_percent"] = (
                _change(series[s][-2], series[s][-1], s) if consecutive
                else Cell(None, f"{s}: the last two reported periods are not consecutive"))
            growth[f"{s}_change_overall_percent"] = _change(series[s][0], series[s][-1], s)
    basis_by_key = {k: basis["latest" if "latest" in k else "overall"] for k in growth}
    if len(rows) >= 2 and yoy_step:                  # year-over-year: latest period vs the same period a year earlier
        last = rows[-1]
        prior_i = next((i for i, r in enumerate(rows) if r["ordinal"] == last["ordinal"] - yoy_step), None)
        for s_ in GROWTH_SERIES:
            key = f"{s_}_change_yoy_percent"
            if prior_i is None:
                growth[key] = Cell(None, f"{s_}: no prior-year period in the data, so year-over-year growth is not "
                                         "calculable")
            else:
                growth[key] = _change(series[s_][prior_i], series[s_][-1], s_)
                basis_by_key[key] = f"{last['period']} vs {rows[prior_i]['period']} (year-over-year)"
    notes: list[str] = []
    if any(b["ordinal"] - a["ordinal"] != 1 for a, b in zip(rows, rows[1:])):
        notes.append("Some periods are missing, so totals cover only the periods reported.")
    return EntityKpis(name, periods, totals, growth, basis_by_key, notes, totals_in, rows)


def compute_kpis(ds: Dataset) -> KpiReport:
    if not ds.usable:
        raise ValueError("The dataset is not usable; fix the reported errors first")
    absent = set(ds.numeric_absent)
    numeric = ds.numeric_present
    frame = ds.frame.sort_values(["entity", "ordinal"], kind="stable")
    by_entity = {e: g.to_dict("records") for e, g in frame.groupby("entity", sort=False)}
    ordered = {e: by_entity[e] for e in ds.entities}
    step = YOY_STEP.get(ds.granularity or "")
    entities = [_entity_kpis(e, rows, absent, numeric, step) for e, rows in ordered.items()]

    if len(ordered) > 1:
        common = set.intersection(*({r["ordinal"] for r in rows} for rows in ordered.values()))
        merged = []
        for o in sorted(common):
            parts = [next(r for r in rows if r["ordinal"] == o) for rows in ordered.values()]
            row = {"period": parts[0]["period"], "ordinal": o}
            for f in numeric:
                vals = [p[f] for p in parts]
                row[f] = float("nan") if any(math.isnan(v) for v in vals) else sum(vals)
            merged.append(row)
        if merged:
            consolidated = _entity_kpis(CONSOLIDATED, merged, absent, numeric, step)
            consolidated.notes.append(
                "Consolidated by adding the entities' amounts, counts and headcount within each period (only periods "
                "where every entity reported, and only fields every entity has); ratios are recomputed from those "
                "sums, never averaged. Adding units assumes every entity measures units the same way.")
            entities.append(consolidated)
    return KpiReport(ds, entities)
