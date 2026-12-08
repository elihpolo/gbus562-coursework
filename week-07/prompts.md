## Comparison prompt

### Original prompt (as submitted; the message was cut off after "The program must only")

I want to build a comparison program for my AI Business Performance & Operations Analyst capstone to determine which model provides the best balance of quality, cost, and speed.

Use my existing capstone files and all eight test cases in week-06/test-cases.csv. Keep the existing four-agent workflow, automated checks, manual PASS/FAIL evaluation, and human approval guardrails. Leave the T6 check unchanged so both models are evaluated consistently.

Create a week-07 folder and prices.csv with the exact columns model,input_per_million,output_per_million and the following prices:

claude-sonnet-5,2.00,10.00
claude-haiku-5-5,0.10,0.50

Build week-07/compare.py so I can specify models using --models. Make the capstone model configurable while keeping Sonnet 5 as the default. Reuse my existing evaluation code rather than rebuilding the entire program.

Run every test case on each selected model using the same evaluation criteria. Keep prompt caching disabled.

After each completed case, automatically append one JSON line to week-07/runs/compare.jsonl with these exact nine fields:

timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds, result.

Input and output tokens must be whole-number totals across every Claude API call made for that case. Seconds must be the total elapsed time for the case, excluding time spent waiting for manual grading. Result must be PASS or FAIL.

The program must only

### Clarifications

Yes, your assumptions are correct.

The program must only append to compare.jsonl and never overwrite or manually edit previous runs.

The input field should contain the original test case request. The output field should contain the final JSON report or the error message if the case fails to execute.

Print each case ID, PASS or FAIL, and the reason for any failure. At the end, print a comparison table with each model's pass count, average cost per run calculated from prices.csv, and average seconds per run. Calculate these figures directly from the saved run log.

Read my API key from API-Key.txt in the folder above my repository. Never display it or write it to any file.

Save my original comparison prompt and these clarifications in week-07/prompts.md under the exact heading ## Comparison prompt.

Keep the existing T6 check, manual grading, and human approval guardrails unchanged. Preserve all previous evaluation results.

I approve your implementation plan. Build the comparison program, check that it meets these requirements, and provide the command to run both models. Do not start the paid API tests yet.
