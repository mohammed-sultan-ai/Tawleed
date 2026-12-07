"""Overall verification status that does not hide unsupported business rules."""

from __future__ import annotations

from collections.abc import Iterable


SUCCESS = "SUCCESS"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
UNEXPECTED_FAILURE = "UNEXPECTED_FAILURE"
EXPECTED_FAILURE = "EXPECTED_FAILURE"
NOT_VERIFIED = "NOT_VERIFIED"


def overall_verification_status(
    sqlite_status: str,
    business_rule_issues: Iterable[object] | None = None,
    unsupported_rules: Iterable[object] | None = None,
    *,
    business_rules_available: bool = False,
    business_rules_enabled: bool = True,
) -> str:
    """Combine SQLite checks with post-generation business-rule coverage.

    Unsupported rules do not mean the generated rows are wrong; they mean the
    full specification was not verified. Report that distinction explicitly.
    """
    if sqlite_status == UNEXPECTED_FAILURE or any(business_rule_issues or []):
        return UNEXPECTED_FAILURE
    if sqlite_status == EXPECTED_FAILURE:
        return EXPECTED_FAILURE
    if sqlite_status != SUCCESS:
        return NOT_VERIFIED
    if any(unsupported_rules or []):
        return PARTIALLY_VERIFIED
    if business_rules_available and not business_rules_enabled:
        return PARTIALLY_VERIFIED
    return SUCCESS
