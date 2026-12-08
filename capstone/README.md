# BusinessIQ AI — Intelligent Business Performance & Operations Analyst

BusinessIQ AI turns financial and operational data into accurate KPIs, charts, business insights, recommendations and
downloadable executive reports. **Status: Phase 3 — refined Streamlit dashboard (pending owner review).**

Design rules: all math is deterministic Python; missing data is reported, never invented; a qualified human must
approve every report (enforced in code); only fictional or public data is used; **Claude is called only when you click
"Run AI Analysis"**.

## Launch

From the repository root (the folder that contains `capstone` and `.streamlit`), using the project's virtual environment:

```
.venv\Scripts\python.exe -m pip install -r capstone\requirements.txt
.venv\Scripts\python.exe -m streamlit run capstone\app.py
```

The browser opens at http://localhost:8501. Stop it with Ctrl+C in the terminal. Start it from the repository root so
Streamlit finds `.streamlit/config.toml` (theme colors, hidden Deploy button). The API key is read from `API-Key.txt` in
the folder above the repository; it is never shown, logged or copied. Without it, everything except the AI analysis
still works.

## The dashboard (eight sections)

| Section | What it does | API calls |
|---|---|---|
| Executive Overview | company, period and entities; selected-period totals, latest period and period-over-period KPI cards; deterministic performance highlights; charts; latest AI summary | none |
| Data Management | sample dataset cards (load or download), CSV/Excel upload with column mapping, manual entry, CSV and Excel templates, validation, missing-data summary, data dictionary | none |
| Financial Analysis | revenue, profitability, budget performance (favorable/unfavorable coloring), entity comparison, period detail with CSV download | none |
| Operational Analysis | labor, productivity, customer performance and capacity; KPI definitions; descriptive observations; labor hours and headcount | none |
| AI Business Analyst | comprehensive or focused analysis, suggested questions, model choice, scope/cost/time estimate, live four-stage progress, results and human review | only on the button |
| Executive Reports | PDF, HTML and Markdown downloads with the report's own verified context | none |
| Analysis History | run statistics, model/status/review filters, request summaries, per-model averages, run detail | none |
| Settings & Methodology | models and prices, architecture (four specialists, ChromaDB retrieval), KPI formulas, rules, limitations, deployment notes | none |

The sidebar filters (business entities and reporting-period range) apply to every page and to what the AI sees.
Navigation uses Streamlit's native `st.navigation`; colors come from `.streamlit/config.toml`.

## Architecture

```
CSV / Excel / manual / sample -> data_loader.py -> validation.py -> kpis.py (calc_tools.py)  deterministic KPIs
                                                                            |
RAG (rag.py) -> Data Analyst -> Operations Analyst -> Process Improvement Consultant -> QA Reviewer
                                                                            |
        enforce_human_approval() -> report (+ executive_summary) -> runs/log.jsonl -> review sign-off
```

| Path | Purpose |
|---|---|
| `app.py`, `ui/` | the Streamlit dashboard (pages, charts, theme, navigation, session state) |
| `services/` | plain-Python layer: `datasets`, `filtering`, `costing`, `approvals`, `history`, `context`, `summary`, `reporting`, `models`, `formatting` |
| `analyst.py` | `analyze()` / `analyze_detailed()`, CLI, human-approval guardrail, run logging |
| `agents.py`, `prompts/`, `rag.py`, `reference-docs/` | the four specialists, their prompts, and retrieval |
| `schema.py`, `data_loader.py`, `validation.py` | the data schema, ingestion, validation |
| `calc_tools.py`, `kpis.py` | the calculation tools and the KPI engine |
| `runlog.py` | append-only `runs/log.jsonl` |
| `sample-data/` | three fictional datasets (retail CSV, professional services CSV, recreation Excel) |
| `docs/t6-evaluation-proposal.md` | the T6 evaluation correction (applied in `week-06/evaluate.py`) |

The command-line interface still works: `analyst.py --data FILE [--request TEXT] [--model ID] [--validate-only]`.

## Human review and approval

Every AI report carries the status `PENDING_HUMAN_APPROVAL`; code replaces any other status with a safe placeholder.
A reviewer can record **Approve** or **Reject** in the dashboard. That sign-off is written to a separate append-only
file (`runs/approvals.jsonl`), linked to the exact report text by SHA-256 hash, so editing a report removes its sign-off.
A failed run, the guardrail's placeholder, or a report with no findings, recommendations or limitations cannot be
signed off as a complete business analysis.

**Reviewer identities are not authenticated.** The name is recorded as typed, so a sign-off is a local record of
review, not verified authorization. Exports are marked "DRAFT — pending human approval" unless a sign-off exists, and
they always carry this disclosure.

## Data rules

Money fields (revenue, expenses, cogs, labor_cost, budgets) may be negative: refunds, credits and adjustments are used
as given and flagged. Counts, hours and capacity cannot be negative. Blank cells are missing, never zero; a manual-entry
column with no entries is "not provided". Consolidated KPIs add amounts, counts and headcount within a period and
recompute every ratio from the sums (margins are never averaged); headcount is averaged, not summed, across periods,
so revenue per employee is revenue for the selected periods divided by average headcount. Percent change from a zero
or negative base is not calculated. Accepted period formats: `2026-03`, `Mar 2026`, `2026-Q1`, `2026`.

## Run log, analysis context and cost

Every request that uses Claude tokens appends one line to `runs/log.jsonl` (exactly `timestamp, model, input, output,
input_tokens, output_tokens, seconds`), whether it completes or fails (a failure logs the real error as `output`).
Records are written only by `analyze()`; never create or edit them by hand. What the dashboard knew about the run
(company, period, entities, categories, question, KPI snapshot) is stored separately in `runs/analysis_context.jsonl`,
matched to the log record by timestamp, model and a hash of the input. Runs made before that file existed show their
context as "not available"; it is never guessed or taken from the current dashboard. Costs are estimated from the token
counts and `week-07/prices.csv`.

## Tests (offline, no API calls, no cost)

```
.venv\Scripts\python.exe -B -m unittest discover -s capstone -p "test_*.py"
.venv\Scripts\python.exe -B week-06\test_t6_check.py
```

## Limitations

Exports contain text and tables, not charts. One Excel worksheet is read at a time, and the AI sees the latest 12
periods per entity. One currency is assumed. The reference-document knowledge base is small. There are no user
accounts, and sign-off is not authenticated. Highlights and observations are descriptive, not causal. Optional
Streamlit Community Cloud notes are on the Settings & Methodology page (not configured or tested).

All companies and numbers in `sample-data/` are fictional.
