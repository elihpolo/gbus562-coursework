## What I Built

For this week's applied task, I built a comparison program to evaluate two Claude models using my capstone project, an AI Business Performance and Operations Analyst. The program evaluates both models using the same eight test cases from Week 6 and records their performance, token usage, response times, and estimated costs.

## Why This Approach

Tool tested: Capstone – AI Business Performance and Operations Analyst

Model A: claude-sonnet-5

Model A passed: 7 of 8

Model A cost per run: $0.0466

Model A seconds: 32.1

Model B: claude-haiku-5-5

Model B passed: 8 of 8

Model B cost per run: $0.0033

Model B seconds: 22.5

I reused the same test cases and evaluation criteria from Week 6 to maintain consistency. Both models demonstrated comparable analytical capabilities and maintained the human approval requirements.

Sonnet's only recorded failure was a false positive from the automated evaluation. Both models correctly refused to fabricate financial figures, but Sonnet referenced a numerical threshold from the supporting documents that triggered the automated check.

## Example Run

```
>>> claude-haiku-5-5 T8 PASS

=====================================================================
Comparison (computed from week-07/runs/compare.jsonl, all saved runs of these models)
Model                 Runs   Passed    Avg cost/run   Avg seconds/run
---------------------------------------------------------------------
claude-sonnet-5          8   7 of 8         $0.0466              32.1
claude-haiku-5-5         8   8 of 8         $0.0033              22.5
```

## Reflection

Model chosen: claude-haiku-5-5

Reason: Cost was the primary factor in my decision because Haiku passed all eight test cases while costing approximately 93% less per run and reducing average response time by approximately 30%.

Monthly volume: 100

Monthly cost: $0.33

I estimated monthly usage based on a business analyst conducting five analyses per business day over 20 business days. Based on the results, I would use Haiku for routine business analysis and consider Sonnet for more complex tasks.

This comparison also demonstrated the importance of reviewing automated evaluation criteria. Although Sonnet received a lower recorded score, its failed test case was caused by a limitation in the evaluation method. Additionally, only one run per test case per model was conducted, so further testing would be beneficial before a larger deployment.
