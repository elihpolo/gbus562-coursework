"""Settings & Methodology: model and cost settings, architecture, how every number is calculated, rules, limits."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import agents
import calc_tools
import identity
import kpis
import schema
from services import approvals, costing, models, summary
from ui import theme
from ui.state import Context

CLOUD_NOTES = """\
**Local use (recommended for now).** Run `streamlit run capstone\\app.py` from the repository root with the project's
`.venv`. The API key is read from `API-Key.txt` one folder above the repository and never leaves your computer
except in calls to the Claude API.

**Optional: Streamlit Community Cloud (future).** Not configured or tested.
1. Push the repository to GitHub (never the key file) and create an app pointing at `capstone/app.py`.
2. Set the Python version to 3.13 and use `capstone/requirements.txt` as the requirements file.
3. Store the key in the app's *Secrets* and change `agents._api_key()` to read `st.secrets` first. The current code
   reads only the local file, so AI analysis will not work in the cloud until this is done.
4. The run log, analysis-context and approvals files in `runs/` are local; cloud containers are ephemeral, so move
   them to a database or object store first, or the history and sign-offs will be lost on restart.
5. Add authentication (for example the host's viewer-allowlist) before any real use: the reviewer sign-off in this
   prototype is *not authenticated*, and the app has no user accounts.
6. Use only fictional or public data on a public deployment.
"""

LIMITATIONS = """\
- **Prototype.** BusinessIQ AI is a course capstone, not a production system. Use fictional or public data only.
- **Sign-off is not authenticated.** The reviewer name is recorded as typed; there are no accounts or permissions.
- **AI narrative can be wrong.** Every number is checked against Python results, but the interpretation, ranking
  and recommendations need human judgment. A report that *completed* is not thereby *correct*.
- **Descriptive, not causal.** Dashboards and highlights describe trends; they do not establish causes.
- **Small knowledge base.** Retrieval covers four short fictional policy documents.
- **Exports** contain text and tables, not charts.
- **One worksheet** is read at a time from an Excel file, and only the **latest 12 periods per entity** are sent to the AI.
- **One currency** (dollars) is assumed; amounts are not converted or inflation-adjusted.
- **Cost figures are estimates** from logged token counts and the course price table, not invoices.
- **Evaluation scope.** The eight-case evaluation checks guardrails and basic accuracy on short requests; it does not
  prove quality on every dataset.
"""

# Plain-language formula for each dashboard metric (the calculation itself is in calc_tools.py).
FORMULAS = {"profit": "Revenue − Expenses", "profit_margin_percent": "Profit ÷ Revenue × 100",
            "expense_ratio_percent": "Expenses ÷ Revenue × 100", "gross_profit": "Revenue − Cost of goods sold",
            "gross_margin_percent": "(Revenue − COGS) ÷ Revenue × 100", "labor_cost_percent": "Labor cost ÷ Revenue × 100",
            "revenue_per_employee": "Revenue ÷ Average headcount", "revenue_per_labor_hour": "Revenue ÷ Labor hours",
            "units_per_labor_hour": "Units ÷ Labor hours", "cost_per_unit": "Expenses ÷ Units",
            "revenue_per_customer": "Revenue ÷ Customers", "capacity_utilization_percent": "Customers ÷ Capacity × 100",
            "revenue_variance": "Actual revenue − Budgeted revenue",
            "revenue_variance_percent": "(Actual − Budget) ÷ Budget × 100 (revenue)",
            "expense_variance": "Actual expenses − Budgeted expenses",
            "expense_variance_percent": "(Actual − Budget) ÷ Budget × 100 (expenses)"}
INPUT_LABELS = {"revenue": "Revenue", "expenses": "Expenses", "cogs": "COGS", "labor_cost": "Labor cost",
                "headcount": "Headcount", "labor_hours": "Labor hours", "units_output": "Units", "customers": "Customers",
                "capacity": "Capacity", "budget_revenue": "Budget revenue", "budget_expenses": "Budget expenses"}


def render(ctx: Context) -> None:
    theme.page_header("Settings & Methodology", f"{identity.FULL_NAME} · version {identity.VERSION}")
    t1, t2, t3, t4, t5 = st.tabs(["Settings", "Architecture", "KPI Formulas", "Rules & Guardrails",
                                  "Limitations & Deployment"])
    with t1:
        _settings()
    with t2:
        _architecture()
    with t3:
        _kpis()
    with t4:
        _rules()
    with t5:
        theme.section("Prototype Limitations")
        st.markdown(LIMITATIONS)
        theme.section("Deployment")
        st.markdown(CLOUD_NOTES)


def _settings() -> None:
    theme.section("Models")
    st.markdown(f"The default is **{models.friendly(agents.DEFAULT_MODEL)}**, chosen from the Week 7 comparison. Pick the "
                "model for each analysis on the **AI Business Analyst** page. The identifier below is what is sent to "
                "the API and recorded in the run log.")
    prices = costing.load_prices()
    tin, tout = costing.BASELINE_TOKENS
    rows = []
    for m in agents.SUPPORTED_MODELS:
        pin, pout = prices.get(m, (None, None))
        rows.append({"Model": models.friendly(m), "API identifier": m,
                     "Input ($ / M tokens)": pin, "Output ($ / M tokens)": pout,
                     "Typical run ($)": costing.cost_usd(m, tin, tout, prices), "Default": "Yes" if m == agents.DEFAULT_MODEL else ""})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Input ($ / M tokens)": st.column_config.NumberColumn(format="$%.2f"),
                                "Output ($ / M tokens)": st.column_config.NumberColumn(format="$%.2f"),
                                "Typical run ($)": st.column_config.NumberColumn(format="$%.3f")})
    st.caption("Prices come from week-07/prices.csv. “Typical run” assumes about 47,000 input and 17,000 output tokens "
               "(the first structured-data run). Costs shown elsewhere are estimates from logged token counts.")
    theme.section("System Status")
    st.markdown(f"- API key file: **{'found' if agents.KEY_PATH.exists() else 'not found'}** "
                "(its contents are never read or displayed here)\n"
                "- Run log: `capstone/runs/log.jsonl` (append-only, seven required fields)\n"
                "- Analysis context: `capstone/runs/analysis_context.jsonl` (append-only)\n"
                "- Review decisions: `capstone/runs/approvals.jsonl` (append-only)\n"
                "- Paid AI calls happen only when **Run AI Analysis** is clicked.")


def _architecture() -> None:
    theme.section("Four-Specialist Pipeline")
    st.markdown(
        "A request passes through four AI specialists in order. Each has its own written instructions, and each can "
        "only use what the earlier steps and the verified calculations provide.")
    c = st.columns(4)
    for col, (name, text) in zip(c, [
            ("1 · Data Analyst", "Reviews the KPIs and may call Python calculation tools to check or extend them."),
            ("2 · Operations Analyst", "Interprets operational performance such as labor, productivity and capacity."),
            ("3 · Process Improvement Consultant", "Proposes improvements, each tied to evidence and a way to confirm it."),
            ("4 · QA Reviewer", "Checks every claim against the verified numbers and writes the final report.")]):
        col.markdown(f"<div class='bq-card'><h4>{name}</h4><div style='font-size:.86rem'>{text}</div></div>",
                     unsafe_allow_html=True)
    theme.section("Retrieval (RAG) with ChromaDB")
    st.markdown(
        "Four short reference documents (reporting standards, cost management, process automation and the approval "
        "policy) are split into sections and embedded into an in-memory ChromaDB collection. For each request, the "
        "three sections closest in meaning to the question are retrieved and shown to the specialists as guidance. "
        "Retrieved text informs *how* to analyze; it is never a source of figures for your data.")
    theme.section("Deterministic Calculations vs. AI Interpretation")
    st.dataframe(pd.DataFrame([
        {"": "What it does", "Deterministic Python": "Calculates every KPI, total, growth rate and variance.",
         "AI (Claude)": "Explains, compares, prioritizes and recommends in plain language."},
        {"": "Can it change a number?", "Deterministic Python": "It is the only source of numbers.",
         "AI (Claude)": "No. It may only quote verified results or call Python tools."},
        {"": "Missing data", "Deterministic Python": "Reports “not calculable” and why.",
         "AI (Claude)": "Must say what is missing; must not estimate."},
        {"": "Reliability", "Deterministic Python": "Repeatable and tested offline.",
         "AI (Claude)": "Can vary and can be wrong, so a person reviews it."}]), hide_index=True, width="stretch")
    theme.section("Human Oversight")
    st.markdown("Every report is a draft (`PENDING_HUMAN_APPROVAL`, enforced in code). A reviewer can record an "
                "approval or rejection locally; this is not authenticated and never changes the report itself.")


def _kpis() -> None:
    st.markdown("Every figure is computed in Python by the functions listed here, never by the AI. A metric is "
                "calculated only when all of its inputs are present and valid; otherwise it is shown as *not "
                "calculable* with the reason. Nothing is estimated or filled in.")
    rows = []
    for key, label, _tool, args, _res in kpis.ROW_METRICS:
        rows.append({"Metric": label, "Formula": FORMULAS[key],
                     "Inputs": ", ".join(INPUT_LABELS.get(f, f) for f in args.values()),
                     "Notes": summary.DEFINITIONS.get(key, "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Notes": st.column_config.TextColumn(width="large")})
    theme.section("Aggregation Rules")
    st.markdown(
        "- **Consolidated view:** amounts, units, hours, customers, capacity and headcount are added across entities "
        "within each period (only periods every entity reported, and only fields every entity has). Ratios are then "
        "recomputed from the sums — margins are never averaged.\n"
        "- **Totals over periods:** money, units, hours, customers and capacity are summed. Headcount is a point-in-time "
        "count, so it is averaged across periods, never summed. A total needs a value in every period.\n"
        "- **Revenue per employee** = revenue for the selected periods ÷ average headcount over those periods. Over "
        "twelve months this is annual revenue per average employee; over one month it is that month's revenue per employee.\n"
        "- **Growth:** percent change between consecutive periods, and first to last period. It is not calculated "
        "from a zero or negative starting value.\n"
        "- **Ratios over revenue** are undefined for zero or negative revenue.\n"
        "- **Budget variance** = actual − budget. Revenue above budget and expenses below budget are favorable.")
    with st.expander("Calculation tools available to the Data Analyst"):
        st.dataframe(pd.DataFrame([{"Tool": s["name"], "Definition": s["description"],
                                    "Inputs": ", ".join(s["input_schema"]["properties"])}
                                   for s in calc_tools.TOOL_SPECS]), hide_index=True, width="stretch")


def _rules() -> None:
    theme.section("Data Validation")
    st.markdown(
        "- Missing and blank values stay missing; they are never treated as zero.\n"
        "- Text in a numeric field is invalid and excluded. Money fields may be negative (refunds, credits, "
        "adjustments) and are flagged for review; counts, hours and capacity cannot be negative.\n"
        "- Exact duplicate rows are collapsed; conflicting duplicates are excluded. Rows with unreadable periods are "
        "excluded. Mixed monthly/quarterly/annual periods block analysis.\n"
        "- Period gaps, entities with different coverage, zero denominators and components exceeding total expenses "
        "are flagged as warnings.")
    theme.section("Human Approval")
    st.markdown(
        "- Code enforces that every AI report has the status `PENDING_HUMAN_APPROVAL`. A report with any other "
        "status is replaced with a safe placeholder; approval claims in a request or in model output are never trusted.\n"
        "- A reviewer's sign-off is recorded separately, linked to the exact report text by hash. It never changes the "
        "report's own status, and editing a report removes its sign-off.\n"
        "- After the AI finishes, deterministic Python checks compare the report with the verified numbers: a budget "
        "variance described in the wrong direction, or “year-over-year” used when the data has no prior year, is an "
        "error that blocks Approve (Reject stays available); unhedged causal wording is flagged as advice.\n"
        "- A failed run, the guardrail's placeholder, or a report with no findings, recommendations or limitations "
        "cannot be signed off as a complete business analysis.\n"
        "- " + approvals.DISCLOSURE)
    theme.section("Logs and Privacy")
    st.markdown("- The run log keeps exactly seven fields per request and is only ever appended to.\n"
                "- Original analysis context (company, period, entities, KPI snapshot) is stored in a separate file, "
                "so it never alters the run log.\n"
                "- The API key is read from a file outside the repository; it is never displayed, logged or copied.")
    theme.section("Data Schema")
    st.code(schema.schema_description(), language="text")
