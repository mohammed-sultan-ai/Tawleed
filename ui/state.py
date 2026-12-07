"""حالة مساحة العمل والوظائف المشتركة بين صفحات توليد."""
from __future__ import annotations

import os
import streamlit as st

from ai.ai_service import (
    AIProviderError,
    SUPPORTED_PROVIDERS,
    get_default_model,
    normalize_provider,
    validate_provider,
)
from infrastructure.ai.provider_gateway import AIProviderGateway
from application.services.schema_service import parse_ddl
from ai.groq_client import DEFAULT_MODEL as DEFAULT_GROQ_MODEL
from ai.gemini_client import DEFAULT_MODEL as DEFAULT_GEMINI_MODEL
from ai.schema_compiler import validate_generation_rules_compatible
from ai.session_state import invalidate_ai_downstream_state

INPUT_MODE_AI = "ai_description"
INPUT_MODE_SQL = "sql_schema"
INPUT_MODE_COMBINED = "description_and_sql"

PAGES = [
    ("source", "المخطط", "مصدر المخطط"),
    ("review", "المراجعة", "المراجعة والتحليل"),
    ("generation", "التوليد", "إعداد التوليد"),
    ("results", "النتائج", "النتائج والتحقق"),
    ("export", "التصدير", "تصدير الملفات"),
]


def initialize_session_state() -> None:
    """Initialize workspace state and normalize legacy source mode."""
    default_provider = normalize_provider(os.environ.get("AI_PROVIDER", "groq"))
    default_model = os.environ.get(
        "GROQ_MODEL" if default_provider == "groq" else "GEMINI_MODEL",
        get_default_model(default_provider),
    )

    defaults = {
        "ddl": "",
        "schema": None,
        "generation_result": None,
        "validation": None,
        "input_mode": INPUT_MODE_SQL,
        "last_input_mode": INPUT_MODE_SQL,
        "workflow_page": "source",
        "workflow_started": True,
        "ai_description": "",
        "ai_clarifications": "",
        "ai_description_input": "",
        "ai_clarifications_input": "",
        "ddl_input": "",
        "ai_analysis": None,
        "ai_edit_json": "",
        "ai_metadata": None,
        "ai_source_text": "",
        "ai_review_checked": False,
        "ai_approved": False,
        "ai_generation_rules": {},
        "ai_compilation": None,
        "combined_schema_approved": False,
        "combined_rule_compatibility_errors": [],
        "loaded_schema_file_digest": "",
        "loaded_schema_file_name": "",
        "schema_upload_nonce": 0,
        "combined_review_checked": False,
        "combined_continue_without_rules": False,
        "active_generation_rules": {},
        "business_rule_issues": [],
        "business_rules_available": False,
        "business_rules_enabled": True,
        "schema_origin": "sql",
        "ai_provider": default_provider,
        "groq_api_key": os.environ.get("GROQ_API_KEY", ""),
        "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
        "groq_model": os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL),
        "gemini_model": os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        "ai_model": default_model,
        "records_per_table": 10,
        "edge_mode": True,
        "use_seed": False,
        "seed": 42,
        "use_rules": True,
        "generation_error": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    # Migrate the previous two-path labels to the unified source workflow.
    old_mode = st.session_state.get("input_mode")
    if old_mode == "وصف النظام بالعربية":
        st.session_state.input_mode = INPUT_MODE_AI
    st.session_state.workflow_started = True


def _current_ai_text() -> str:
    text = st.session_state.ai_description.strip()
    clarifications = st.session_state.ai_clarifications.strip()
    if clarifications:
        text += "\n\nتوضيحات المستخدم:\n" + clarifications
    return text


def _ai_analysis_is_current() -> bool:
    return bool(
        st.session_state.ai_analysis is not None
        and _current_ai_text() == st.session_state.ai_source_text
    )


def _schema_matches_ddl() -> bool:
    schema = st.session_state.schema
    return bool(schema is not None and schema.source_sql.strip() == st.session_state.ddl.strip())


def _can_review() -> bool:
    mode = st.session_state.input_mode
    if mode == INPUT_MODE_AI:
        return _ai_analysis_is_current()
    if mode == INPUT_MODE_COMBINED:
        return _ai_analysis_is_current() and _schema_matches_ddl()
    return _schema_matches_ddl()


def _can_generate() -> bool:
    if not _schema_matches_ddl():
        return False
    mode = st.session_state.input_mode
    if mode == INPUT_MODE_AI:
        return bool(st.session_state.ai_approved and _ai_analysis_is_current())
    if mode == INPUT_MODE_COMBINED:
        return bool(
            st.session_state.ai_approved
            and st.session_state.combined_schema_approved
            and _ai_analysis_is_current()
        )
    return True


def _has_results() -> bool:
    return st.session_state.generation_result is not None and st.session_state.validation is not None


def _page_allowed(page_key: str) -> bool:
    if page_key == "source":
        return True
    if page_key == "review":
        return _can_review()
    if page_key == "generation":
        return _can_generate()
    if page_key in ("results", "export"):
        return _has_results()
    return False


def _clear_generation_outputs() -> None:
    st.session_state.generation_result = None
    st.session_state.validation = None
    st.session_state.active_generation_rules = {}
    st.session_state.business_rule_issues = []
    st.session_state.generation_error = None


def _clear_ai_analysis() -> None:
    st.session_state.ai_analysis = None
    st.session_state.ai_edit_json = ""
    st.session_state.ai_metadata = None
    st.session_state.ai_source_text = ""
    st.session_state.ai_review_checked = False
    st.session_state.ai_approved = False
    st.session_state.ai_compilation = None
    st.session_state.ai_generation_rules = {}
    st.session_state.combined_schema_approved = False
    st.session_state.combined_rule_compatibility_errors = []


def _on_ai_input_change() -> None:
    """Invalidate artifacts derived from the Arabic description."""
    invalidate_ai_downstream_state(st.session_state)
    st.session_state.combined_schema_approved = False
    st.session_state.combined_rule_compatibility_errors = []
    st.session_state.combined_review_checked = False
    st.session_state.combined_continue_without_rules = False
    _clear_generation_outputs()


def _on_ai_description_input_change() -> None:
    st.session_state.ai_description = st.session_state.get("ai_description_input", "")
    _on_ai_input_change()


def _on_ai_clarifications_input_change() -> None:
    st.session_state.ai_clarifications = st.session_state.get("ai_clarifications_input", "")
    _on_ai_input_change()


def _on_sql_input_change() -> None:
    st.session_state.ddl = st.session_state.get("ddl_input", "")
    _on_sql_change()


def _on_sql_change() -> None:
    """Invalidate parsed schema and generated artifacts when SQL changes."""
    st.session_state.schema = None
    st.session_state.combined_schema_approved = False
    st.session_state.ai_approved = False if st.session_state.input_mode == INPUT_MODE_COMBINED else st.session_state.ai_approved
    st.session_state.ai_review_checked = False if st.session_state.input_mode == INPUT_MODE_COMBINED else st.session_state.ai_review_checked
    st.session_state.combined_rule_compatibility_errors = []
    st.session_state.combined_review_checked = False
    st.session_state.combined_continue_without_rules = False
    _clear_generation_outputs()


def _on_generation_settings_change() -> None:
    """Do not leave results marked current after generation settings are edited."""
    _clear_generation_outputs()


def _on_provider_change() -> None:
    provider = normalize_provider(st.session_state.ai_provider)
    model_key = "groq_model" if provider == "groq" else "gemini_model"
    st.session_state.ai_model = st.session_state.get(model_key, get_default_model(provider))


def _on_model_change() -> None:
    provider = normalize_provider(st.session_state.ai_provider)
    model_key = "groq_model" if provider == "groq" else "gemini_model"
    st.session_state[model_key] = st.session_state.ai_model


def _run_ai_analysis() -> bool:
    current_text = _current_ai_text()
    provider = normalize_provider(st.session_state.ai_provider)
    key_field = "groq_api_key" if provider == "groq" else "gemini_api_key"
    if not st.session_state.ai_description.strip():
        st.error("أضف وصف النظام باللغة العربية لتفعيل التحليل الذكي.")
        return False
    if not st.session_state.get(key_field, "").strip():
        st.error("أدخل مفتاح {} API في إعدادات الذكاء الاصطناعي أولاً.".format(SUPPORTED_PROVIDERS[provider]))
        return False

    st.session_state.ai_analysis = None
    st.session_state.ai_metadata = None
    st.session_state.ai_approved = False
    st.session_state.ai_review_checked = False
    st.session_state.ai_compilation = None
    st.session_state.ai_generation_rules = {}
    st.session_state.combined_schema_approved = False
    st.session_state.combined_rule_compatibility_errors = []
    st.session_state.combined_review_checked = False
    st.session_state.combined_continue_without_rules = False
    st.session_state.schema = None
    _clear_generation_outputs()

    with st.spinner("يحلل النموذج وصف النظام ويستخرج البنية والقواعد..."):
        try:
            analysis, metadata = AIProviderGateway().analyze(
                current_text,
                st.session_state.get(key_field, ""),
                provider=provider,
                model=st.session_state.ai_model,
            )
            metadata = dict(metadata or {})
            metadata.setdefault("provider", provider)
            st.session_state.ai_analysis = analysis
            st.session_state.ai_edit_json = analysis.model_dump_json(indent=2)
            st.session_state.ai_metadata = metadata
            st.session_state.ai_source_text = current_text
            st.session_state.schema_origin = "ai"
            st.session_state.workflow_page = "review"
            return True
        except (AIProviderError, ValueError) as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"حدث خطأ غير متوقع أثناء تحليل الوصف: {exc}")
    return False


def _parse_current_sql(*, from_ai: bool = False) -> bool:
    try:
        parsed_schema = parse_ddl(st.session_state.ddl)
        if from_ai or (st.session_state.input_mode == INPUT_MODE_AI and st.session_state.schema_origin == "ai"):
            compatibility_errors = validate_generation_rules_compatible(
                parsed_schema, st.session_state.ai_generation_rules
            )
            if compatibility_errors:
                raise ValueError(
                    "تعديل SQL لم يعد متوافقاً مع قواعد العمل المستخرجة: "
                    + "؛ ".join(compatibility_errors)
                )
        st.session_state.schema = parsed_schema
        _clear_generation_outputs()
        if st.session_state.input_mode == INPUT_MODE_SQL:
            st.session_state.schema_origin = "sql"
        return True
    except Exception as exc:
        st.session_state.schema = None
        st.error(f"تعذّر تحليل SQL: {exc}")
        return False


def _run_source_analysis() -> bool:
    """Process Arabic requirements, SQL, or both from the unified entry form."""
    description_present = bool(st.session_state.ai_description.strip())
    sql_present = bool(st.session_state.ddl.strip())

    if not description_present and not sql_present:
        st.error("أدخل وصف النظام أو مخطط SQL، ويمكنك تقديم الاثنين معاً.")
        return False

    st.session_state.workflow_page = "source"
    st.session_state.combined_schema_approved = False
    st.session_state.combined_review_checked = False
    st.session_state.combined_continue_without_rules = False
    st.session_state.ai_approved = False
    st.session_state.ai_review_checked = False
    st.session_state.ai_compilation = None
    st.session_state.ai_generation_rules = {}
    st.session_state.combined_rule_compatibility_errors = []
    _clear_generation_outputs()

    if description_present and sql_present:
        st.session_state.input_mode = INPUT_MODE_COMBINED
        st.session_state.schema_origin = "sql"
        if not _run_ai_analysis():
            return False
        if not _parse_current_sql():
            st.session_state.workflow_page = "source"
            return False
        # Keep the supplied SQL as the generation source; AI analysis is used
        # as a requirements reference for the comparison on the review page.
        st.session_state.schema_origin = "ai"
        st.session_state.workflow_page = "review"
        return True

    if description_present:
        st.session_state.input_mode = INPUT_MODE_AI
        st.session_state.schema_origin = "ai"
        return _run_ai_analysis()

    # SQL-only mode remains independent of any provider or API key.
    st.session_state.input_mode = INPUT_MODE_SQL
    st.session_state.schema_origin = "sql"
    _clear_ai_analysis()
    if _parse_current_sql():
        st.session_state.workflow_page = "review"
        return True
    return False
