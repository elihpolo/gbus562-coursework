# BusinessIQ AI: Intelligent Business Performance & Operations Analyst

## What It Does

Managers at small and mid-sized businesses often have the numbers they need to see where money and time are being lost, but turning monthly spreadsheets into a clear picture takes an analyst hours: consolidating locations, checking budget variances, comparing labor and productivity, and writing the result up for leadership. BusinessIQ AI is meant for business analysts, operations managers and consultants who do that work weekly or on demand. The user loads a CSV or Excel file (or uses a sample), and Python calculates the KPIs and charts. When the user clicks "Run AI Analysis," four Claude agents (a data analyst, an operations analyst, a process improvement consultant and a QA reviewer) turn the Python-calculated numbers into findings, prioritized recommendations, calculations and limitations. The tool never approves its own work: every report is a draft until a person reviews it.

### Intended users and business value

The tool is for analysts and managers who already understand their business and want a faster, more consistent first draft of a performance review. The value is a shorter path from raw data to a reviewable report. The core financial and operational KPIs are calculated deterministically in Python, while the AI-generated interpretations and recommendations can still be wrong and require human review. I have not measured time saved, and I do not claim a dollar saving; the cost figures in `writeup.md` cover only the model usage.

### What is implemented

- Eight-page Streamlit dashboard: Executive Overview, Data Management, Financial Analysis, Operational Analysis, AI Business Analyst, Executive Reports, Analysis History, and Settings & Methodology.
- CSV and Excel ingestion with column mapping, validation, a missing-data summary, and templates. Sidebar filters for entities and reporting periods apply to every page and to what the AI sees.
- A deterministic KPI engine (revenue, expenses, profit, margins, budget variance, labor cost, productivity, customer metrics, growth). All arithmetic is done in Python, not by the model.
- Four sequential Claude agents with retrieval (RAG) over four reference documents, and a tool-use loop in the first agent.
- A code guardrail that forces every report to the status `PENDING_HUMAN_APPROVAL`.
- A rule-based consistency check on each finished report (budget direction, year-over-year wording, unsupported causal claims). Errors block approval.
- Local approve/reject sign-off, and PDF, HTML and Markdown report export.
- An append-only run log and a separate analysis-context log, plus an Analysis History page that reads them.

### Course techniques used

Prompt engineering (one prompt file per agent), RAG (in-memory ChromaDB over `reference-docs/`, four documents of fictional policies and reporting standards from a fictional company, Northbridge Advisory, which is separate from the Harborview sample data), an agent (the Data Analyst calls Python calculation tools in a loop), and a team (four agents in sequence). See `writeup.md` for why each is needed.

### Architecture

```
CSV / Excel / manual / sample -> data_loader.py -> validation.py -> kpis.py (calc_tools.py)  deterministic KPIs
                                                                            |
RAG (rag.py) -> Data Analyst -> Operations Analyst -> Process Improvement Consultant -> QA Reviewer
                                                                            |
   enforce_human_approval() -> report_checks.py -> report -> runs/log.jsonl -> reviewer sign-off
```

| Path | Purpose |
|---|---|
| `app.py`, `ui/` | the Streamlit dashboard (pages, charts, theme, navigation, session state) |
| `services/` | plain-Python layer: datasets, filtering, costing, approvals, history, context, summary, reporting |
| `analyst.py` | `analyze()` / `analyze_detailed()`, command-line interface, guardrail, run logging |
| `agents.py`, `prompts/`, `rag.py`, `reference-docs/` | the four agents, their prompts, and retrieval |
| `kpis.py`, `calc_tools.py`, `report_checks.py` | KPI engine, calculation tools, report consistency checks |
| `schema.py`, `data_loader.py`, `validation.py` | data schema, ingestion, validation |
| `runlog.py`, `runs/` | append-only run log (`log.jsonl`), analysis context, review decisions |
| `sample-data/` | three fictional datasets |
| `test_*.py` | offline tests |
| `docs/` | the Week 6 evaluation note, the original-run evidence copy, the demo script |

## Demo

**Video:** [Unlisted YouTube demo](https://youtu.be/CBPuWgOzPKM)

*Note: the video was recorded before the final run-count and cost audit. The figures in `writeup.md` (17 logged runs, $0.0091 per run) reflect the final `runs/log.jsonl`, so they may differ from numbers shown on screen in the video.*

A suggested outline and narration are in [`docs/demo-script.md`](docs/demo-script.md).

A saved, corrected analysis is the best thing to show; see the [example run record](docs/qa/example-run-2026-12-08T13-58-56.json).

**Screenshot:** the Executive Overview with the Harborview Outfitters sample data loaded. All figures are calculated by Python and no AI call was made for this page.

![BusinessIQ AI Executive Overview showing KPI cards for the fictional Harborview Outfitters sample data](docs/screenshots/executive-overview.png)

## How to Run

These steps assume Windows and Python 3.12 or newer (developed and tested with 3.13). Run them from the repository root (the folder that contains `capstone` and `.streamlit`).

### Install

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r capstone\requirements.txt
```

### API key

Put your Anthropic API key in a file named `API-Key.txt` in the folder *above* the repository. The tool reads it from there, keeps it in memory only, and never prints or logs it. Without the key, everything except the AI analysis still works.

### Launch the dashboard

```
.venv\Scripts\python.exe -m streamlit run capstone\app.py
```

The browser opens at http://localhost:8501. Stop it with Ctrl+C. Start it from the repository root so Streamlit finds `.streamlit\config.toml`. Claude is called only when you click "Run AI Analysis" on the AI Business Analyst page.

### Command line

```
.venv\Scripts\python.exe capstone\analyst.py --data capstone\sample-data\retail-harborview.csv --request "Which store needs the most attention?"
.venv\Scripts\python.exe capstone\analyst.py --data FILE --validate-only
```

### Sample datasets

All three are fictional and live in `capstone/sample-data/`:

| File | Company | Notes |
|---|---|---|
| `retail-harborview.csv` | Harborview Outfitters | two stores, 12 months, holiday peak, labor-cost creep at one store |
| `professional-services-lindqvist.csv` | Lindqvist & Moreau Consulting | two practice areas, falling rates and utilization in one |
| `recreation-pinecrest.xlsx` | Pinecrest Adventure Park | two sites, Excel file, winter losses, some blank headcount cells |

### Tests (offline, no API calls, no cost)

```
.venv\Scripts\python.exe -B -m unittest discover -s capstone -p "test_*.py"
.venv\Scripts\python.exe -B week-06\test_t6_check.py
```

At the time of writing, 262 capstone tests and 16 Week 6 tests pass.

### Human review and approval

Every AI report carries the status `PENDING_HUMAN_APPROVAL`; code replaces any other status with a safe placeholder. A reviewer can record Approve or Reject in the dashboard, which writes to a separate append-only file (`runs/approvals.jsonl`) linked to the report text by a hash. A report with a consistency-check error cannot be approved. Exports are marked as drafts unless a sign-off exists.

### Data rules

Money fields may be negative (refunds, credits) and are flagged. Blank cells are treated as missing, never as zero. Consolidated ratios are recomputed from sums, never averaged. Percent change from a zero or negative base is not calculated. Variance is actual minus budget, so a negative expense variance is under budget (favorable) and a negative revenue variance is below budget (unfavorable). "Period-over-period," "first-to-last," and "year-over-year" are kept separate, and year-over-year is only calculated when the data has the same period one year earlier.

### Run log and cost

Every request that uses Claude tokens appends one line to `runs/log.jsonl` with exactly `timestamp, model, input, output, input_tokens, output_tokens, seconds`, whether it completes or fails. The tool writes these records itself and they are never edited by hand. Token counts and seconds are totals across all Claude calls for the request. Dashboard context for each run is kept in `runs/analysis_context.jsonl`. Costs are estimated from the logged tokens and `week-07/prices.csv`.

### Limitations

- **Reviewer sign-off is not authenticated.** The reviewer name is recorded as typed, so a sign-off is a local record of review, not verified authorization.
- **The consistency check is heuristic.** It uses text patterns, so it can miss a problem or flag correct wording. Warnings are advisory, and there is no automatic retry.
- **AI accuracy varies.** The numbers come from Python, but the wording and judgments come from the model and can be wrong or inconsistent between runs. The corrected Harborview report is a single sample, not proof of reliability.
- **Fictional data only.** The three sample datasets are invented, so nothing here has been validated on real business data.
- **Intermediate agent outputs are not logged**, so when a final report has an error it is not always possible to tell which agent introduced it.
- Reports export text and tables, not charts. One Excel worksheet is read at a time, only the latest 12 periods per entity go to the AI, one currency is assumed, and the reference-document knowledge base is small.
- The optional Streamlit Community Cloud notes on the Settings page were not configured or tested.
