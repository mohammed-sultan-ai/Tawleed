"""Export orchestration using the existing tested exporters."""
from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from core.exporter import (
    export_csv_bundle,
    export_json,
    export_schema_sql,
    export_sql,
    export_validation_report,
)
from domain.models import GenerationResult, ValidationSummary
from application.transport import from_transport_data


def build_export_files(*, generation_result: dict[str, Any], validation: dict[str, Any],
                       business_rule_issues: list[dict[str, Any]] | None = None,
                       ai_analysis: dict[str, Any] | None = None,
                       ai_metadata: dict[str, Any] | None = None,
                       compilation: dict[str, Any] | None = None,
                       business_rules_available: bool = False,
                       business_rules_enabled: bool = True) -> dict[str, bytes]:
    result = GenerationResult.model_validate(from_transport_data(generation_result))
    summary = ValidationSummary.model_validate(from_transport_data(validation))
    issues = business_rule_issues or []
    return {
        "schema.sql": export_schema_sql(result).encode("utf-8"),
        "seed.sql": export_sql(result).encode("utf-8"),
        "data.json": export_json(
            result, summary, ai_analysis=ai_analysis, business_rule_issues=issues,
            ai_metadata=ai_metadata, ai_compilation=_compilation_proxy(compilation),
            business_rules_available=business_rules_available,
            business_rules_enabled=business_rules_enabled,
        ).encode("utf-8"),
        "validation_report.json": export_validation_report(
            summary, issues, result, _compilation_proxy(compilation), ai_analysis,
            ai_metadata, business_rules_available, business_rules_enabled,
        ).encode("utf-8"),
        "tawleed_csv.zip": export_csv_bundle(result),
    }


def make_bundle(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


class _CompilationProxy:
    def __init__(self, data: dict[str, Any] | None):
        data = data or {}
        self.applied_rules = data.get("applied_rules", [])
        self.unsupported_rules = data.get("unsupported_rules", [])
        self.warnings = data.get("warnings", [])


def _compilation_proxy(data: dict[str, Any] | None):
    return _CompilationProxy(data) if data is not None else None
