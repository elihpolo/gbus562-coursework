"""KPI cards for the dashboard and report snapshots, built from a kpis.KpiReport (deterministic numbers only)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import kpis
from services import formatting as fmt


@dataclass
class Card:
    label: str
    value: str                 # formatted, or "n/a"
    sub: str = ""              # for example the latest period and its change
    tip: str = ""              # why a value is n/a, or the metric's definition
    ok: bool = True
    tone: str = "neutral"      # good / watch / bad / neutral: only for meaningful favorable or unfavorable status
    sub_tone: str = "neutral"


def _raw_total(e: kpis.EntityKpis, field: str) -> float | None:
    v = e.totals_inputs.get(field)
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _why_missing(e: kpis.EntityKpis, key: str) -> str:
    reasons = {c[key].reason for _, c in e.periods if key in c and c[key].reason}
    return sorted(reasons)[0] if reasons else "not calculable"


def _latest_sub(e: kpis.EntityKpis, key: str) -> str:
    if not e.periods:
        return ""
    period, cells = e.periods[-1]
    cell = cells.get(key)
    if cell is None or not cell.ok:
        return ""
    text = f"{period}: {fmt.metric_value(key, cell.value)}"
    if fmt.kind_of(key) == "percent" and len(e.periods) > 1:
        prior = e.periods[-2][1].get(key)
        delta = fmt.delta_points(cell.value, prior.value if prior and prior.ok else None)
        if delta:
            text += f" ({delta} vs prior)"
    return text


def metric_card(e: kpis.EntityKpis, label: str, key: str) -> Card:
    cell = e.totals.get(key)
    if cell is not None and cell.ok:
        return Card(label, fmt.metric_value(key, cell.value), _latest_sub(e, key))
    return Card(label, fmt.NA, "", cell.reason if cell is not None and cell.reason else _why_missing(e, key), ok=False)


def raw_card(e: kpis.EntityKpis, label: str, field: str) -> Card:
    v = _raw_total(e, field)
    if v is None:
        return Card(label, fmt.NA, "", f"{field} is not provided or is blank in some periods", ok=False)
    return Card(label, fmt.money(v))


def growth_card(e: kpis.EntityKpis, label: str, key: str) -> Card:
    cell = e.growth.get(key)
    if cell is not None and cell.ok:
        return Card(label, fmt.percent(cell.value), e.growth_basis.get(key, ""))
    return Card(label, fmt.NA, "", cell.reason if cell is not None else "needs at least two periods", ok=False)


def overview_cards(e: kpis.EntityKpis) -> list[Card]:
    return [raw_card(e, "Total Revenue", "revenue"), metric_card(e, "Net Profit", "profit"),
            metric_card(e, "Profit Margin", "profit_margin_percent"),
            growth_card(e, "Revenue Growth", "revenue_change_overall_percent"),
            metric_card(e, "Labor Cost % of Revenue", "labor_cost_percent"),
            metric_card(e, "Revenue vs Budget", "revenue_variance_percent"),
            metric_card(e, "Revenue per Employee", "revenue_per_employee"),
            metric_card(e, "Capacity Utilization", "capacity_utilization_percent")]


def financial_cards(e: kpis.EntityKpis) -> list[Card]:
    return [raw_card(e, "Total Revenue", "revenue"), raw_card(e, "Total Expenses", "expenses"),
            metric_card(e, "Net Profit", "profit"), metric_card(e, "Profit Margin", "profit_margin_percent"),
            metric_card(e, "Gross Margin", "gross_margin_percent"),
            metric_card(e, "Expenses as % of Revenue", "expense_ratio_percent"),
            metric_card(e, "Revenue vs Budget", "revenue_variance_percent"),
            metric_card(e, "Expenses vs Budget", "expense_variance_percent")]


def operational_cards(e: kpis.EntityKpis) -> list[Card]:
    return [metric_card(e, "Labor Cost % of Revenue", "labor_cost_percent"),
            metric_card(e, "Revenue per Employee", "revenue_per_employee"),
            metric_card(e, "Revenue per Labor Hour", "revenue_per_labor_hour"),
            metric_card(e, "Units per Labor Hour", "units_per_labor_hour"),
            metric_card(e, "Cost per Unit", "cost_per_unit"),
            metric_card(e, "Revenue per Customer", "revenue_per_customer"),
            metric_card(e, "Capacity Utilization", "capacity_utilization_percent")]


def split(cards: list[Card]) -> tuple[list[Card], list[Card]]:
    """(cards with values, cards that are not calculable)."""
    return [c for c in cards if c.ok], [c for c in cards if not c.ok]


def snapshot(report: kpis.KpiReport) -> list[tuple[str, str]]:
    """Headline KPI (label, value) pairs for exported reports: the consolidated view, or the single entity."""
    e = report.headline_entity()
    cards = overview_cards(e) + [metric_card(e, "Gross Margin", "gross_margin_percent")]
    return [(f"{c.label} ({e.name})" if e.name != "All" else c.label, c.value) for c in cards if c.ok]


FINANCIAL_KEYS = ["profit", "profit_margin_percent", "expense_ratio_percent", "gross_profit", "gross_margin_percent",
                  "revenue_variance", "revenue_variance_percent", "expense_variance", "expense_variance_percent"]
OPERATIONAL_KEYS = ["labor_cost_percent", "revenue_per_employee", "revenue_per_labor_hour", "units_per_labor_hour",
                    "cost_per_unit", "revenue_per_customer", "capacity_utilization_percent"]


def period_table(e: kpis.EntityKpis, keys: list[str]):
    """Per-period metrics for one entity as a DataFrame (periods down, labelled metrics across). Only metrics
    with at least one calculable value are included; not-calculable cells are left empty."""
    import pandas as pd

    cols = [k for k in keys if any(cells[k].ok for _, cells in e.periods)]
    rows = {p: {kpis.LABELS[k]: cells[k].value for k in cols} for p, cells in e.periods}
    df = pd.DataFrame.from_dict(rows, orient="index", columns=[kpis.LABELS[k] for k in cols])
    df.index.name = "Period"
    return df


# ---------------------------------------------------------------------------------------------------------------
# Phase 3: grouped cards, tones, definitions and deterministic highlights. Everything is derived from KpiReport
# values (Python calculations); nothing here calls the AI, and descriptive trends are never presented as causes.
# ---------------------------------------------------------------------------------------------------------------

DEFINITIONS = {
    "profit": "Revenue minus total operating expenses.",
    "profit_margin_percent": "Profit divided by revenue, as a percentage. Recomputed from totals, never averaged.",
    "expense_ratio_percent": "Total operating expenses divided by revenue.",
    "gross_margin_percent": "(Revenue minus cost of goods sold) divided by revenue.",
    "revenue_variance_percent": "(Actual revenue minus budgeted revenue) divided by budgeted revenue. Positive = above budget.",
    "expense_variance_percent": "(Actual expenses minus budgeted expenses) divided by budgeted expenses. "
                                "Negative = under budget.",
    "labor_cost_percent": "Labor cost divided by revenue, as a percentage.",
    "revenue_per_employee": "Revenue for the selected periods divided by AVERAGE headcount over those periods "
                            "(headcount is a point-in-time count, so it is averaged across periods, not summed). "
                            "For several entities, headcount is first added across entities within each period. "
                            "Over a multi-period selection this is revenue per average employee for the whole "
                            "selection, not per month.",
    "revenue_per_labor_hour": "Revenue divided by labor hours worked.",
    "units_per_labor_hour": "Units produced or sold divided by labor hours worked.",
    "cost_per_unit": "Total operating expenses divided by units.",
    "revenue_per_customer": "Revenue divided by customers, transactions or visits.",
    "capacity_utilization_percent": "Customers or visits divided by available capacity, as a percentage.",
}


def variance_tone(metric: str, value: float | None) -> str:
    """Favorable / unfavorable status of a budget variance: revenue above budget and expenses below budget are
    favorable. Exactly on budget is neutral."""
    if value is None or value == 0:
        return "neutral"
    if metric.startswith("revenue_variance"):
        return "good" if value > 0 else "bad"
    if metric.startswith("expense_variance"):
        return "good" if value < 0 else "bad"
    return "neutral"


def _signed_pct(v: float | None, digits: int = 1) -> str:
    return fmt.NA if v is None else f"{'+' if v >= 0 else '-'}{abs(v):.{digits}f}%"


def _signed_money(v: float | None) -> str:
    return fmt.NA if v is None else f"{'+' if v >= 0 else '-'}${abs(v):,.0f}"


def _updown_tone(v: float | None, up_is_good: bool = True) -> str:
    if v is None or v == 0:
        return "neutral"
    return "good" if (v > 0) == up_is_good else "bad"


def defined(card: Card, key: str) -> Card:
    """Attach the metric's definition as a tooltip (value cards keep the not-calculable reason instead)."""
    if card.ok and key in DEFINITIONS:
        card.tip = DEFINITIONS[key]
    return card


def tone_card(e: kpis.EntityKpis, label: str, key: str) -> Card:
    """metric_card with definition tooltip and, for budget variances and negative profit, a status tone."""
    card = defined(metric_card(e, label, key), key)
    cell = e.totals.get(key)
    if card.ok and cell is not None:
        if key.endswith("variance_percent") or key.endswith("variance"):
            card.tone = variance_tone(key, cell.value)
        elif key in ("profit", "profit_margin_percent", "gross_margin_percent", "gross_profit") and cell.value < 0:
            card.tone = "bad"
    return card


def _latest_raw(e: kpis.EntityKpis, field: str) -> tuple[str, float | None, float | None]:
    """(latest period label, latest value, prior value) of an input field; None where missing."""
    def val(row: dict) -> float | None:
        v = row.get(field)
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else v
    if not e.raw:
        return "", None, None
    prior = val(e.raw[-2]) if len(e.raw) > 1 else None
    return e.raw[-1]["period"], val(e.raw[-1]), prior


def selected_period_cards(e: kpis.EntityKpis) -> list[Card]:
    n = len(e.periods)
    sub = f"{e.periods[0][0]} to {e.periods[-1][0]}" if n > 1 else (e.periods[0][0] if n else "")
    cards = [raw_card(e, "Total Revenue", "revenue"), raw_card(e, "Total Expenses", "expenses"),
             tone_card(e, "Net Profit", "profit"), tone_card(e, "Profit Margin", "profit_margin_percent")]
    for c in cards:
        if c.ok:
            c.sub = f"Selected periods: {sub}"
    return cards


def latest_period_cards(e: kpis.EntityKpis) -> list[Card]:
    if not e.periods:
        return []
    period, cells = e.periods[-1]
    out = []
    for label, field in (("Revenue", "revenue"), ("Expenses", "expenses")):
        _p, v, _prior = _latest_raw(e, field)
        out.append(Card(f"Latest {label}", fmt.money(v), period) if v is not None else
                   Card(f"Latest {label}", fmt.NA, "", f"{field} is missing for {period}", ok=False))
    for label, key in (("Net Profit", "profit"), ("Profit Margin", "profit_margin_percent")):
        c = cells[key]
        card = (Card(f"Latest {label}", fmt.metric_value(key, c.value), period, DEFINITIONS.get(key, ""),
                     tone="bad" if c.value < 0 else "neutral") if c.ok else
                Card(f"Latest {label}", fmt.NA, "", c.reason or "not calculable", ok=False))
        out.append(card)
    return out


def change_cards(e: kpis.EntityKpis) -> list[Card]:
    """Latest period versus the prior period (period-over-period)."""
    if len(e.periods) < 2:
        return [Card("Period-over-Period Change", fmt.NA, "", "needs at least two reporting periods", ok=False)]
    basis = e.growth_basis.get("revenue_change_latest_percent", "")
    out = []
    for label, series in (("Revenue Change", "revenue"), ("Expense Change", "expenses"), ("Profit Change", "profit")):
        cell = e.growth.get(f"{series}_change_latest_percent")
        if cell is not None and cell.ok:
            tone = _updown_tone(cell.value, up_is_good=series != "expenses") if series != "expenses" else "neutral"
            out.append(Card(label, _signed_pct(cell.value), basis, tone=tone, sub_tone=tone))
        else:
            out.append(Card(label, fmt.NA, "", cell.reason if cell is not None else "not calculable", ok=False))
    cur, prev = e.periods[-1][1]["profit_margin_percent"], e.periods[-2][1]["profit_margin_percent"]
    if cur.ok and prev.ok:
        d = cur.value - prev.value
        tone = _updown_tone(d)
        out.append(Card("Margin Change", f"{'+' if d >= 0 else '-'}{abs(d):.1f} pts", basis + ", in percentage points",
                        tone=tone, sub_tone=tone))
    else:
        out.append(Card("Margin Change", fmt.NA, "", "profit margin is missing in one of the two periods", ok=False))
    return out


def financial_groups(e: kpis.EntityKpis) -> dict[str, list[Card]]:
    return {
        "Revenue": [raw_card(e, "Total Revenue", "revenue"), growth_card(e, "Revenue Growth (first to last)",
                                                                         "revenue_change_overall_percent"),
                    growth_card(e, "Revenue Change (latest period)", "revenue_change_latest_percent")],
        "Profitability": [raw_card(e, "Total Expenses", "expenses"), tone_card(e, "Net Profit", "profit"),
                          tone_card(e, "Profit Margin", "profit_margin_percent"),
                          tone_card(e, "Gross Margin", "gross_margin_percent"),
                          tone_card(e, "Expenses as % of Revenue", "expense_ratio_percent")],
        "Budget Performance": [tone_card(e, "Revenue vs Budget ($)", "revenue_variance"),
                               tone_card(e, "Revenue vs Budget (%)", "revenue_variance_percent"),
                               tone_card(e, "Expenses vs Budget ($)", "expense_variance"),
                               tone_card(e, "Expenses vs Budget (%)", "expense_variance_percent")]}


def operational_groups(e: kpis.EntityKpis) -> dict[str, list[Card]]:
    def hours_card() -> Card:
        v = _raw_total(e, "labor_hours")
        return (Card("Labor Hours", f"{v:,.0f}", "Total for selected periods", "Hours worked, summed over the selected "
                     "periods.") if v is not None else Card("Labor Hours", fmt.NA, "", "labor_hours is not provided "
                                                                                       "or is blank in some periods", ok=False))

    def headcount_card() -> Card:
        v = _raw_total(e, "headcount")
        return (Card("Average Headcount", f"{v:,.1f}", "Average across selected periods", "Employees (FTE) are a "
                     "point-in-time count, so they are averaged across periods and added across entities within a "
                     "period.") if v is not None else Card("Average Headcount", fmt.NA, "", "headcount is not provided "
                                                                                          "or is blank in some periods", ok=False))
    return {
        "Labor": [defined(metric_card(e, "Labor Cost % of Revenue", "labor_cost_percent"), "labor_cost_percent"),
                  hours_card(), headcount_card()],
        "Productivity": [defined(metric_card(e, "Revenue per Employee", "revenue_per_employee"), "revenue_per_employee"),
                         defined(metric_card(e, "Revenue per Labor Hour", "revenue_per_labor_hour"), "revenue_per_labor_hour"),
                         defined(metric_card(e, "Units per Labor Hour", "units_per_labor_hour"), "units_per_labor_hour"),
                         defined(metric_card(e, "Cost per Unit", "cost_per_unit"), "cost_per_unit")],
        "Customer Performance": [defined(metric_card(e, "Revenue per Customer", "revenue_per_customer"),
                                         "revenue_per_customer")],
        "Capacity": [defined(metric_card(e, "Capacity Utilization", "capacity_utilization_percent"),
                             "capacity_utilization_percent")]}


@dataclass
class Highlight:
    text: str
    tone: str = "neutral"


def _series(e: kpis.EntityKpis, key: str) -> list[tuple[str, float]]:
    return [(p, c[key].value) for p, c in e.periods if key in c and c[key].ok]


def _extremes(pts: list[tuple[str, float]]) -> tuple[tuple[str, float], tuple[str, float]] | None:
    return (max(pts, key=lambda x: x[1]), min(pts, key=lambda x: x[1])) if len(pts) >= 2 else None


def _real(report: kpis.KpiReport) -> list[kpis.EntityKpis]:
    return [x for x in report.entities if x.name != kpis.CONSOLIDATED]


def performance_highlights(report: kpis.KpiReport) -> list[Highlight]:
    """Plain-language facts taken directly from verified KPI values: no AI, no causes, nothing estimated."""
    e = report.headline_entity()
    out: list[Highlight] = []
    g = e.growth.get("revenue_change_overall_percent")
    if g is not None and g.ok:
        out.append(Highlight(f"Revenue changed {_signed_pct(g.value)} from {e.growth_basis['revenue_change_overall_percent']} "
                             f"({e.name if e.name != kpis.CONSOLIDATED else 'all selected entities'}).",
                             _updown_tone(g.value)))
    m = _extremes(_series(e, "profit_margin_percent"))
    if m:
        (hp, hv), (lp, lv) = m
        out.append(Highlight(f"Profit margin ranged from {fmt.percent(lv, 2)} in {lp} to {fmt.percent(hv, 2)} in {hp}."))
    losses = [p for p, v in _series(e, "profit") if v < 0]
    if losses:
        out.append(Highlight(f"Net loss in {len(losses)} of {len(e.periods)} periods: {', '.join(losses[:6])}"
                             f"{'...' if len(losses) > 6 else ''}.", "bad"))
    elif _series(e, "profit"):
        out.append(Highlight(f"Net profit was positive in all {len(_series(e, 'profit'))} reported periods.", "good"))
    for key, label in (("revenue_variance", "Revenue"), ("expense_variance", "Expenses")):
        pts = _series(e, key)
        if not pts:
            continue
        total = _raw_total_variance(e, key)
        tone = variance_tone(key, total) if total is not None else "neutral"
        verdict = {"good": "favorable", "bad": "unfavorable"}.get(tone, "on budget")
        amount = f" ({_signed_money(total)} versus budget over the selected periods; {verdict})" if total is not None else ""
        if label == "Revenue":
            n = sum(v < 0 for _p, v in pts)
            text = (f"Revenue was below budget in {n} of {len(pts)} periods{amount}." if n else
                    f"Revenue met or exceeded budget in all {len(pts)} periods{amount}.")
        else:
            n = sum(v > 0 for _p, v in pts)
            text = (f"Expenses were above budget in {n} of {len(pts)} periods{amount}." if n else
                    f"Expenses were at or under budget in all {len(pts)} periods{amount}.")
        out.append(Highlight(text, tone))
    reals = _real(report)
    if len(reals) > 1:
        ranked = sorted(((x.name, x.totals["profit_margin_percent"].value) for x in reals
                         if x.totals["profit_margin_percent"].ok), key=lambda t: t[1])
        if len(ranked) > 1:
            (lo_n, lo_v), (hi_n, hi_v) = ranked[0], ranked[-1]
            out.append(Highlight(f"{hi_n} has the highest profit margin over the selected periods ({fmt.percent(hi_v, 2)}) "
                                 f"and {lo_n} the lowest ({fmt.percent(lo_v, 2)}); a gap of {abs(hi_v - lo_v):.1f} percentage points."))
        dollars = sorted(((x.name, x.totals["profit"].value) for x in reals if x.totals["profit"].ok), key=lambda t: t[1])
        if len(dollars) > 1:
            out.append(Highlight(f"In dollars, {dollars[-1][0]} earned the most profit ({fmt.money(dollars[-1][1])}) and "
                                 f"{dollars[0][0]} the least ({fmt.money(dollars[0][1])})."))
    return out


def _raw_total_variance(e: kpis.EntityKpis, key: str) -> float | None:
    c = e.totals.get(key)
    return c.value if c is not None and c.ok else None


def operational_observations(report: kpis.KpiReport) -> list[Highlight]:
    """Descriptive operational observations from KPI values. They describe what changed, never why."""
    e = report.headline_entity()
    out: list[Highlight] = []
    lab = _series(e, "labor_cost_percent")
    if len(lab) >= 2:
        d = lab[-1][1] - lab[0][1]
        out.append(Highlight(f"Labor cost was {fmt.percent(lab[0][1], 1)} of revenue in {lab[0][0]} and "
                             f"{fmt.percent(lab[-1][1], 1)} in {lab[-1][0]} ({'+' if d >= 0 else '-'}{abs(d):.1f} pts).",
                             _updown_tone(d, up_is_good=False)))
    rph = _series(e, "revenue_per_labor_hour")
    if len(rph) >= 2:
        out.append(Highlight(f"Revenue per labor hour moved from {fmt.money2(rph[0][1])} ({rph[0][0]}) to "
                             f"{fmt.money2(rph[-1][1])} ({rph[-1][0]}).", _updown_tone(rph[-1][1] - rph[0][1])))
    uph = _series(e, "units_per_labor_hour")
    if len(uph) >= 2:
        out.append(Highlight(f"Units per labor hour moved from {uph[0][1]:.2f} ({uph[0][0]}) to {uph[-1][1]:.2f} "
                             f"({uph[-1][0]}).", _updown_tone(uph[-1][1] - uph[0][1])))
    cap = _extremes(_series(e, "capacity_utilization_percent"))
    if cap:
        (hp, hv), (lp, lv) = cap
        out.append(Highlight(f"Capacity utilization ranged from {fmt.percent(lv, 1)} in {lp} to {fmt.percent(hv, 1)} in {hp}."))
    reals = _real(report)
    if len(reals) > 1:
        ranked = sorted(((x.name, x.totals["labor_cost_percent"].value) for x in reals
                         if x.totals["labor_cost_percent"].ok), key=lambda t: t[1])
        if len(ranked) > 1:
            out.append(Highlight(f"{ranked[-1][0]} has the higher labor cost ratio over the selected periods "
                                 f"({fmt.percent(ranked[-1][1], 1)} of revenue versus {fmt.percent(ranked[0][1], 1)} "
                                 f"at {ranked[0][0]})."))
    if out:
        out.append(Highlight("These observations describe trends in the data. They do not establish what caused them."))
    return out


# --- tables with short headings, and entity comparison ----------------------------------------------------------

SHORT = {"profit": "Profit ($)", "profit_margin_percent": "Margin (%)", "expense_ratio_percent": "Expense Ratio (%)",
         "gross_profit": "Gross Profit ($)", "gross_margin_percent": "Gross Margin (%)",
         "revenue_variance": "Rev vs Budget ($)", "revenue_variance_percent": "Rev vs Budget (%)",
         "expense_variance": "Exp vs Budget ($)", "expense_variance_percent": "Exp vs Budget (%)",
         "labor_cost_percent": "Labor Cost (%)", "revenue_per_employee": "Rev / Employee ($)",
         "revenue_per_labor_hour": "Rev / Labor Hr ($)", "units_per_labor_hour": "Units / Labor Hr",
         "cost_per_unit": "Cost / Unit ($)", "revenue_per_customer": "Rev / Customer ($)",
         "capacity_utilization_percent": "Utilization (%)"}


def display_table(e: kpis.EntityKpis, keys: list[str], inputs: tuple[tuple[str, str], ...] = ()):
    """(numeric DataFrame with short headings, {heading: display function}, {heading: metric key}).
    Only metrics with at least one calculable value are included; not-calculable cells stay empty."""
    import pandas as pd

    cols = [k for k in keys if any(cells[k].ok for _, cells in e.periods)]
    df = pd.DataFrame.from_dict({p: {SHORT[k]: cells[k].value for k in cols} for p, cells in e.periods},
                                orient="index", columns=[SHORT[k] for k in cols])
    df.index.name = "Period"
    formats = {SHORT[k]: (lambda v, k=k: fmt.NA if v is None or v != v else fmt.metric_value(k, v)) for k in cols}
    metric_of = {SHORT[k]: k for k in cols}
    for pos, (label, field) in enumerate(inputs):             # raw inputs (for example revenue) before the KPIs
        vals = [r.get(field) for r in e.raw]
        if any(v is not None and v == v for v in vals):
            df.insert(pos, label, [None if v is None or v != v else v for v in vals])
            formats[label] = lambda v: fmt.NA if v is None or v != v else fmt.money(v)
            metric_of[label] = field
    return df, formats, metric_of


def style_table(df, formats: dict, metric_of: dict):
    """A pandas Styler: currency and percent formats, and favorable (green) / unfavorable (red) budget variances."""
    def tone(col: str):
        key = metric_of[col]
        def f(v):
            t = variance_tone(key, None if v != v else v) if "variance" in key else ("bad" if key in (
                "profit", "profit_margin_percent") and v == v and v < 0 else "neutral")
            return {"good": "color: #2E7D5B; font-weight: 600", "bad": "color: #B4533C; font-weight: 600"}.get(t, "")
        return f
    styler = df.style.format({c: fn for c, fn in formats.items()}, na_rep=fmt.NA)
    for col in df.columns:
        styler = styler.map(tone(col), subset=[col])
    return styler


def entity_comparison(report: kpis.KpiReport, keys: list[str]):
    """One row per entity (dollar columns and percent columns labelled separately) from each entity's totals."""
    import pandas as pd

    rows = {}
    for e in report.entities:
        if e.name == kpis.CONSOLIDATED:
            continue
        row = {}
        for label, field in (("Revenue ($)", "revenue"), ("Expenses ($)", "expenses")):
            v = _raw_total(e, field)
            if v is not None:
                row[label] = v
        for k in keys:
            c = e.totals.get(k)
            if c is not None and c.ok:
                row[SHORT[k]] = c.value
        rows[e.name] = row
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index.name = "Entity"
    return df.dropna(axis=1, how="all")


def suggested_questions(report: kpis.KpiReport | None) -> list[str]:
    """Business questions that fit the data actually loaded (nothing is suggested that the data cannot support)."""
    if report is None:
        return ["What are the most important metrics to track for a small business, and why?"]
    ds = report.dataset
    have = set(ds.numeric_present)
    real = [x for x in report.entities if x.name != kpis.CONSOLIDATED]
    qs = []
    if len(real) > 1:
        qs.append(f"Which of {', '.join(x.name for x in real[:3])} needs the most attention, and why?")
    qs.append("What are the main drivers of profitability, and what should we do first?")
    if {"budget_revenue", "budget_expenses"} & have:
        qs.append("Where are we missing budget, by how much, and which gaps matter most?")
    if {"labor_cost", "labor_hours"} & have:
        qs.append("Where are we losing labor efficiency, and what would we need to confirm before acting?")
    if "capacity" in have:
        qs.append("How can we improve capacity utilization in the weakest periods?")
    if any(v < 0 for e in report.entities[:1] for _p, v in _series(e, "profit")):
        qs.append("What do the loss-making periods have in common, and what data would explain them?")
    qs.append("What data is missing that would make this analysis more reliable?")
    return qs[:5]
