"""Friendly model names for display; the actual API identifiers are always what is sent and logged."""

from __future__ import annotations

FRIENDLY = {"claude-haiku-5-5": "Claude Haiku 5.5 (fast, low cost)",
            "claude-sonnet-5": "Claude Sonnet 5 (deeper reasoning)"}


def friendly(model_id: str) -> str:
    """A readable name, or the identifier itself for an unknown model."""
    return FRIENDLY.get(model_id, model_id)


def short(model_id: str) -> str:
    return friendly(model_id).split(" (")[0]
