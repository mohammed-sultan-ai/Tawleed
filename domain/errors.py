"""Errors shared by application use cases."""

class DomainOperationError(ValueError):
    """A requested operation violates a supported domain rule."""


class ReviewSessionNotFoundError(LookupError):
    """A review session is unknown or has expired."""


class ReviewSessionStateError(RuntimeError):
    """A review-session state or workflow choice is invalid."""
