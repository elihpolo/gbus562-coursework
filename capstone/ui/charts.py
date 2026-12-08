"""Plotly figure builders. Pure functions (data in, figure out): every plotted number comes from kpis.py."""

from __future__ import annotations

import math

import plotly.graph_objects as go

import kpis
from services import formatting as fmt
from ui.theme import BLUE, BORDER, COLORWAY, INK, NAVY, SLATE


_KIND_FMT = {"money": ("$,.0f", "%{y:$,.0f}", ""), "money2": ("$,.2f", "%{y:$,.2f}", ""),
             "percent": (".1f", "%{y:.2f}%", "%"), "number": (",.2f", "%{y:,.2f}", "")}


def _kind(yfmt: str | None) -> str:
    """Value kind from an older-style tick format ("$,.2f" money with cents, "$..." money, else a plain number)."""
    if yfmt and yfmt.startswith("$"):
        return "money2" if ".2f" in yfmt else "money"
    return "number"


def metric_kind(metric: str) -> str:
    """Display kind of a KPI key: percent, money (whole dollars), money2 (cents) or number."""
    k = fmt.kind_of(metric)
    return "money2" if metric in ("cost_per_unit", "revenue_per_customer") else k


def _style(fig: go.Figure, title: str, height: int = 360, ytitle: str = "", yfmt: str | None = None,
           kind: str | None = None) -> go.Figure:
    kind = kind or _kind(yfmt)
    tick, hover, suffix = _KIND_FMT[kind]
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=NAVY), x=0.0, xanchor="left", y=0.97, yanchor="top"),
        height=height, template="plotly_white", colorway=COLORWAY, hovermode="x unified",
        font=dict(family="Segoe UI, Helvetica, Arial, sans-serif", color=INK, size=12),
        margin=dict(l=16, r=16, t=64, b=96), plot_bgcolor="#fff", paper_bgcolor="#fff",
        legend=dict(orientation="h", yanchor="top", y=-0.30, xanchor="left", x=0, title_text=""),
        hoverlabel=dict(bgcolor="#fff", bordercolor=BORDER, font=dict(color=INK, size=12)))
    fig.update_xaxes(showgrid=False, linecolor=BORDER, type="category", automargin=True, tickangle=-35 if len(
        {x for t in fig.data for x in (t.x if t.x is not None else [])}) > 8 else 0)
    fig.update_yaxes(gridcolor="#E8EDF3", zeroline=True, zerolinecolor=BORDER, title_text=ytitle, automargin=True,
                     tickformat=tick, ticksuffix=suffix)
    for t in fig.data:
        if t.type in ("scatter", "bar") and not getattr(t, "hovertemplate", None):
            t.hovertemplate = f"{t.name}: {hover}<extra></extra>" if t.name else f"{hover}<extra></extra>"
    return fig


def entity_options(report: kpis.KpiReport) -> list[str]:
    """Entity views available for a chart: the consolidated view first (when there is one), then each entity."""
    names = [e.name for e in report.entities]
    return ([kpis.CONSOLIDATED] if kpis.CONSOLIDATED in names else []) + [n for n in names if n != kpis.CONSOLIDATED]


def _real_entities(report: kpis.KpiReport) -> list[kpis.EntityKpis]:
    return [e for e in report.entities if e.name != kpis.CONSOLIDATED]


def revenue_expense_profit(e: kpis.EntityKpis) -> go.Figure | None:
    periods = [r["period"] for r in e.raw]
    rev = [None if math.isnan(r.get("revenue", math.nan)) else r["revenue"] for r in e.raw]
    exp = [None if math.isnan(r.get("expenses", math.nan)) else r["expenses"] for r in e.raw]
    profit = [cells["profit"].value for _, cells in e.periods]
    if not any(v is not None for v in rev + exp):
        return None
    fig = go.Figure()
    if any(v is not None for v in rev):
        fig.add_bar(x=periods, y=rev, name="Revenue", marker_color=NAVY)
    if any(v is not None for v in exp):
        fig.add_bar(x=periods, y=exp, name="Expenses", marker_color="#A9C1DB")
    if any(v is not None for v in profit):
        fig.add_scatter(x=periods, y=profit, name="Profit", mode="lines+markers", line=dict(color=BLUE, width=3))
    fig.update_layout(barmode="group")
    return _style(fig, f"Revenue, Expenses and Profit ($) — {e.name}", 360, "Dollars ($)", kind="money")


def _axis_title(kind: str) -> str:
    return {"money": "Dollars ($)", "money2": "Dollars ($)", "percent": "Percent (%)"}.get(kind, "")


def metric_lines(report: kpis.KpiReport, metric: str, title: str, include_consolidated: bool = False,
                 ytitle: str = "", yfmt: str | None = None) -> go.Figure | None:
    """One line per entity for a metric across periods."""
    df = report.to_frame()
    df = df[df["metric"] == metric]
    if not include_consolidated:
        df = df[df["entity"] != kpis.CONSOLIDATED]
    if df.empty:
        return None
    fig = go.Figure()
    for i, (name, g) in enumerate(df.groupby("entity", sort=False)):
        fig.add_scatter(x=g["period"], y=g["value"], name=name, mode="lines+markers",
                        line=dict(color=COLORWAY[i % len(COLORWAY)], width=2.5))
    kind = metric_kind(metric)
    return _style(fig, title, 340, ytitle or _axis_title(kind), kind=kind)


def multi_metric_lines(e: kpis.EntityKpis, metrics: list[str], title: str, ytitle: str = "") -> go.Figure | None:
    fig = go.Figure()
    for i, m in enumerate(metrics):
        pts = [(p, cells[m].value) for p, cells in e.periods if cells[m].ok]
        if pts:
            fig.add_scatter(x=[p for p, _ in pts], y=[v for _, v in pts], name=kpis.LABELS[m], mode="lines+markers",
                            line=dict(color=COLORWAY[i % len(COLORWAY)], width=2.5))
    return _style(fig, title, 340, ytitle or "Percent (%)", kind="percent") if fig.data else None


def variance_bars(report: kpis.KpiReport, metric: str, title: str, ytitle: str) -> go.Figure | None:
    df = report.to_frame()
    df = df[(df["metric"] == metric) & (df["entity"] != kpis.CONSOLIDATED)]
    if df.empty:
        return None
    fig = go.Figure()
    for i, (name, g) in enumerate(df.groupby("entity", sort=False)):
        fig.add_bar(x=g["period"], y=g["value"], name=name, marker_color=COLORWAY[i % len(COLORWAY)])
    fig.update_layout(barmode="group")
    return _style(fig, title, 340, ytitle or "Percent (%)", kind="percent")


def entity_totals(report: kpis.KpiReport, metric: str, title: str) -> go.Figure | None:
    """Bar per entity of a metric over all selected periods (computed from the entity's period totals)."""
    ents = [(e.name, e.totals[metric].value) for e in _real_entities(report) if e.totals[metric].ok]
    if len(ents) < 1:
        return None
    fig = go.Figure(go.Bar(x=[n for n, _ in ents], y=[v for _, v in ents], marker_color=[COLORWAY[i % len(COLORWAY)] for i in range(len(ents))],
                           text=[fmt.metric_value(metric, v) for _, v in ents], textposition="outside"))
    fig.update_layout(showlegend=False)
    kind = "percent" if metric.endswith("_percent") else ("money" if fmt.kind_of(metric) == "money" else "number")
    fig = _style(fig, title, 340, {"percent": "Percent (%)", "money": "Dollars ($)"}.get(kind, ""), kind=kind)
    fig.update_xaxes(type="category", tickangle=0)
    fig.update_yaxes(rangemode="tozero" if kind != "money" or all(v >= 0 for _, v in ents) else "normal")
    return fig


def utilization_heatmap(report: kpis.KpiReport) -> go.Figure | None:
    df = report.to_frame()
    df = df[(df["metric"] == "capacity_utilization_percent") & (df["entity"] != kpis.CONSOLIDATED)]
    if df.empty:
        return None
    pivot = df.pivot(index="entity", columns="period", values="value")
    fig = go.Figure(go.Heatmap(z=pivot.values, x=list(pivot.columns), y=list(pivot.index),
                               colorscale=[[0, "#EAF0F7"], [1, NAVY]], colorbar=dict(title="%"),
                               hovertemplate="%{y} %{x}: %{z:.1f}%<extra></extra>"))
    fig.update_layout(hovermode="closest")
    fig = _style(fig, "Capacity Utilization by Period (%)", 280, kind="percent")
    fig.update_yaxes(ticksuffix="", tickformat="", title_text="")      # the y axis lists entities, not percentages
    return fig


def hours_headcount(e: kpis.EntityKpis) -> go.Figure | None:
    """Labor hours (bars) and headcount (line, right axis) per period for one entity view."""
    def vals(field: str) -> list[float | None]:
        return [None if r.get(field) is None or math.isnan(r.get(field, math.nan)) else r[field] for r in e.raw]
    periods, hours, heads = [r["period"] for r in e.raw], vals("labor_hours"), vals("headcount")
    if not any(v is not None for v in hours + heads):
        return None
    fig = go.Figure()
    if any(v is not None for v in hours):
        fig.add_bar(x=periods, y=hours, name="Labor hours", marker_color=PALE_BLUE_BAR,
                    hovertemplate="Labor hours: %{y:,.0f}<extra></extra>")
    if any(v is not None for v in heads):
        fig.add_scatter(x=periods, y=heads, name="Headcount (right axis)", mode="lines+markers", yaxis="y2",
                        line=dict(color=NAVY, width=2.5), hovertemplate="Headcount: %{y:,.1f}<extra></extra>")
    fig = _style(fig, f"Labor Hours and Headcount — {e.name}", 340, "Labor hours", kind="number")
    fig.update_yaxes(tickformat=",.0f")
    fig.update_layout(yaxis2=dict(title="Headcount", overlaying="y", side="right", showgrid=False, tickformat=",.0f",
                                  rangemode="tozero"))
    return fig


PALE_BLUE_BAR = "#A9C1DB"
