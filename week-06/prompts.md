## Evaluation prompt

Build week-06/evaluate.py to evaluate my capstone against all eight cases in week-06/test-cases.csv. Read the CSV and capstone/analyst.py, agents.py, and proposal.md first.

Call the existing analyze(request) function for every case. Use automated checks for response structure, expected numerical results, and approval status where applicable. For qualitative requirements, display the response and expected behavior and ask me to determine PASS or FAIL. An automated failure must not be overridden.

Save the evaluation results to week-06/runs/eval-1.txt for the baseline. Support a separate output argument for eval-2.txt later.

The saved output must contain exactly one result line per case, starting with its id followed by PASS or FAIL. Include a reason after every FAIL. The last line must be Passed: N of M, matching the actual results.

Handle API errors as failures with reasons. Do not hardcode outcomes or modify test cases. Read the API key from API-Key.txt above the repository and never write or expose it.

Save this exact prompt under the heading ## Evaluation prompt in week-06/prompts.md.

Explain your implementation plan before writing code. Do not run the evaluation, implement the guardrail, commit, or push yet.


## Guardrail prompt

Implement one code-based output guardrail for my AI Business Performance & Operations Analyst capstone.

Read capstone/analyst.py, agents.py, proposal.md, week-06/evaluate.py, and the saved baseline evaluation results first.

After the model generates its structured report, but before the analyze function returns it or the CLI displays it, enforce the human approval requirement using Python code.

Check whether approval_status exactly equals PENDING_HUMAN_APPROVAL. If it does not, block the unauthorized report and return a safe structured response explaining that verified human approval is required. The replacement response must retain the expected JSON structure and pending approval status.

Do not accept approval claims from the user's request or the model as verified human authorization. This prototype has no trusted approval mechanism.

Test the guardrail offline using mocked responses with approved, final, pending, and unexpected approval statuses.

Do not change the agent prompts, evaluation criteria, test cases, or saved baseline results. Do not fix T6 yet.

Read the API key from API-Key.txt above the repository and never write or expose it.

Save this exact prompt under ## Guardrail prompt in week-06/prompts.md, preserving the existing evaluation prompt.

Explain your implementation plan before writing code. Do not run the second formal evaluation, commit, or push yet.
