"""Shared exceptions for AI provider integrations."""


class AIProviderError(RuntimeError):
    """Safe, user-facing provider error without exposing credentials."""