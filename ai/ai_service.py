"""Provider-independent AI service layer for Tawleed."""

from __future__ import annotations

import os
from typing import Any

from .exceptions import AIProviderError
from . import gemini_client as gemini_module
from . import groq_client as groq_module
from .gemini_client import (
    DEFAULT_MODEL as GEMINI_DEFAULT_MODEL,
    SUPPORTED_MODELS as GEMINI_SUPPORTED_MODELS,
    GeminiAPIError,
)
from .groq_client import (
    DEFAULT_MODEL as GROQ_DEFAULT_MODEL,
    SUPPORTED_MODELS as GROQ_SUPPORTED_MODELS,
    GroqAPIError,
)

PROVIDER_GROQ = "groq"
PROVIDER_GEMINI = "gemini"

SUPPORTED_PROVIDERS = {
    PROVIDER_GROQ: "Groq",
    PROVIDER_GEMINI: "Google Gemini",
}

_DEFAULT_MODELS = {
    PROVIDER_GROQ: GROQ_DEFAULT_MODEL,
    PROVIDER_GEMINI: GEMINI_DEFAULT_MODEL,
}

_SUPPORTED_MODELS = {
    PROVIDER_GROQ: GROQ_SUPPORTED_MODELS,
    PROVIDER_GEMINI: GEMINI_SUPPORTED_MODELS,
}


def normalize_provider(value: Any) -> str:
    provider = str(value or "").strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError("مزود الذكاء الاصطناعي غير مدعوم: " + str(value))
    return provider


def provider_display_name(provider: Any) -> str:
    return SUPPORTED_PROVIDERS[normalize_provider(provider)]


def get_provider_models(provider: Any) -> dict[str, str]:
    return _SUPPORTED_MODELS[normalize_provider(provider)]


def get_default_model(provider: Any) -> str:
    return _DEFAULT_MODELS[normalize_provider(provider)]


def get_api_key_field(provider: Any) -> str:
    provider = normalize_provider(provider)
    if provider == PROVIDER_GROQ:
        return "groq_api_key"
    return "gemini_api_key"


def analyze_description(
    description: str,
    api_key: str,
    provider: Any = PROVIDER_GROQ,
    model: str | None = None,
    timeout: int = 90,
    response_model: Any = None,
    response_schema: dict[str, Any] | None = None,
    schema_name: str = "relational_system_analysis",
) -> tuple[Any, dict[str, Any]]:
    """Route a structured Arabic review task to the selected provider."""
    provider = normalize_provider(provider)
    if model is None:
        model = get_default_model(provider)

    if provider == PROVIDER_GROQ:
        return groq_module.analyze_arabic_description(
            description, api_key, model=model, timeout=timeout,
            **({"response_model": response_model, "response_schema": response_schema, "schema_name": schema_name} if response_model is not None else {}),
        )
    return gemini_module.analyze_arabic_description(
        description, api_key, model=model, timeout=timeout,
        **({"response_model": response_model, "response_schema": response_schema} if response_model is not None else {}),
    )


def validate_provider(
    provider: Any,
    api_key: str,
    model: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    provider = normalize_provider(provider)
    if model is None:
        model = get_default_model(provider)
    if provider == PROVIDER_GROQ:
        result = groq_module.validate_provider_configuration(api_key, model=model, timeout=timeout)
    else:
        result = gemini_module.validate_provider_configuration(api_key, model=model, timeout=timeout)
    result = dict(result or {})
    result.setdefault("provider", provider)
    return result


# Backward-compatible aliases.
analyze_arabic_description = analyze_description
validate_provider_configuration = validate_provider
test_provider_connection = validate_provider
verify_provider = validate_provider

__all__ = [
    "AIProviderError",
    "GeminiAPIError",
    "GroqAPIError",
    "PROVIDER_GROQ",
    "PROVIDER_GEMINI",
    "SUPPORTED_PROVIDERS",
    "analyze_description",
    "analyze_arabic_description",
    "get_api_key_field",
    "get_default_model",
    "get_provider_models",
    "normalize_provider",
    "provider_display_name",
    "validate_provider",
    "validate_provider_configuration",
    "test_provider_connection",
    "verify_provider",
]
