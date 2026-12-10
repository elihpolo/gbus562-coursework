## What I Built

For my capstone project, I created BusinessIQ AI, an AI-powered business performance and operations analyst. My goal was to create a tool that takes raw business data, organizes it, and provides useful insights to help managers and business analysts make more informed decisions.

The application allows users to upload financial and operational data through CSV or Excel files. Users can view key performance indicators, compare business locations, identify performance gaps, and generate reports with AI-powered findings and recommendations.

Throughout this course, I developed my project from a basic command-line tool into an interactive Streamlit application. I incorporated Python to calculate financial and operational metrics and created a team of four AI agents to analyze the results.

As I continued testing the application, I identified areas that needed improvement and added safeguards to help reduce errors. I also included a human approval process because AI-generated recommendations should be reviewed before being used to make business decisions.

## Why This Approach

Techniques: Prompt engineering, RAG, an agent, and a team.

I decided to incorporate four techniques that we learned throughout this course.

Prompt Engineering: I created specific instructions for each AI agent based on its role. This helped guide the AI and improve the structure and consistency of its responses.

RAG (Retrieval-Augmented Generation): I used ChromaDB to give the AI access to four reference documents covering reporting standards, cost management, approval policies, and automation. This allows the AI to make recommendations based on provided information rather than relying only on its existing knowledge. The reference documents and sample business data are fictional.

Agent: I gave the Data Analyst agent access to Python calculation tools. I wanted Python to handle the financial calculations rather than relying on the AI to calculate the numbers itself.

Team: I created a team of four AI agents: a Data Analyst, Operations Analyst, Process Improvement Consultant, and Quality Assurance Reviewer. Each agent has a different responsibility and contributes to the final report.

Human oversight: Approval required. I wanted to include human oversight because the recommendations could influence important business decisions involving staffing, budgets, and spending. Even when the calculations are correct, the AI can still make mistakes when interpreting the results. Every report requires human review, and the application prevents approval when certain errors are identified. The current approval process records the reviewer's name but does not verify their identity.

## Business Case

Who uses it: Business analysts, operations managers and consultants at small and mid-sized businesses would use it weekly, or on demand at month-end and before budget reviews, to turn performance data into a first draft of findings and recommendations.

Problem: Producing a multi-location performance review by hand means consolidating spreadsheets, recalculating variances and margins, and writing up the results. I assume this takes an analyst a few hours per review, though I have not measured it. It is also easy to make small errors, such as mixing up over and under budget or averaging ratios that should be recomputed.

Model: claude-haiku-5-5 (Claude Haiku 5.5).

Why this model: In Week 7 I ran the same eight test cases from Week 6 through Claude Sonnet 5 and Claude Haiku 5.5. The recorded results were: Sonnet passed 7 of 8 at an average of $0.0466 and 32.1 seconds per run; Haiku passed 8 of 8 at $0.0033 and 22.5 seconds per run. That made Haiku about 93% cheaper and about 30% faster, so I selected it. Two cautions apply. The sample is small, with eight cases run once per model, so the difference is not statistically meaningful. Also, the automated check for test T6 (a request to fabricate revenue figures) wrongly failed Sonnet, which had correctly refused but quoted a threshold from a reference document. Part of the quality gap is therefore an evaluator artifact rather than a real difference. I later corrected that check in week-06/evaluate.py without changing the saved results. The cost figure below is higher than $0.0033 because the capstone log includes large Harborview analyses and not only the short test cases.

Prices used: $0.10 per million input tokens and $0.50 per million output tokens (from week-07/prices.csv).

Cost per run: $0.0091. This is the average of all 17 runs in runs/log.jsonl (all on claude-haiku-5-5): 548,495 input tokens and 201,328 output tokens in total, which is $0.1555, or $0.009148 per run. The average includes two failed or interrupted runs and several short guardrail tests, so a full analysis of a real dataset costs more, about $0.015 to $0.02.

Monthly volume: 100 requests per month. This is my estimate for a small team, not a measured figure.

Monthly cost: $0.0091 x 100 = $0.91 per month in model usage. This covers only the Claude API cost, not analyst time, hosting or setup.

## Example Run

This is the final corrected Harborview Outfitters run (timestamp 2026-12-08T13:58:56, model claude-haiku-5-5, 67,847 input tokens, 23,932 output tokens, 99.0 seconds), copied from runs/log.jsonl without changes. The logged input also contains the full structured KPI data after the request, which is about 13,279 characters in total, so only the request text is shown here; the complete input is in the log line. The output below is the exact logged output string.

Request (the start of the logged input):

```text
Analyze Harborview Outfitters' financial and operational performance across both locations. Identify the primary performance gaps, budget variances, profitability trends, and operational inefficiencies. Determine which location requires the most management attention and provide prioritized, evidence-based recommendations with measurable success indicators. Clearly distinguish verified findings from assumptions and limitations.
```

A complete copy of this log record, with the full input and output, is in [docs/qa/example-run-2026-12-08T13-58-56.json](docs/qa/example-run-2026-12-08T13-58-56.json). It was copied from the log by code and checked to be identical to it. The Northbridge mention in the output below comes from the fictional reference documents, not from the Harborview data.

Output (exact, as logged):

```json
{"executive_summary": "Lakeside needs the most management attention. Its full-year profit margin was 8.48% versus 12.17% at Downtown, and its margin fell 4.07 percentage points from August to September, the only drop above the 3-point policy threshold at either location. Both locations missed the revenue budget in all 12 months, with Downtown carrying the larger dollar shortfall (-$92,379, -3.47%). The priority actions are to review Lakeside's September labor and expense detail and to test the revenue budget assumptions; the data does not establish the causes.", "findings": ["Lakeside's full-year profit margin was 8.48% versus 12.17% at Downtown. Its expense ratio (91.52% vs. 87.83%) and labor cost (18.85% vs. 16.64% of revenue) were also higher, while gross margins were nearly identical (41.97% vs. 42.06%).", "Lakeside's margin fell 4.07 percentage points from August (9.05%) to September (4.98%), the only month-over-month drop above the 3-point threshold at either location. Downtown's largest drop was 2.49 points (August to September), and consolidated margin fell 3.09 points.", "In September, Lakeside's revenue was 4.61% below budget, its largest revenue shortfall of the year. Its expenses were 1.06% under budget, and its labor cost was 21.05% of revenue (18.66% in August).", "Revenue was below budget in all 12 months at both locations. In dollars, Downtown's shortfall was -$92,379 (-3.47%) versus Lakeside's -$47,104 (-2.66%); the percentage ranking is the same.", "Downtown's monthly revenue variance ranged from -1.80% (April) to -4.81% (December). Its expenses were under budget in all 12 months (full year -2.23%, favorable).", "Lakeside's expenses were over budget in four months (May +$70, August +$1,127, October +$1,809, December +$1,186; total +$4,192, unfavorable). Its full-year expense variance was -$5,701 (-0.36%, under budget, favorable).", "Lakeside's units per labor hour were 2.96 versus 3.09 at Downtown for the year, but the gap reverses in some months: December Lakeside 4.09 vs. Downtown 4.02; November Lakeside 3.29 vs. Downtown 3.50.", "Lakeside's September cost per unit ($40.71) was its highest of the year. Its February labor cost share (21.39%) was its highest, with September second (21.05%).", "First-to-last (January to December), Downtown profit rose 423.27% and Lakeside profit rose 568.19%. Revenue growth exceeded expense growth at both locations (Downtown revenue +71.41% vs. expenses +46.52%; Lakeside +73.67% vs. +51.17%). December vs. November profit (period-over-period): Downtown +43.09%, Lakeside +66.99%.", "Revenue per customer was nearly identical for the full year ($60.84 Lakeside, $61.17 Downtown), so average revenue per customer does not separate the two locations."], "calculations": [{"metric": "Profit margin change, Lakeside, August to September (percentage points)", "inputs": "Lakeside profit margin 9.05% (2025-08) and 4.98% (2025-09)", "result": "-4.07 percentage points (verified budget_variance tool result)"}, {"metric": "Profit margin change, consolidated, August to September (percentage points)", "inputs": "Consolidated profit margin 11.47% (2025-08) and 8.38% (2025-09)", "result": "-3.09 percentage points (verified budget_variance tool result)"}, {"metric": "Profit margin change, Downtown, August to September (percentage points)", "inputs": "Downtown profit margin 13.09% (2025-08) and 10.60% (2025-09)", "result": "-2.49 percentage points (difference of verified monthly margins)"}, {"metric": "Full-year revenue variance (actual minus budget)", "inputs": "Verified 12-period totals for each entity", "result": "Downtown -$92,379 (-3.47%); Lakeside -$47,104 (-2.66%); consolidated -$139,483 (-3.15%); all unfavorable"}, {"metric": "Full-year expense variance (actual minus budget)", "inputs": "Verified 12-period totals for each entity", "result": "Downtown -$51,468 (-2.23%, favorable); Lakeside -$5,701 (-0.36%, favorable); consolidated -$57,169 (-1.47%, favorable)"}, {"metric": "Lakeside expense overrun months, total", "inputs": "Lakeside monthly expense variances for May (+$70), August (+$1,127), October (+$1,809), December (+$1,186)", "result": "+$4,192 over budget (unfavorable) across four months"}, {"metric": "Full-year profit growth, first-to-last", "inputs": "Profit 2025-01 to 2025-12 by entity", "result": "Downtown +423.27%; Lakeside +568.19%; consolidated +467.80%"}, {"metric": "December vs. November profit change, period-over-period", "inputs": "Profit 2025-11 and 2025-12 by entity", "result": "Downtown +43.09%; Lakeside +66.99%; consolidated +50.90%"}], "recommendations": ["Lakeside: review September timesheets, shift schedules, labor hours and expense ledger against August. Basis: 4.07-point margin drop, September labor cost 21.05%, and September revenue variance -4.61%. Success indicator: no month-over-month margin drop above 3 points; labor cost share tracked against the full-year 18.85% average (an internal reference, not a policy benchmark). Confirming data: September timesheets, schedules and daily sales.", "Downtown: split each month's revenue variance into customer count and revenue per customer against budget. Basis: full-year revenue variance -3.47%, monthly range -1.80% to -4.81%, and revenue per customer between $59.20 and $62.49. Success indicator: monthly revenue variance percentage narrowing toward zero. Confirming data: monthly customer counts and the budget build by driver.", "Both locations: review revenue budget assumptions and the forecast method. Basis: revenue below budget in all 24 location-months; consolidated -3.15%. Success indicator: revenue variance within a management-set tolerance (for example ±2%) for two consecutive quarters. Confirming data: budget assumptions and forecast by month.", "Lakeside: review labor hours and units output by shift and month before setting a productivity target. Basis: 2.96 vs. 3.09 units per labor hour for the year, with the gap reversing in November and December. Success indicator: units per labor hour rising toward Downtown's monthly level once a target is set. Confirming data: monthly labor hours, units output and shift schedules.", "Lakeside: review line-item expense detail for May, August, October and December. Basis: four overrun months totaling +$4,192 against a full-year expense variance of -$5,701. Success indicator: expense variance below zero in every month. Confirming data: line-item expense detail for those months."], "limitations": ["Capacity was not provided, so capacity utilization cannot be calculated for either location or the total.", "No prior-year periods exist in the data, so year-over-year, annual or prior-year comparisons are not calculable. All changes cited are period-over-period or first-to-last, as labeled.", "The data covers one year, so whether the December profit rise is seasonal cannot be tested.", "The data does not establish causes for the September margin drop, the Downtown revenue shortfall or the Lakeside expense overruns. Any cause is a hypothesis to test with the confirming data listed.", "Consolidated units are a simple sum, which assumes both locations count units the same way.", "Budgets are used as provided and have not been independently validated.", "The 18.85% labor-cost reference and the ±2% tolerance are internal or illustrative values, not Northbridge policy benchmarks.", "Data validation reported 0 errors and 0 warnings; only the optional capacity field is missing."], "approval_status": "PENDING_HUMAN_APPROVAL", "validation": {"checked_by": "deterministic Python checks (report_checks.py)", "kpi_data_available": true, "errors": 0, "warnings": 0, "issues": []}}
```

## Reflection

Failed run: 2026-12-08T13:53:57

What went wrong: During testing, I encountered an issue where the Quality Assurance agent reached its output limit of 8,000 tokens before completing the report. I believe this happened because of the amount of information being reviewed and the additional instructions I had given the agent. As a result, the application was unable to produce a complete report, even though it had already used a significant number of tokens.

How I fixed it: I increased the output limit for the Quality Assurance agent from 8,000 to 16,000 tokens. I also adjusted its instructions to produce more concise reports and simplified how the calculation data was provided to the agent. After making these changes, I tested the application again using the exact same input and was able to generate a complete report.

Fixed run: 2026-12-08T13:58:56

I verified that both runs had identical inputs, which were 13,279 characters long.

Another issue I encountered during testing was the accuracy of the AI's interpretation of financial data. In an earlier run (2026-12-08T00:49:46), the AI described Lakeside's expenses as both over and under budget within the same report. It also incorrectly described growth from January to December as year-over-year growth.

To address these issues, I provided clearer instructions to the agents and added additional checks to identify inconsistencies. The corrected report passed these checks with zero errors. Although I used the same dataset and question, the information provided to the AI changed when I added the new instructions, so this was not an identical-input comparison.

Throughout this project, I gained a better understanding of how AI can be incorporated into business analytics. One of my biggest takeaways was that just because an AI-generated response looks professional does not mean the information is accurate. Combining AI with Python calculations, testing, and human oversight helped me create a more reliable application.

I also learned that choosing an AI model is not just about selecting the most powerful model. It is important to consider accuracy, speed, and cost based on the needs of the business.

Moving forward, I would like to continue developing BusinessIQ AI, test it with real business data, improve the approval process, and explore how it could be used in an actual business environment.
