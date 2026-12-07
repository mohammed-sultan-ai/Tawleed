"""Schema parsing use cases, delegating SQL semantics to the existing parser."""
from __future__ import annotations

from domain.models import DatabaseSchema
from core.schema_parser import parse_schema
from domain.errors import DomainOperationError


def parse_ddl(ddl: str) -> DatabaseSchema:
    if not isinstance(ddl, str) or not ddl.strip():
        raise DomainOperationError("أدخل مخطط SQL يحتوي على CREATE TABLE واحد على الأقل.")
    try:
        schema = parse_schema(ddl)
    except Exception as exc:
        raise DomainOperationError(f"تعذّر تحليل SQL: {exc}") from exc
    if not schema.tables:
        details = "؛ ".join(schema.unsupported_features[:5])
        message = "لم يتم استخراج أي جدول من SQL. تحقق من صياغة CREATE TABLE."
        if details:
            message += " تفاصيل المحلل: " + details
        raise DomainOperationError(message)
    if schema.unsupported_features:
        raise DomainOperationError("توجد ميزات SQL غير مدعومة: " + "؛ ".join(schema.unsupported_features))
    return schema
