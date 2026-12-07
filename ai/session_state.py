"""Small, Streamlit-independent state invalidation helpers for the AI workflow."""

from __future__ import annotations

from typing import MutableMapping, Any


def invalidate_ai_downstream_state(state: MutableMapping[str, Any]) -> None:
    """Invalidate every artifact derived from the Arabic description.

    Keep the last analysis visible so the UI can mark it as stale, but do not
    allow its SQL schema, generated rows, validation, or approval to be reused.
    """
    reset_values = {
        "ai_review_checked": False,
        "ai_approved": False,
        "ai_compilation": None,
        "ai_generation_rules": {},
        "schema": None,
        "generation_result": None,
        "validation": None,
        "active_generation_rules": {},
        "business_rule_issues": [],
    }
    for key, value in reset_values.items():
        state[key] = value
