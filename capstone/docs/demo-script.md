# Demo Script and Recording Outline (target 4 minutes, limit 3 to 5)

Record your screen with narration (for example with Xbox Game Bar, OBS or Zoom). Before recording: start the dashboard (`.venv\Scripts\python.exe -m streamlit run capstone\app.py` from the repository root), close other windows, and plan to show the saved corrected analysis (the run at `2026-12-08T13:58:56`, in Analysis History) rather than starting a new live run, which would take about 100 seconds and cost about two cents. Say clearly in the recording that this is a saved run.

| Time | On screen | Narration (adapt to your own words) |
|---|---|---|
| 0:00-0:30 | Executive Overview with the Harborview sample loaded | "This is BusinessIQ AI, my GBUS 562 capstone. It helps analysts and managers turn monthly financial and operational data into a draft performance review. The data here is a fictional retail company, Harborview Outfitters, with two stores." |
| 0:30-1:10 | Data Management, then back to the Overview cards | "I can load a CSV or Excel file or use a sample. Python validates the data and calculates the core numbers: revenue, margins, budget variance, labor cost. The AI does not do that arithmetic, but its interpretations and recommendations still need a person to review them." |
| 1:10-1:50 | Financial Analysis (budget coloring) and Operational Analysis | "Budget variance is actual minus budget, so under budget on expenses is favorable and shown in green, while revenue below budget is unfavorable. Both stores missed the revenue budget in every month." |
| 1:50-2:50 | AI Business Analyst: show the scope and cost estimate (do not click Run AI Analysis), then open the saved run `2026-12-08T13:58:56` in Analysis History | "Clicking Run AI Analysis starts four Claude agents in sequence: a data analyst that calls Python tools, an operations analyst, a process improvement consultant and a QA reviewer, with retrieval over fictional reference documents. A run takes about a minute and a half and costs about two cents on Claude Haiku 5.5. To save time, I will show a run I already completed on this same Harborview data." |
| 2:50-3:30 | The report: executive summary, findings, recommendations, limitations, and the consistency-check panel | "Every report is a draft marked pending human approval, enforced in code. A rule-based check looks for contradictions like saying a variance is both over and under budget, and blocks approval if it finds one." |
| 3:30-4:00 | Analysis History (17 runs, including failed ones), Executive Reports downloads | "Every request is written to an append-only run log, including failures. One of them, at 13:53 on December 8, failed when the QA reviewer ran out of output space. I fixed that and the rerun at 13:58 completed. I also show the PDF, HTML and Markdown exports." |
| 4:00-4:20 | Review panel or Settings & Methodology limitations | "Reviewer sign-off here is not authenticated, the consistency check is pattern-based, AI accuracy varies from run to run, and all the data is fictional. A person has to review every report before anyone acts on it." |

## Tips

- Keep the story to one question: "Which store needs the most attention, and why?" Lakeside has the lower margin (8.5% against 12.2% at Downtown) and the September margin drop.
- Read a number off the screen and say where it came from (the KPI engine), rather than reading a whole report aloud.
- Do not show the API key file or your folder with `API-Key.txt`.
- After recording, upload the video (or save it under `capstone/docs/`) and replace the placeholder in the Demo section of `capstone/README.md`.
