## What I Built

For this week's applied task, I created a program to compare two Claude models using my capstone project, an AI Business Performance and Operations Analyst. I ran both models through the same eight test cases from Week 6 to compare their performance, token usage, response times, and costs.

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

I wanted to use the same test cases from Week 6 to keep the comparison fair and consistent. I wanted to see if a less expensive model could perform just as well as a more expensive one.

Both models performed well and followed the human approval requirements. One thing I noticed was that Sonnet failed a test case even though it correctly refused to make up financial information. The automated check marked it as a failure because it included a number from one of the reference documents.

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

Reason: Cost was the biggest factor in my decision because Haiku passed all eight test cases, cost approximately 93% less per run, and took about 30% less time to respond.

Monthly volume: 100

Monthly cost: $0.33

I estimated that a business analyst would use this tool about five times a day for 20 working days each month. Based on my results, I would use Haiku for everyday business analysis and consider Sonnet for more complex tasks.

One of my biggest takeaways from this week's assignment was that a more expensive AI model does not necessarily mean better results. It is important to consider what the tool is being used for and whether the additional cost is worth it.

I also learned that automated testing is not always accurate and that human review is still important. Since I only ran each test case once per model, I would like to do more testing with different business scenarios before using this tool on a larger scale.
