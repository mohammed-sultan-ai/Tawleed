"""Use cases for preparing and approving a source workspace."""
from __future__ import annotations

import json
import hmac
from typing import Any

from ai.analysis_models import SystemAnalysis
from ai.exceptions import AIProviderError
from ai.schema_compiler import compile_analysis, validate_generation_rules_compatible
from domain.errors import (
    DomainOperationError,
    ReviewSessionNotFoundError,
    ReviewSessionStateError,
)
from infrastructure.ai.provider_gateway import AIProviderGateway
from application.services.schema_service import parse_ddl
from application.review_sessions import review_session_store


def prepare_workspace(*, description: str = "", ddl: str = "",
                      provider: str = "groq", model: str | None = None,
                      api_key: str | None = None,
                      gateway: AIProviderGateway | None = None) -> dict[str, Any]:
    description = (description or "").strip()
    ddl = (ddl or "").strip()
    if not description and not ddl:
        raise DomainOperationError("أدخل وصف النظام أو مخطط SQL، ويمكنك تقديم الاثنين معاً.")
    if not (api_key or "").strip():
        raise DomainOperationError("مفتاح API مطلوب لمراجعة تصميم قاعدة البيانات باستخدام الذكاء الاصطناعي، حتى عند تقديم SQL فقط.")

    gateway = gateway or AIProviderGateway()
    schema = None
    if ddl:
        try:
            schema = parse_ddl(ddl)
        except DomainOperationError as parse_error:
            # SQL parsing failures are routed to a dedicated diagnostic task.
            # The returned correction is only a draft; no session can be approved
            # until the user accepts it and the local parser validates it.
            diagnostic, metadata = gateway.diagnose_sql(ddl, api_key or "", provider, model)
            diagnostic_data = diagnostic.model_dump(mode="json")
            return {
                "status": "sql_invalid",
                "mode": "combined" if description else "sql",
                "ddl": ddl,
                "diagnostic": {
                    **diagnostic_data,
                    "local_parser_error": str(parse_error),
                    "metadata": _safe_metadata(metadata, provider),
                },
                "schema": None,
                "support_blockers": [],
            }

    review_input = _build_review_input(
        description=description,
        ddl=ddl,
        schema=schema,
    )
    analysis, metadata, consistency_issues = _analyze_with_sql_consistency(
        review_input=review_input,
        schema=schema,
        gateway=gateway,
        api_key=api_key or "",
        provider=provider,
        model=model,
    )
    safe_metadata = _safe_metadata(metadata, provider)
    if consistency_issues:
        analysis_data = analysis.model_dump(mode="json") if analysis is not None else None
        # No review session is created for a structurally inconsistent AI result.
        # This guarantees there is no session identifier that could be approved.
        return {
            "status": "schema_mismatch",
            "mode": "combined" if description and ddl else "ai" if description else "sql",
            "analysis": analysis_data,
            "metadata": safe_metadata,
            "schema": schema.model_dump(mode="json") if schema else None,
            "ddl": ddl,
            "schema_consistency_issues": consistency_issues,
            "review_attempts": 2,
            "support_blockers": _generation_support_blockers(schema) if schema else [],
        }
    source_alignment = analysis.source_alignment.model_dump(mode="json") if analysis is not None else None
    alignment_state = _source_alignment_state(description=description, ddl=ddl, analysis=analysis)
    if alignment_state in {"source_mismatch", "source_alignment_unresolved"}:
        # Semantic disagreement or insufficient evidence is handled before a
        # review session exists, so it cannot be approved or used for generation.
        return {
            "status": alignment_state,
            "mode": "combined" if description and ddl else "ai" if description else "sql",
            "analysis": analysis.model_dump(mode="json"),
            "source_alignment": source_alignment,
            "metadata": safe_metadata,
            "schema": schema.model_dump(mode="json") if schema else None,
            "ddl": ddl,
            "support_blockers": _generation_support_blockers(schema) if schema else [],
        }

    # Prepare a locally parsed SQL + schema preview before the review screen is
    # shown. Description-only reviews previously kept ``ddl`` empty until the
    # approval action, which left the SQL / JSON tab blank before approval.
    preview_ddl = ddl
    preview_schema = schema
    if not ddl:
        try:
            preview_compilation = compile_analysis(analysis)
            preview_ddl = (preview_compilation.sql or "").strip()
            if not preview_ddl:
                raise DomainOperationError("لم ينتج مترجم التحليل أي SQL.")
            preview_schema = parse_ddl(preview_ddl)
            preview_issues = _schema_consistency_issues(preview_schema, analysis)
            if preview_issues:
                raise DomainOperationError(
                    "لم يجتز SQL المقترح مطابقة المخطط المستخرج: " + "؛ ".join(preview_issues)
                )
        except (DomainOperationError, ValueError) as exc:
            raise DomainOperationError(
                "تعذر تجهيز SQL وJSON النهائيين قبل الاعتماد: " + str(exc)
            ) from exc

    analysis_data = analysis.model_dump(mode="json")
    session = review_session_store.create(
        description=description,
        ddl=ddl,
        provider=provider,
        model=model,
        analysis=analysis_data,
        metadata=safe_metadata,
    )

    return {
        "status": "ready",
        "mode": "combined" if description and ddl else "ai" if description else "sql",
        "analysis": analysis_data,
        "source_alignment": source_alignment,
        "metadata": safe_metadata,
        "schema": schema.model_dump(mode="json") if schema else None,
        "ddl": ddl,
        "preview_ddl": preview_ddl,
        "preview_schema": preview_schema.model_dump(mode="json") if preview_schema else None,
        "review_id": session.review_id,
        "review_status": session.review_status,
        "input_fingerprint": session.input_fingerprint,
        "support_blockers": _generation_support_blockers(schema) if schema else [],
    }


def select_workspace_mode(*, review_id: str, input_fingerprint: str, mode: str,
                          selected_suggestion_ids: list[str] | None = None) -> dict[str, Any]:
    """Record the explicit user choice to preserve or improve the reviewed design."""
    session = review_session_store.get(review_id)
    if session is None:
        raise ReviewSessionNotFoundError("جلسة المراجعة غير موجودة أو انتهت صلاحيتها. أعد تجهيز مساحة العمل.")
    if not hmac.compare_digest(session.input_fingerprint, input_fingerprint):
        raise ReviewSessionStateError("بصمة المراجعة قديمة. أعد تحميل نتيجة المراجعة قبل اختيار المسار.")
    updated = review_session_store.select_workflow_mode(
        review_id, mode=mode, selected_suggestion_ids=selected_suggestion_ids or []
    )
    if updated is None:
        raise ReviewSessionNotFoundError("انتهت صلاحية جلسة المراجعة أثناء حفظ اختيارك.")
    return {
        "review_id": updated.review_id,
        "review_status": updated.review_status,
        "workflow_mode": updated.workflow_mode,
        "selected_suggestion_ids": list(updated.selected_suggestion_ids),
        "input_fingerprint": updated.input_fingerprint,
    }


def improve_workspace(*, review_id: str, input_fingerprint: str, api_key: str,
                      gateway: AIProviderGateway | None = None) -> dict[str, Any]:
    """Produce a separate improved-SQL draft from individually accepted suggestions."""
    session = review_session_store.get(review_id)
    if session is None:
        raise ReviewSessionNotFoundError("جلسة المراجعة غير موجودة أو انتهت صلاحيتها. أعد تجهيز مساحة العمل.")
    if not hmac.compare_digest(session.input_fingerprint, input_fingerprint):
        raise ReviewSessionStateError("بصمة المراجعة لا تطابق النسخة الحالية. أعد المراجعة.")
    if session.workflow_mode != "improve":
        raise ReviewSessionStateError("اختر مسار التحسين أولاً قبل طلب نسخة SQL محسّنة.")
    if not (api_key or "").strip():
        raise DomainOperationError("مفتاح API مطلوب لتوليد نسخة SQL محسّنة.")

    analysis = SystemAnalysis.model_validate(session.analysis)
    suggestions = [
        item.model_dump(mode="json") for item in analysis.improvement_suggestions
        if item.suggestion_id in set(session.selected_suggestion_ids)
    ]
    if not suggestions:
        raise ReviewSessionStateError("لا توجد اقتراحات مقبولة في جلسة المراجعة الحالية.")
    if any(not item.get("requires_schema_change", False) for item in suggestions):
        raise ReviewSessionStateError(
            "مسودة SQL المحسّنة تقبل فقط الاقتراحات التي تتطلب تغييرًا واضحًا في المخطط. "
            "قواعد التوليد التي لا تحتاج تغيير SQL تُعالج ضمن business_rules."
        )

    source_ddl = session.ddl
    if not source_ddl:
        source_ddl = compile_analysis(analysis).sql
    gateway = gateway or AIProviderGateway()
    result, metadata = gateway.improve_sql(
        ddl=source_ddl,
        description=session.description,
        analysis=session.analysis,
        suggestions=suggestions,
        api_key=api_key,
        provider=session.provider,
        model=session.model,
    )
    improved_sql = result.improved_sql.strip()
    try:
        improved_schema = parse_ddl(improved_sql)
    except DomainOperationError as exc:
        raise DomainOperationError(
            "أنتج الذكاء الاصطناعي مسودة SQL لم تجتز التحليل المحلي؛ لم نستخدمها. التفاصيل: " + str(exc)
        ) from exc
    return {
        "original_sql": source_ddl,
        "improved_sql": improved_sql,
        "summary_ar": result.summary_ar,
        "applied_suggestions": result.applied_suggestions,
        "warnings": result.warnings,
        "support_blockers": _generation_support_blockers(improved_schema),
        "metadata": _safe_metadata(metadata, session.provider),
    }


def _source_alignment_state(*, description: str, ddl: str, analysis: SystemAnalysis) -> str:
    """Return a fail-closed state for the semantic comparison of both sources.

    The semantic classification is structured AI output. The application owns
    the decision gate: only a high-confidence aligned result or a medium/high
    partial mismatch can proceed to user review. A confirmed fundamental
    mismatch and any unresolved/low-confidence result cannot create a session.
    Single-source reviews are unaffected.
    """
    if not (description and ddl):
        return "not_applicable"
    assessment = getattr(analysis, "source_alignment", None)
    if assessment is None:
        return "source_alignment_unresolved"
    status = assessment.status
    confidence = assessment.confidence
    if status == "fundamental_mismatch" and confidence == "high":
        return "source_mismatch"
    if status == "aligned" and confidence == "high":
        return "aligned"
    if status == "partial_mismatch" and confidence in {"high", "medium"}:
        return "partial_mismatch"
    return "source_alignment_unresolved"


def _assert_source_alignment_approvable(*, description: str, ddl: str, analysis: SystemAnalysis) -> None:
    """Recheck the alignment gate at approval/generation boundaries."""
    state = _source_alignment_state(description=description, ddl=ddl, analysis=analysis)
    if state == "source_mismatch":
        raise DomainOperationError(
            "تم إيقاف الاعتماد لأن وصف النظام وSQL يبدوان متعلقين بنظامين مختلفين. "
            "راجع نطاق الوصف والجداول الفعلية ثم أعد المراجعة."
        )
    if state == "source_alignment_unresolved":
        raise DomainOperationError(
            "لم يُحسم توافق الوصف مع SQL بدرجة ثقة كافية. وضّح غرض النظام أو بنية SQL ثم أعد المراجعة؛ لم يتم الاعتماد."
        )


def _normalize_identifier(value: str) -> str:
    """Normalize surrounding whitespace only; SQL identifiers remain case-exact.

    The AI contract explicitly preserves the spelling and case found in the
    user's SQL. Case-folding here would allow a response such as `CustomerID`
    to silently pass when the source column is `customer_id`.
    """
    return (value or "").strip()


def _schema_consistency_issues(schema: Any, analysis: SystemAnalysis) -> list[str]:
    """Compare AI structural claims with the locally parsed SQL schema.

    The local parser is authoritative for tables, columns, primary keys and
    foreign keys. The AI may explain meaning and identify design gaps, but it
    may not add or remove structural objects in its representation.
    """
    local_tables = {
        _normalize_identifier(name): table
        for name, table in schema.tables.items()
    }
    ai_tables = {
        _normalize_identifier(table.name): table
        for table in analysis.tables
    }
    issues: list[str] = []

    missing_tables = sorted(set(local_tables) - set(ai_tables))
    extra_tables = sorted(set(ai_tables) - set(local_tables))
    if missing_tables:
        names = [local_tables[name].name for name in missing_tables]
        issues.append("جداول موجودة في SQL ولم يذكرها تحليل الذكاء الاصطناعي: " + "، ".join(names))
    if extra_tables:
        names = [ai_tables[name].name for name in extra_tables]
        issues.append("جداول أضافها تحليل الذكاء الاصطناعي ولا توجد في SQL: " + "، ".join(names))

    expected_foreign_keys: set[tuple[str, str, str, str]] = set()
    composite_columns: set[tuple[str, str]] = set()
    for table_key, local_table in local_tables.items():
        for foreign_key in local_table.foreign_keys:
            source_key = (table_key, _normalize_identifier(foreign_key.column))
            if getattr(foreign_key, "is_composite", False):
                composite_columns.add(source_key)
                continue
            expected_foreign_keys.add((
                table_key,
                _normalize_identifier(foreign_key.column),
                _normalize_identifier(foreign_key.referenced_table),
                _normalize_identifier(foreign_key.referenced_column),
            ))

    actual_foreign_keys: set[tuple[str, str, str, str]] = set()
    for ai_table in analysis.tables:
        table_key = _normalize_identifier(ai_table.name)
        local_table = local_tables.get(table_key)
        for ai_column in ai_table.columns:
            if ai_column.foreign_key_table or ai_column.foreign_key_column:
                actual_foreign_keys.add((
                    table_key,
                    _normalize_identifier(ai_column.name),
                    _normalize_identifier(ai_column.foreign_key_table),
                    _normalize_identifier(ai_column.foreign_key_column),
                ))
                if (table_key, _normalize_identifier(ai_column.name)) in composite_columns:
                    issues.append(
                        f"حاول تحليل الذكاء الاصطناعي تمثيل جزء من مفتاح أجنبي مركب كعلاقة منفردة: "
                        f"{ai_table.name}.{ai_column.name}. لا يجوز تسطيح هذه العلاقة."
                    )

        if local_table is None:
            continue
        local_columns = {_normalize_identifier(column.name): column for column in local_table.columns}
        ai_columns = {_normalize_identifier(column.name): column for column in ai_table.columns}
        type_families = {
            "INTEGER": "integer", "REAL": "decimal", "TEXT": "text",
            "BOOLEAN": "boolean", "DATE": "date", "DATETIME": "datetime",
            "TIME": "time", "BLOB": "blob", "UNKNOWN": "unknown",
        }
        for column_key in sorted(set(local_columns) & set(ai_columns)):
            local_column = local_columns[column_key]
            ai_column = ai_columns[column_key]
            local_family = getattr(local_column.kind, "value", str(local_column.kind)).lower()
            ai_family = type_families.get(ai_column.sql_type, "unknown")
            if ai_family != "unknown" and local_family != ai_family:
                issues.append(
                    f"نوع العمود {local_table.name}.{local_column.name} لا يطابق SQL. "
                    f"في SQL: {local_column.sql_type}؛ في تحليل AI: {ai_column.sql_type}."
                )
            if bool(local_column.nullable) != bool(ai_column.nullable):
                issues.append(
                    f"قابلية NULL للعمود {local_table.name}.{local_column.name} لا تطابق SQL. "
                    f"في SQL: {'NULL مسموح' if local_column.nullable else 'NOT NULL'}؛ "
                    f"في تحليل AI: {'NULL مسموح' if ai_column.nullable else 'NOT NULL'}."
                )
            local_single_unique = bool(local_column.unique and not local_column.is_primary_key)
            ai_single_unique = bool(ai_column.unique and not ai_column.primary_key)
            if local_single_unique != ai_single_unique:
                issues.append(
                    f"قيد UNIQUE المنفرد للعمود {local_table.name}.{local_column.name} لا يطابق SQL. "
                    f"في SQL: {'فريد' if local_single_unique else 'غير مقيّد بالتفرد المنفرد'}؛ "
                    f"في تحليل AI: {'فريد' if ai_single_unique else 'غير فريد'}."
                )
        missing_columns = sorted(set(local_columns) - set(ai_columns))
        extra_columns = sorted(set(ai_columns) - set(local_columns))
        if missing_columns:
            names = [local_columns[name].name for name in missing_columns]
            issues.append(
                f"أعمدة موجودة في SQL ولم يذكرها تحليل الجدول {local_table.name}: " + "، ".join(names)
            )
        if extra_columns:
            names = [ai_columns[name].name for name in extra_columns]
            issues.append(
                f"أعمدة أضافها تحليل الجدول {local_table.name} ولا توجد في SQL: " + "، ".join(names)
            )

        local_primary_key = {
            _normalize_identifier(name)
            for name in (local_table.primary_key.columns if local_table.primary_key else [])
        }
        ai_primary_key = {
            _normalize_identifier(column.name)
            for column in ai_table.columns
            if column.primary_key
        }
        if local_primary_key != ai_primary_key:
            local_names = [local_columns[name].name for name in sorted(local_primary_key) if name in local_columns]
            ai_names = [ai_columns[name].name for name in sorted(ai_primary_key) if name in ai_columns]
            issues.append(
                f"المفتاح الأساسي في الجدول {local_table.name} لا يطابق SQL. "
                f"في SQL: {local_names or 'لا يوجد'}؛ في تحليل AI: {ai_names or 'لا يوجد'}."
            )

    missing_fks = sorted(expected_foreign_keys - actual_foreign_keys)
    extra_fks = sorted(actual_foreign_keys - expected_foreign_keys)
    if missing_fks:
        rendered = [f"{s}.{c} → {t}.{r}" for s, c, t, r in missing_fks]
        issues.append("مفاتيح أجنبية موجودة في SQL ولم يمثلها تحليل AI بدقة: " + "؛ ".join(rendered))
    if extra_fks:
        rendered = [f"{s}.{c} → {t}.{r}" for s, c, t, r in extra_fks]
        issues.append("مفاتيح أجنبية أضافها تحليل AI وغير موجودة في SQL: " + "؛ ".join(rendered))

    expected_relationships = expected_foreign_keys
    ai_relationships = {
        (
            _normalize_identifier(item.source_table),
            _normalize_identifier(item.source_column),
            _normalize_identifier(item.target_table),
            _normalize_identifier(item.target_column),
        )
        for item in analysis.relationships
    }
    missing_relationships = sorted(expected_relationships - ai_relationships)
    extra_relationships = sorted(ai_relationships - expected_relationships)
    if missing_relationships:
        rendered = [f"{s}.{c} → {t}.{r}" for s, c, t, r in missing_relationships]
        issues.append("علاقات SQL التي لم تظهر كما هي في قائمة علاقات AI: " + "؛ ".join(rendered))
    if extra_relationships:
        rendered = [f"{s}.{c} → {t}.{r}" for s, c, t, r in extra_relationships]
        issues.append("علاقات في تحليل AI لا يقابلها مفتاح أجنبي في SQL: " + "؛ ".join(rendered))

    # Keep the list stable and avoid repeating the same composite-FK warning.
    return list(dict.fromkeys(issues))


def _analyze_with_sql_consistency(
    *,
    review_input: str,
    schema: Any,
    gateway: AIProviderGateway,
    api_key: str,
    provider: str,
    model: str | None,
) -> tuple[SystemAnalysis | None, dict[str, Any], list[str]]:
    """Review with AI and allow at most one reconciliation retry for SQL.

    A response that fails the Pydantic semantic contract also consumes that
    single retry. This prevents a malformed response followed by a structural
    mismatch from silently triggering a third provider request.
    """
    attempts = 1
    retried = False
    first_contract_error: str | None = None

    try:
        analysis, metadata = gateway.analyze(review_input, api_key, provider, model)
    except AIProviderError as exc:
        message = str(exc)
        if schema is None or "التحقق البنيوي أو الدلالي" not in message:
            raise
        first_contract_error = message
        attempts = 2
        retried = True
        retry_context = (
            "\n\nفشل إخراج المراجعة السابق في اجتياز عقد التحليل البنيوي والدلالي. "
            "أعد إنشاء JSON كاملًا وصحيحًا. عند وجود SQL، لا تمثل أي جزء من مفتاح أجنبي مركب كعلاقة منفردة، "
            "والتزم بالجداول والأعمدة والمفاتيح التي يثبتها المخطط المحلي فقط. "
            "تفاصيل الرفض السابق: " + message[:1200]
        )
        try:
            analysis, metadata = gateway.analyze(review_input + retry_context, api_key, provider, model)
        except AIProviderError as retry_error:
            retry_message = str(retry_error)
            if "التحقق البنيوي أو الدلالي" not in retry_message:
                raise
            return None, {
                "review_attempts": 2,
                "schema_reconciliation_retried": True,
                "schema_reconciliation_succeeded": False,
            }, [
                "لم يتمكن الذكاء الاصطناعي من إنتاج تحليل يجتاز التحقق البنيوي بعد محاولتين. "
                "لم تُنشأ جلسة مراجعة أو اعتماد.",
                "تفاصيل المحاولة الأولى: " + first_contract_error[:1200],
                "تفاصيل المحاولة الثانية: " + retry_message[:1200],
            ]

    if schema is None:
        if retried:
            metadata = dict(metadata or {})
            metadata.update({
                "review_attempts": attempts,
                "schema_reconciliation_retried": True,
                "schema_reconciliation_succeeded": True,
            })
        return analysis, metadata, []

    issues = _schema_consistency_issues(schema, analysis)
    if not issues:
        if retried:
            metadata = dict(metadata or {})
            metadata.update({
                "review_attempts": attempts,
                "schema_reconciliation_retried": True,
                "schema_reconciliation_succeeded": True,
            })
        return analysis, metadata, []

    # A contract-validation retry already used the only retry available.
    # Return the structural differences and fail closed instead of requesting
    # a third response from the provider.
    if retried:
        merged_metadata = dict(metadata or {})
        merged_metadata.update({
            "review_attempts": 2,
            "schema_reconciliation_retried": True,
            "schema_reconciliation_succeeded": False,
        })
        return analysis, merged_metadata, issues

    reconciliation_input = (
        review_input
        + "\n\nنتيجة فحص الاتساق البنيوي الإلزامي:"
        + "\n\n"
        + "\n".join(f"- {item}" for item in issues)
        + "\n\nأعد المراجعة الآن مع الالتزام الحرفي بالمخطط المحلي المستخرج من SQL. "
          "صحح قائمة الجداول والأعمدة وحقول primary_key وforeign_key_table وforeign_key_column "
          "وقائمة relationships بحيث تطابق SQL تمامًا. لا تحذف أي عنصر موجود في المخطط المحلي ولا تضف أي عنصر غير موجود. "
          "إذا وصف المستخدم متطلبًا غير موجود بنيويًا في SQL، فلا تمثله كجدول أو عمود أو علاقة قائمة؛ "
          "اعرض التغيير البنيوي الواضح ضمن improvement_suggestions مع requires_schema_change=true، "
          "ووثّق أي غموض غير محسوم في assumptions دون طرح أسئلة. "
          "لا تحوّل أجزاء المفتاح الأجنبي المركب إلى علاقات منفردة."
    )
    attempts = 2
    retried = True
    try:
        retried_analysis, retried_metadata = gateway.analyze(
            reconciliation_input, api_key, provider, model
        )
    except AIProviderError as retry_error:
        retry_message = str(retry_error)
        if "التحقق البنيوي أو الدلالي" not in retry_message:
            raise
        return None, {
            "review_attempts": 2,
            "schema_reconciliation_retried": True,
            "schema_reconciliation_succeeded": False,
        }, [
            "لم يجتز رد الذكاء الاصطناعي التحقق البنيوي بعد إعادة المراجعة. لم تُنشأ جلسة اعتماد.",
            "تفاصيل المحاولة الأولى: " + "؛ ".join(issues),
            "تفاصيل رفض المحاولة الثانية: " + retry_message[:1200],
        ]

    remaining = _schema_consistency_issues(schema, retried_analysis)
    merged_metadata = dict(retried_metadata or {})
    merged_metadata.update({
        "review_attempts": attempts,
        "schema_reconciliation_retried": retried,
        "schema_reconciliation_succeeded": not remaining,
    })
    return retried_analysis, merged_metadata, remaining

def _generation_support_blockers(schema: Any) -> list[str]:
    """List features that the existing generation engine cannot safely process."""
    blockers: list[str] = []
    if schema is None:
        return blockers
    for table in schema.tables.values():
        for foreign_key in table.foreign_keys:
            if getattr(foreign_key, "is_composite", False):
                blockers.append(
                    f"العلاقة الأجنبية المركبة في الجدول {table.name} غير مدعومة حاليًا. "
                    "لا يمكن ضمان ربط مكوناتها كوحدة واحدة، لذلك لن يُسمح باعتماد هذا المخطط للتوليد."
                )
    return list(dict.fromkeys(blockers))


def _build_review_input(
    *,
    description: str,
    ddl: str,
    schema: Any,
) -> str:
    """Build one review request containing each user source and parsed SQL facts.

    The provider clients send this text as untrusted user content. The system
    prompt defines how the model must distinguish the supplied sources.
    """
    sections: list[str] = [
        "حزمة مدخلات لمراجعة تصميم قاعدة بيانات. حلل المصادر المتاحة، ووثّق الافتراضات الضرورية بوضوح دون طرح أسئلة أو إيقاف المراجعة."
    ]
    if description:
        sections.append("وصف النظام الذي قدمه المستخدم:\n" + description)
    if ddl:
        sections.append("مخطط SQL الأصلي الذي قدمه المستخدم (للمراجعة فقط، لا تعدّله):\n" + ddl)
    if schema is not None:
        parsed_schema = json.dumps(schema.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
        sections.append(
            "المخطط المستخرج محلياً من SQL بواسطة محلل المشروع، بصيغة JSON. استخدمه كبيانات بنيوية مستخرجة ولا تستبدله بتخمين:\n"
            + parsed_schema
        )
    return "\n\n".join(sections)


def approve_workspace(
    *,
    analysis_data: dict[str, Any] | None = None,
    ddl: str = "",
    generation_rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Legacy v1 compilation/preview behavior retained for compatibility.

    This path does not create a session approval proof. The generation gate
    added later must only honor approvals recorded by approve_review_session.
    """
    compilation_data: dict[str, Any] | None = None
    rules: dict[str, Any] = dict(generation_rules or {})
    effective_ddl = (ddl or "").strip()
    analysis: SystemAnalysis | None = None
    if analysis_data is not None:
        analysis = SystemAnalysis.model_validate(analysis_data)
        if effective_ddl:
            source_schema_for_compilation = parse_ddl(effective_ddl)
            compilation = compile_analysis(
                analysis,
                allow_schema_constraints=False,
                source_schema=source_schema_for_compilation,
            )
        else:
            compilation = compile_analysis(analysis)
        compilation_data = {
            "applied_rules": list(compilation.applied_rules),
            "unsupported_rules": list(compilation.unsupported_rules),
            "warnings": list(compilation.warnings),
        }
        rules = compilation.generation_rules
        if not effective_ddl:
            effective_ddl = compilation.sql
        else:
            schema_for_validation = parse_ddl(effective_ddl)
            compatibility_errors = validate_generation_rules_compatible(schema_for_validation, rules)
            if compatibility_errors:
                raise DomainOperationError(
                    "المخطط المقدم لا يتوافق مع قواعد العمل المستخرجة: " + "؛ ".join(compatibility_errors)
                )
    schema = parse_ddl(effective_ddl)
    if analysis is None and rules:
        compatibility_errors = validate_generation_rules_compatible(schema, rules)
        if compatibility_errors:
            raise DomainOperationError("قواعد العمل المقدمة لا تتوافق مع SQL الحالي: " + "؛ ".join(compatibility_errors))
    return {
        "ddl": effective_ddl,
        "schema": schema.model_dump(mode="json"),
        "generation_rules": rules,
        "compilation": compilation_data,
        "analysis": analysis.model_dump(mode="json") if analysis else None,
    }


def approve_review_session(
    *,
    review_id: str,
    input_fingerprint: str,
    confirmed: bool,
) -> dict[str, Any]:
    """Compile and record explicit user approval for one completed review.

    The analysis and original DDL are loaded only from the server-side review
    session. Client-submitted analysis/SQL/rules are deliberately not accepted
    here, preventing callers from replacing the reviewed material at approval.
    """
    if confirmed is not True:
        raise DomainOperationError("يجب تأكيد موافقة المستخدم الصريحة قبل اعتماد التصميم.")

    session = review_session_store.get(review_id)
    if session is None:
        raise ReviewSessionNotFoundError("جلسة المراجعة غير موجودة أو انتهت صلاحيتها. أعد تجهيز مساحة العمل.")
    if session.review_status != "ready_for_approval":
        raise ReviewSessionStateError("جلسة المراجعة غير جاهزة للاعتماد.")
    if not hmac.compare_digest(session.input_fingerprint, input_fingerprint):
        raise ReviewSessionStateError("بصمة المدخلات لا تطابق النسخة التي تمت مراجعتها. أعد المراجعة قبل الاعتماد.")

    # A retry of the same approval request returns the existing approval proof.
    if session.is_approved:
        return _approved_workspace_response(session)

    if session.workflow_mode not in {"as_is", "improve"}:
        raise ReviewSessionStateError("اختر أولاً استخدام التصميم كما هو أو تطبيق تحسينات الذكاء الاصطناعي.")
    if session.workflow_mode == "improve":
        raise ReviewSessionStateError(
            "مسار التحسين لا يعتمد SQL الأصلي مباشرة. راجع مسودة SQL المحسّنة واقبلها، "
            "ثم أعد مراجعة النسخة الجديدة قبل اعتمادها."
        )
    analysis = SystemAnalysis.model_validate(session.analysis)
    _assert_source_alignment_approvable(
        description=session.description,
        ddl=session.ddl,
        analysis=analysis,
    )
    effective_ddl = (session.ddl or "").strip()
    if effective_ddl:
        # The user supplied a real schema. Compile only generator-side rules;
        # CHECK/UNIQUE constraints must already exist in SQL or remain explicit
        # unsupported recommendations. Never mutate a supplied DDL in as-is mode.
        schema = parse_ddl(effective_ddl)
        consistency_issues = _schema_consistency_issues(schema, analysis)
        if consistency_issues:
            raise DomainOperationError(
                "تعذر اعتماد المخطط لأن تحليل الذكاء الاصطناعي لا يطابق SQL: "
                + "؛ ".join(consistency_issues)
            )
        compilation = compile_analysis(
            analysis,
            allow_schema_constraints=False,
            source_schema=schema,
        )
    else:
        # Description-only input has no original DDL to preserve. The compiler
        # is responsible for creating the initial schema, including explicitly
        # requested structural constraints.
        compilation = compile_analysis(analysis)
        effective_ddl = (compilation.sql or "").strip()
        if not effective_ddl:
            raise DomainOperationError(
                "لم ينتج مترجم التحليل أي SQL رغم اكتمال المراجعة. أعد مراجعة التصميم؛ لم يتم اعتماد أي مخطط."
            )
        schema = parse_ddl(effective_ddl)
        expected_tables = {table.name for table in analysis.tables}
        parsed_tables = set(schema.tables)
        if expected_tables != parsed_tables:
            missing = sorted(expected_tables - parsed_tables)
            extra = sorted(parsed_tables - expected_tables)
            details = []
            if missing:
                details.append("جداول لم يستخرجها المحلل: " + "، ".join(missing))
            if extra:
                details.append("جداول غير متوقعة في SQL الناتج: " + "، ".join(extra))
            raise DomainOperationError(
                "تعذر اعتماد SQL الناتج لأن بنية الجداول لا تطابق التحليل. " + "؛ ".join(details)
            )

    compilation_data = {
        "applied_rules": list(compilation.applied_rules),
        "unsupported_rules": list(compilation.unsupported_rules),
        "warnings": list(compilation.warnings),
    }
    rules = dict(compilation.generation_rules)
    blockers = _generation_support_blockers(schema)
    if blockers:
        raise DomainOperationError("لا يمكن اعتماد المخطط للتوليد بسبب ميزات غير مدعومة: " + "؛ ".join(blockers))
    compatibility_errors = validate_generation_rules_compatible(schema, rules)
    if compatibility_errors:
        raise DomainOperationError(
            "المخطط المقدم لا يتوافق مع قواعد العمل المستخرجة: " + "؛ ".join(compatibility_errors)
        )

    approved_session = review_session_store.mark_approved(
        review_id,
        expected_fingerprint=input_fingerprint,
        ddl=effective_ddl,
        schema=schema.model_dump(mode="json"),
        generation_rules=rules,
        compilation=compilation_data,
    )
    if approved_session is None:
        raise ReviewSessionNotFoundError("انتهت صلاحية جلسة المراجعة أثناء اعتماد التصميم.")
    return _approved_workspace_response(approved_session)


def get_approved_generation_context(
    *,
    review_id: str,
    approval_id: str,
    input_fingerprint: str,
    requested_ddl: str,
) -> dict[str, Any]:
    """Load the authoritative generation inputs from a valid server approval.

    Client-submitted SQL and AI metadata are never used as generation sources.
    The SQL field is retained in the v1 request shape and must match the exact
    approved DDL (apart from surrounding whitespace).
    """
    session = review_session_store.get_approved_for_generation(
        review_id,
        approval_id=approval_id,
        expected_fingerprint=input_fingerprint,
    )
    if session is None:
        raise ReviewSessionNotFoundError(
            "جلسة المراجعة غير موجودة أو انتهت صلاحيتها. أعد تجهيز مساحة العمل واعتمادها."
        )
    approved_ddl = (session.approved_ddl or "").strip()
    if not approved_ddl:
        raise ReviewSessionStateError("لا يحتوي الاعتماد على مخطط SQL صالح للتوليد.")
    approved_schema = parse_ddl(approved_ddl)
    approved_analysis = SystemAnalysis.model_validate(session.analysis)
    _assert_source_alignment_approvable(
        description=session.description,
        ddl=session.ddl,
        analysis=approved_analysis,
    )
    consistency_issues = _schema_consistency_issues(approved_schema, approved_analysis)
    if consistency_issues:
        raise ReviewSessionStateError(
            "لم يعد تحليل الجلسة مطابقًا للمخطط المعتمد: " + "؛ ".join(consistency_issues)
        )
    blockers = _generation_support_blockers(approved_schema)
    if blockers:
        raise DomainOperationError("التوليد متوقف بسبب ميزة غير مدعومة: " + "؛ ".join(blockers))
    if (requested_ddl or "").strip() != approved_ddl:
        raise ReviewSessionStateError(
            "مخطط SQL المرسل لا يطابق المخطط الذي وافق عليه المستخدم. أعد المراجعة والاعتماد."
        )
    return {
        "ddl": session.approved_ddl,
        "business_rules": dict(session.approved_generation_rules or {}),
        "analysis": dict(session.analysis or {}),
        "metadata": dict(session.metadata or {}),
        "compilation": dict(session.approved_compilation or {}),
        "review_id": session.review_id,
        "approval_id": session.approval_id,
        "input_fingerprint": session.approved_fingerprint,
    }


def _approved_workspace_response(session: Any) -> dict[str, Any]:
    """Build the API payload from the approval record stored by the server."""
    if not session.is_approved:
        raise ReviewSessionStateError("لا يوجد اعتماد صالح لهذه النسخة من جلسة المراجعة.")
    return {
        "approval_status": "approved",
        "review_id": session.review_id,
        "input_fingerprint": session.approved_fingerprint,
        "approval_id": session.approval_id,
        "ddl": session.approved_ddl,
        "schema": session.approved_schema,
        "generation_rules": session.approved_generation_rules,
        "compilation": session.approved_compilation,
        "analysis": session.analysis,
    }


def _safe_metadata(metadata: Any, provider: str) -> dict[str, Any]:
    """Whitelist diagnostic metadata; never propagate API keys or raw headers."""
    source = dict(metadata or {})
    allowed = ("provider", "model", "request_id", "response_id", "finish_reason", "usage", "duration_ms", "review_attempts", "schema_reconciliation_retried", "schema_reconciliation_succeeded")
    safe = {key: source[key] for key in allowed if key in source}
    safe.setdefault("provider", provider)
    return safe
