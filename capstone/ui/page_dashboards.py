"""Executive Overview, Financial Analysis and Operational Analysis: deterministic KPIs and charts (no API calls)."""

from __future__ import annotations

import streamlit as st

from services import datasets, summary
from ui import charts, results, state, theme
from ui.state import Context


def _no_data(ctx: Context) -> bool:
    """Show the empty state and return True if there is nothing to display."""
    if ctx.report is not None:
        return False
    if ctx.dataset is not None and ctx.view is None:
        st.warning(ctx.scope)
    else:
        theme.banner("No data loaded yet. Load a demonstration dataset or your own file to see KPIs and charts. "
                     "Everything on this page is calculated locally and is free.")
        a, b = st.columns(2)
        first = next(iter(datasets.SAMPLES))
        if a.button("Load a sample dataset", type="primary", key=f"quick_{first}"):
            state.set_dataset(datasets.load_sample(first), first)
            st.rerun()
        b.button("Go to Data Management", on_click=state.goto, args=("Data Management",), key="goto_data")
    return True


def _show(fig, key: str) -> None:
    if fig is not None:
        st.plotly_chart(fig, width="stretch", key=key)


def _cards(cards: list[summary.Card]) -> None:
    theme.cards_row(cards, per_row=min(max(len(cards), 3), 5))


def _context_bar(ctx: Context) -> None:
    theme.context_bar([("Company", ctx.company or "Not specified"), ("Reporting period", ctx.period_label),
                       ("Entities", ctx.entities_label),
                       ("Data", st.session_state.get("dataset_label") or ctx.dataset.name)])


def _entity_picker(ctx: Context, key: str):
    options = charts.entity_options(ctx.report)
    name = st.selectbox("Entity view", options, key=f"{key}_{ctx.dataset_id}") if len(options) > 1 else options[0]
    return ctx.report.entity(name)


def _observations(items: list[summary.Highlight]) -> None:
    for h in items:
        theme.highlight(h.text, h.tone)


def _multi(ctx: Context) -> bool:
    return len([x for x in ctx.report.entities if x.name != "ALL ENTITIES"]) > 1


def overview(ctx: Context) -> None:
    theme.page_header("Executive Overview", "Headline performance for the current data and filters. "
                      "Calculated locally by Python; no AI is used on this page.")
    if _no_data(ctx):
        return
    _context_bar(ctx)
    e = ctx.report.headline_entity()
    if len(ctx.report.entities) > 1:
        theme.note(f"Figures are consolidated across the selected entities ({ctx.entities_label}); ratios are "
                   "recomputed from the sums, never averaged.")
    last = e.periods[-1][0] if e.periods else ""
    theme.group("Selected-period totals", "Everything in the selected reporting period range, added together.")
    _cards(summary.selected_period_cards(e))
    theme.group(f"Latest period ({last})", "The most recent reporting period only.")
    _cards(summary.latest_period_cards(e))
    theme.group("Period-over-period change", "Latest period compared with the one before it.")
    _cards(summary.change_cards(e))
    theme.group("Other headline indicators", "Over the selected period range.")
    _cards([summary.tone_card(e, "Revenue vs Budget (%)", "revenue_variance_percent"),
            summary.tone_card(e, "Expenses vs Budget (%)", "expense_variance_percent"),
            summary.defined(summary.metric_card(e, "Labor Cost % of Revenue", "labor_cost_percent"), "labor_cost_percent"),
            summary.defined(summary.metric_card(e, "Capacity Utilization", "capacity_utilization_percent"),
                            "capacity_utilization_percent")])

    theme.section("Performance Highlights")
    theme.note("Plain-language facts calculated directly from the verified KPIs above. They are not AI-generated and "
               "describe what the numbers show, not why.")
    highlights = summary.performance_highlights(ctx.report)
    _observations(highlights) if highlights else st.caption("Not enough calculable data for highlights.")

    n_err = len(ctx.dataset.errors())
    n_warn = sum(i.severity == "warning" for i in ctx.dataset.issues)
    if n_err or n_warn:
        theme.banner(f"Data quality: {n_err} errors and {n_warn} warnings. Affected values are excluded or flagged "
                     "— see Data Management.", tone="alert" if n_err else "warn")
    a, b = st.columns(2)
    with a:
        _show(charts.revenue_expense_profit(e), "ov_rep")
    with b:
        _show(charts.metric_lines(ctx.report, "profit_margin_percent", "Profit Margin by Entity (%)",
                                  include_consolidated=len(ctx.report.entities) == 1), "ov_margin")
    theme.section("Latest AI Analysis")
    latest = st.session_state["results"][0] if st.session_state["results"] else None
    if latest is None:
        st.caption("No AI analysis has been run in this session. Open **AI Business Analyst** to request one.")
        st.button("Go to AI Business Analyst", on_click=state.goto, args=("AI Business Analyst",), key="goto_ai")
    else:
        stale = results.staleness(latest, ctx)
        if stale:
            theme.banner(stale, tone="warn")
        rep = latest["result"].report
        text = rep.get("executive_summary") or (rep.get("findings") or ["(no findings)"])[0]
        st.markdown(f"<div class='bq-summary'>{results.esc(text)}</div>", unsafe_allow_html=True)
        st.caption(f"{latest['created']} · {latest['result'].model} · {latest['dataset']} · "
                   "draft pending human approval")


def financial(ctx: Context) -> None:
    theme.page_header("Financial Analysis", "Revenue, profitability, budget performance and entity comparison.")
    if _no_data(ctx):
        return
    _context_bar(ctx)
    e = _entity_picker(ctx, "fin_entity")
    groups = summary.financial_groups(e)
    t_rev, t_prof, t_bud, t_ent, t_tab = st.tabs(["Revenue", "Profitability", "Budget Performance",
                                                  "Entity Comparison", "Period Detail"])
    with t_rev:
        _cards(groups["Revenue"])
        _show(charts.revenue_expense_profit(e), "fin_rep")
    with t_prof:
        _cards(groups["Profitability"])
        _show(charts.multi_metric_lines(e, ["profit_margin_percent", "gross_margin_percent", "expense_ratio_percent"],
                                        f"Margins and Expense Ratio (%) — {e.name}", "Percent (%)"), "fin_margins")
    with t_bud:
        theme.note("Variance = actual minus budget. Dollar variances are in dollars; percentage variances are "
                   "relative to the budget. Green is favorable (revenue above budget, expenses below budget); "
                   "red is unfavorable.")
        _cards(groups["Budget Performance"])
        a, b = st.columns(2)
        with a:
            _show(charts.variance_bars(ctx.report, "revenue_variance_percent", "Revenue vs Budget by Period (%)",
                                       "Percent (%) of budget"), "fin_rv")
        with b:
            _show(charts.variance_bars(ctx.report, "expense_variance_percent", "Expenses vs Budget by Period (%)",
                                       "Percent (%) of budget"), "fin_ev")
    with t_ent:
        if not _multi(ctx):
            st.info("Entity comparison needs two or more selected entities. Select more entities in the sidebar.")
        else:
            cmp = summary.entity_comparison(ctx.report, ["profit", "profit_margin_percent", "revenue_variance_percent",
                                                         "expense_variance_percent"])
            theme.note("Totals over the selected periods. Columns marked ($) are dollars; columns marked (%) are percentages.")
            st.dataframe(cmp.style.format({c: ("{:,.1f}%" if "(%)" in c else "${:,.0f}") for c in cmp.columns}),
                         width="stretch")
            st.download_button("Download entity comparison (CSV)", cmp.round(2).to_csv(), "financial-entities.csv",
                               "text/csv", key="fin_ent_dl")
            a, b = st.columns(2)
            with a:
                _show(charts.entity_totals(ctx.report, "profit", "Net Profit by Entity ($)"), "fin_ep")
            with b:
                _show(charts.entity_totals(ctx.report, "profit_margin_percent", "Profit Margin by Entity (%)"), "fin_em")
    with t_tab:
        df, formats, metric_of = summary.display_table(e, summary.FINANCIAL_KEYS, (("Revenue ($)", "revenue"),
                                                                                    ("Expenses ($)", "expenses")))
        st.dataframe(summary.style_table(df, formats, metric_of), width="stretch")
        st.download_button("Download table (CSV)", df.round(2).to_csv(), f"financial-{e.name}.csv", "text/csv",
                           key="fin_dl")


def operational(ctx: Context) -> None:
    theme.page_header("Operational Analysis", "Labor, productivity, customer performance and capacity.")
    if _no_data(ctx):
        return
    _context_bar(ctx)
    e = _entity_picker(ctx, "ops_entity")
    multi = _multi(ctx)
    groups = summary.operational_groups(e)

    theme.section("Operational Observations")
    theme.note("Descriptive observations calculated from the KPIs. They show what changed in the data, not what "
               "caused it.")
    obs = summary.operational_observations(ctx.report)
    _observations(obs) if obs else st.caption("Not enough operational data for observations.")

    t_lab, t_prod, t_cust, t_cap, t_def = st.tabs(["Labor", "Productivity", "Customer Performance", "Capacity",
                                                   "Definitions & Detail"])
    with t_lab:
        _cards(groups["Labor"])
        a, b = st.columns(2)
        with a:
            _show(charts.metric_lines(ctx.report, "labor_cost_percent", "Labor Cost as % of Revenue",
                                      include_consolidated=not multi), "ops_labor")
        with b:
            fig = charts.hours_headcount(e)
            _show(fig, "ops_hours") if fig is not None else st.caption(
                "Labor hours and headcount are not provided in this data.")
        if multi:
            _show(charts.entity_totals(ctx.report, "labor_cost_percent", "Labor Cost % by Entity (selected periods)"),
                  "ops_el")
    with t_prod:
        _cards(groups["Productivity"])
        theme.note("Revenue per employee = revenue for the selected periods ÷ average headcount over those periods. "
                   "Headcount is averaged across periods (never summed) and added across entities within a period.")
        a, b = st.columns(2)
        with a:
            _show(charts.metric_lines(ctx.report, "revenue_per_labor_hour", "Revenue per Labor Hour ($)",
                                      include_consolidated=not multi), "ops_rplh")
        with b:
            _show(charts.metric_lines(ctx.report, "units_per_labor_hour", "Units per Labor Hour",
                                      include_consolidated=not multi), "ops_uplh")
        _show(charts.metric_lines(ctx.report, "revenue_per_employee", "Revenue per Employee, by Period ($)",
                                  include_consolidated=not multi), "ops_rpe")
    with t_cust:
        _cards(groups["Customer Performance"])
        _show(charts.metric_lines(ctx.report, "revenue_per_customer", "Revenue per Customer ($)",
                                  include_consolidated=not multi), "ops_rpc")
    with t_cap:
        _cards(groups["Capacity"])
        fig = charts.utilization_heatmap(ctx.report)
        _show(fig, "ops_util") if fig is not None else st.caption(
            "Capacity utilization needs both customers (or visits) and capacity in the data.")
    with t_def:
        theme.group("KPI definitions")
        for key in ("labor_cost_percent", "revenue_per_employee", "revenue_per_labor_hour", "units_per_labor_hour",
                    "cost_per_unit", "revenue_per_customer", "capacity_utilization_percent"):
            st.markdown(f"- **{summary.SHORT[key]}** — {summary.DEFINITIONS[key]}")
        theme.group("Period detail")
        df, formats, metric_of = summary.display_table(e, summary.OPERATIONAL_KEYS)
        st.dataframe(summary.style_table(df, formats, metric_of), width="stretch")
        st.download_button("Download table (CSV)", df.round(2).to_csv(), f"operational-{e.name}.csv", "text/csv",
                           key="ops_dl")
