"""The four sequential agents: Data Analyst -> Business Operations Analyst -> Process Improvement
Consultant -> Quality Assurance Reviewer.

  - The Data Analyst runs a tool-use loop of at most MAX_ANALYST_ITERATIONS model calls over the
    Python tools in calc_tools.py (the last iteration may not call tools).
  - The other three are single model calls. Each system prompt is re-read from prompts/ on every call.
  - The QA Reviewer returns the final JSON. Its JSON is parsed and its keys checked; if it is not valid
    JSON, one repair attempt is made.

The API key is read from API-Key.txt in the folder above the repository. It is held in memory only and
is never printed, logged, or written to a file. Every failure surfaces as AnalysisError with a message
that never contains the key.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import anthropic

import calc_tools

DEFAULT_MODEL = "claude-haiku-5-5"        # chosen from the Week 7 comparison (8 of 8 passed, about 93% cheaper)
SUPPORTED_MODELS = ("claude-haiku-5-5", "claude-sonnet-5")      # priced in week-07/prices.csv; any model id works
# Override with the CAPSTONE_MODEL environment variable or analyst.py --model; week-07/compare.py sets agents.MODEL.
MODEL = os.environ.get("CAPSTONE_MODEL") or DEFAULT_MODEL
MAX_TOKENS = 8000                  # per model call; the model's thinking counts toward this
QA_MAX_TOKENS = 16000              # the QA Reviewer writes the whole final report, so it gets a larger limit
MAX_ANALYST_ITERATIONS = 4
REQUIRED_KEYS = ("findings", "calculations", "recommendations", "limitations", "approval_status")

HERE = Path(__file__).resolve().parent
PROMPTS_DIR = HERE / "prompts"
KEY_PATH = HERE.parent.parent / "API-Key.txt"      # the folder above the repository


class AnalysisError(Exception):
    """Any failure in the analysis: bad input, API trouble, or an unusable model answer."""


class TruncatedAnswer(AnalysisError):
    """The model stopped at its output limit, so the answer is incomplete. Never used as a result."""


_client: anthropic.Anthropic | None = None


def _api_key() -> str:
    try:
        text = KEY_PATH.read_text(encoding="utf-8")
    except OSError as e:
        raise AnalysisError(f"Could not read the API key file at {KEY_PATH} ({e.__class__.__name__}).") from None
    for pattern in (r"sk-ant-[A-Za-z0-9_\-]+", r"x-api-key:\s*([^\s\"'\\]+)"):
        m = re.search(pattern, text)
        if m:
            return m.group(1) if m.groups() else m.group(0)
    if len(text.split()) == 1:
        return text.strip()
    raise AnalysisError(f"No API key found in {KEY_PATH}.")


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=_api_key(), max_retries=2, timeout=120.0)
    return _client


def read_prompt(name: str) -> str:
    try:
        return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()
    except OSError as e:
        raise AnalysisError(f"Could not read prompt '{name}' ({e.__class__.__name__}).") from None


class Usage:
    """Token counts per agent, filled in by every model call."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.by_agent: dict[str, dict[str, int]] = {}

    def totals(self) -> tuple[int, int]:
        """(input tokens, output tokens) across every call recorded so far, all agents."""
        return (sum(u["input_tokens"] for u in self.by_agent.values()),
                sum(u["output_tokens"] for u in self.by_agent.values()))

    def add(self, agent: str, response: Any) -> None:
        u = self.by_agent.setdefault(agent, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        u["calls"] += 1
        u["input_tokens"] += response.usage.input_tokens
        u["output_tokens"] += response.usage.output_tokens
        if self.verbose:
            print(f"[tokens] {agent}: in={response.usage.input_tokens} out={response.usage.output_tokens}",
                  file=sys.stderr, flush=True)


def _create(agent: str, usage: Usage, max_tokens: int | None = None, **kwargs: Any) -> Any:
    limit = max_tokens or MAX_TOKENS
    try:
        response = _get_client().messages.create(model=MODEL, max_tokens=limit, **kwargs)
    except anthropic.AuthenticationError:
        raise AnalysisError(f"{agent}: the API rejected the API key.") from None
    except anthropic.NotFoundError:
        raise AnalysisError(f"{agent}: model {MODEL!r} was not found for this API key.") from None
    except anthropic.RateLimitError:
        raise AnalysisError(f"{agent}: rate limited by the API; try again shortly.") from None
    except anthropic.APIConnectionError:
        raise AnalysisError(f"{agent}: could not connect to the API.") from None
    except anthropic.APIStatusError as e:
        raise AnalysisError(f"{agent}: the API returned an error (status {e.status_code}).") from None
    except anthropic.APIError as e:
        raise AnalysisError(f"{agent}: API error ({e.__class__.__name__}).") from None
    usage.add(agent, response)
    if response.stop_reason == "max_tokens":
        raise TruncatedAnswer(f"{agent}'s answer was cut off at max_tokens={limit}, so it is incomplete and was "
                              "discarded. No partial report is shown; try a narrower focus or fewer categories.")
    return response


def _text(response: Any) -> str:
    return "".join(b.text for b in response.content if b.type == "text").strip()


def _single_call(agent: str, user: str, usage: Usage) -> str:
    response = _create(agent, usage, system=read_prompt(agent),
                       messages=[{"role": "user", "content": user}])
    text = _text(response)
    if not text:
        raise AnalysisError(f"{agent} returned an empty answer.")
    return text


# ---------------------------------------------------------------------------
# Agent 1: Data Analyst (tool-use loop)
# ---------------------------------------------------------------------------

def data_analyst(request: str, snippets: str, usage: Usage) -> tuple[str, list[dict]]:
    """Returns (the analyst's notes, the log of tool calls with their Python results)."""
    messages: list[dict] = [{"role": "user", "content":
                             f"Request:\n{request}\n\nReference excerpts:\n{snippets}"}]
    log: list[dict] = []
    for i in range(1, MAX_ANALYST_ITERATIONS + 1):
        last = i == MAX_ANALYST_ITERATIONS
        response = _create("data_analyst", usage, system=read_prompt("data_analyst"),
                           messages=messages, tools=calc_tools.TOOL_SPECS,
                           tool_choice={"type": "none"} if last else {"type": "auto"})
        calls = [b for b in response.content if b.type == "tool_use"]
        if not calls:
            return _text(response) or "(no notes)", log
        if last:
            break
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for c in calls:
            result = calc_tools.run_tool(c.name, c.input)
            log.append({"tool": c.name, "inputs": c.input, "result": result})
            results.append({"type": "tool_result", "tool_use_id": c.id,
                            "content": json.dumps(result), "is_error": "error" in result})
        messages.append({"role": "user", "content": results})
    raise AnalysisError(f"The Data Analyst did not finish within {MAX_ANALYST_ITERATIONS} iterations.")


# ---------------------------------------------------------------------------
# Agents 2-4
# ---------------------------------------------------------------------------

def operations_analyst(request: str, snippets: str, analyst_notes: str, usage: Usage) -> str:
    return _single_call("operations_analyst",
                        f"Request:\n{request}\n\nData Analyst output:\n{analyst_notes}\n\n"
                        f"Reference excerpts:\n{snippets}", usage)


def process_consultant(request: str, snippets: str, analyst_notes: str, ops_notes: str, usage: Usage) -> str:
    return _single_call("process_consultant",
                        f"Request:\n{request}\n\nData Analyst output:\n{analyst_notes}\n\n"
                        f"Operations Analyst findings:\n{ops_notes}\n\nReference excerpts:\n{snippets}", usage)


def extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object found")
    obj = json.loads(text[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("JSON is not an object")
    return obj


def check_shape(obj: dict) -> None:
    """The keys the report must have, and their basic types. Values are never filled in or changed."""
    missing = [k for k in REQUIRED_KEYS if k not in obj]
    if missing:
        raise ValueError(f"missing keys: {', '.join(missing)}")
    for k in ("findings", "calculations", "recommendations", "limitations"):
        if not isinstance(obj[k], list):
            raise ValueError(f"'{k}' must be a list")
    if not isinstance(obj["approval_status"], str):
        raise ValueError("'approval_status' must be a string")
    if "executive_summary" in obj and not isinstance(obj["executive_summary"], str):
        raise ValueError("'executive_summary' must be a string when present")


def qa_reviewer(request: str, snippets: str, calc_log: list[dict], analyst_notes: str, ops_notes: str,
                recs: str, usage: Usage) -> dict:
    user = (f"Request:\n{request}\n\n"
            f"Verified calculation results from the Python tools (JSON):\n{json.dumps(calc_log, separators=(",", ":"))}\n\n"
            f"Data Analyst output:\n{analyst_notes}\n\nOperations Analyst findings:\n{ops_notes}\n\n"
            f"Process Improvement Consultant recommendations:\n{recs}\n\nReference excerpts:\n{snippets}\n\n"
            "Reply with the final JSON object only.")
    messages: list[dict] = [{"role": "user", "content": user}]
    for attempt in (1, 2):
        response = _create("qa_reviewer", usage, max_tokens=QA_MAX_TOKENS, system=read_prompt("qa_reviewer"),
                           messages=messages)
        text = _text(response)
        try:
            obj = extract_json(text)
            check_shape(obj)
            return obj
        except ValueError as e:        # json.JSONDecodeError is a ValueError
            if attempt == 2:
                raise AnalysisError(f"The QA Reviewer's answer was not valid report JSON ({e}).") from None
            messages += [{"role": "assistant", "content": text or "(empty)"},
                         {"role": "user", "content": f"That was not valid ({e}). Reply again with only the "
                                                     "JSON object with the five required keys."}]
    raise AnalysisError("unreachable")
