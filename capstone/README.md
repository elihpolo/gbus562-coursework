# BusinessIQ AI — Intelligent Business Performance & Operations Analyst

BusinessIQ AI turns financial and operational data into accurate KPIs, business insights, recommendations and
management reports. **Status: Phase 1 (foundation and data processing).** A Streamlit interface and executive
report export are planned for later phases.

Design rules: all math is deterministic Python; missing data is reported, never invented; a qualified human must
approve every report (enforced in code); only fictional or public data is used.

## How it works

```
CSV / Excel  -> data_loader.py -> validation.py -> kpis.py (calc_tools.py)   deterministic KPIs
free text    ------------------------------------------------+
                                                              v
RAG (rag.py) -> Data Analyst -> Operations Analyst -> Process Improvement Consultant -> QA Reviewer
                                                              v
                       enforce_human_approval()  ->  JSON report  ->  runs/log.jsonl
```

| File | Purpose |
|---|---|
| `analyst.py` | `analyze()`, CLI, human-approval guardrail, run logging |
| `agents.py` | the four agents, Claude client, token tracking (default model `claude-haiku-5-5`) |
| `schema.py` | the business data schema (required `period`; everything else optional) |
| `data_loader.py` | CSV / Excel ingestion into a validated `Dataset` |
| `validation.py` | missing values, invalid numbers, duplicates, zero denominators, inconsistent periods |
| `calc_tools.py` | the calculation tools the Data Analyst can call (and `kpis.py` uses) |
| `kpis.py` | per-period, total and growth KPIs per entity, plus a consolidated view |
| `runlog.py` | append-only `runs/log.jsonl` |
| `rag.py`, `reference-docs/`, `prompts/` | retrieval and the four agent prompts |
| `sample-data/` | three fictional datasets (retail CSV, professional services CSV, recreation Excel) |
| `docs/t6-evaluation-proposal.md` | proposed fix for the Week 6 T6 false positive (not applied) |

## Setup and use (from the repository root)

```
.venv\Scripts\python.exe -m pip install -r capstone\requirements.txt
```

The API key is read from `API-Key.txt` in the folder above the repository. It is never printed or written anywhere.

```
# free, offline: load, validate and show the KPIs (no API call)
.venv\Scripts\python.exe capstone\analyst.py --data capstone\sample-data\retail-harborview.csv --validate-only

# paid: full four-agent analysis (default model claude-haiku-5-5)
.venv\Scripts\python.exe capstone\analyst.py --data capstone\sample-data\recreation-pinecrest.xlsx --request "Where are we losing money?"
.venv\Scripts\python.exe capstone\analyst.py --request "Revenue stayed at $100000 while expenses rose from $70000 to $85000."
.venv\Scripts\python.exe capstone\analyst.py --data FILE --model claude-sonnet-5
```

Data format: one row per reporting period per entity. See `schema.py`; accepted period formats include
`2026-03`, `Mar 2026`, `2026-Q1` and `2026`.

## Tests (offline, no API calls, no cost)

```
.venv\Scripts\python.exe -B -m unittest discover -s capstone -p "test_*.py"
```

## Run log

Every request that uses Claude tokens appends one line to `runs/log.jsonl` with `timestamp, model, input, output,
input_tokens, output_tokens, seconds` (tokens and seconds are totals across all Claude calls for the request).
A completed request logs the final report as `output`; a request that fails after spending tokens logs the actual
error message as `output` (no report is invented). Requests that fail before any Claude call are not logged.
Records are written only by `analyze()`; never create or edit them by hand.

## Data rules

Money fields (revenue, expenses, cogs, labor_cost, budgets) may be negative: refunds, credits and adjustments are
used as given and flagged for review. Counts, hours and capacity cannot be negative. Consolidated KPIs add amounts,
counts and headcount within a period and recompute every ratio from the sums (margins are never averaged);
headcount is averaged, not summed, across periods. Percent change from a zero or negative base is not calculated.

All companies and numbers in `sample-data/` are fictional.
