"""الصفحة الخامسة: تنزيل ملفات المخطط والبيانات والتقارير."""
from __future__ import annotations

import streamlit as st

from core.exporter import (
    export_csv_bundle,
    export_json,
    export_schema_sql,
    export_sql,
    export_validation_report,
)
from ui.common import render_page_heading
from ui.state import INPUT_MODE_AI, INPUT_MODE_COMBINED, INPUT_MODE_SQL, _clear_generation_outputs


def render_export_page() -> None:
    render_page_heading(
        "ملفاتك جاهزة للاستخدام",
        "نزّل المخطط والبيانات وتقارير التحقق، ثم استخدمها في بيئة التطوير والاختبار الخاصة بك.",
        "المرحلة 5 · التصدير",
    )
    result = st.session_state.generation_result
    validation = st.session_state.validation
    if result is None or validation is None:
        st.warning("لا توجد نتائج مكتملة للتصدير.")
        if st.button("العودة إلى إعداد التوليد", key="export_to_generation_empty"):
            st.session_state.workflow_page = "generation"
            st.rerun()
        return

    ai_export = None
    if st.session_state.input_mode in (INPUT_MODE_AI, INPUT_MODE_COMBINED) and st.session_state.ai_analysis is not None:
        ai_export = st.session_state.ai_analysis.model_dump()

    st.markdown("### ملفات التصدير")
    st.caption("اختر الصيغة المناسبة لاستخدامك. ملفات البيانات الصالحة منفصلة عن الاختبارات المخالفة المتعمدة.")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.container(border=True).markdown("**schema.sql**  \nهيكل قاعدة البيانات والجداول والعلاقات.")
        st.download_button(
            "تنزيل schema.sql",
            data=export_schema_sql(result),
            file_name="schema.sql",
            mime="application/sql",
            width="stretch",
            key="download_schema_sql",
        )
        st.container(border=True).markdown("**seed.sql**  \nالسجلات الصالحة بصيغة SQL.")
        st.download_button(
            "تنزيل seed.sql",
            data=export_sql(result),
            file_name="seed.sql",
            mime="application/sql",
            width="stretch",
            key="download_seed_sql",
        )
        st.container(border=True).markdown("**tawleed_csv.zip**  \nملفات CSV المنفصلة للجداول.")
        st.download_button(
            "تنزيل ملفات CSV (ZIP)",
            data=export_csv_bundle(result),
            file_name="tawleed_csv.zip",
            mime="application/zip",
            width="stretch",
            key="download_csv_zip",
        )
    with c2:
        st.container(border=True).markdown("**data.json**  \nالبيانات ومجموعات الاختبار وملخص التحقق.")
        st.download_button(
            "تنزيل data.json",
            data=export_json(
                result,
                validation,
                ai_analysis=ai_export,
                business_rule_issues=st.session_state.business_rule_issues,
                ai_metadata=st.session_state.ai_metadata if ai_export is not None else None,
                ai_compilation=(st.session_state.ai_compilation if st.session_state.schema_origin == "ai" else None),
                business_rules_available=st.session_state.business_rules_available,
                business_rules_enabled=st.session_state.business_rules_enabled,
            ),
            file_name="data.json",
            mime="application/json",
            width="stretch",
            key="download_data_json",
        )
        st.container(border=True).markdown("**validation_report.json**  \nتفاصيل التحقق والفحوص التي نُفذت.")
        st.download_button(
            "تنزيل validation_report.json",
            data=export_validation_report(
                validation,
                st.session_state.business_rule_issues,
                generation_result=result,
                ai_compilation=(st.session_state.ai_compilation if st.session_state.schema_origin == "ai" else None),
                ai_analysis=ai_export,
                ai_metadata=st.session_state.ai_metadata if ai_export is not None else None,
                business_rules_available=st.session_state.business_rules_available,
                business_rules_enabled=st.session_state.business_rules_enabled,
            ),
            file_name="validation_report.json",
            mime="application/json",
            width="stretch",
            key="download_validation_json",
        )

    st.markdown("---")
    left, right = st.columns(2)
    with left:
        if st.button("العودة إلى النتائج", key="export_to_results"):
            st.session_state.workflow_page = "results"
            st.rerun()
    with right:
        if st.button("بدء مساحة عمل جديدة", type="primary", key="new_workspace"):
            st.session_state.workflow_started = True
            st.session_state.workflow_page = "source"
            st.session_state.schema = None
            st.session_state.ai_description = ""
            st.session_state.ai_clarifications = ""
            st.session_state.ai_description_input = ""
            st.session_state.ai_clarifications_input = ""
            st.session_state.ddl_input = ""
            st.session_state.ai_analysis = None
            st.session_state.ai_edit_json = ""
            st.session_state.ai_metadata = None
            st.session_state.ai_source_text = ""
            st.session_state.ai_approved = False
            st.session_state.ai_review_checked = False
            st.session_state.ai_compilation = None
            st.session_state.ai_generation_rules = {}
            st.session_state.combined_schema_approved = False
            st.session_state.combined_rule_compatibility_errors = []
            st.session_state.combined_review_checked = False
            st.session_state.combined_continue_without_rules = False
            st.session_state.ddl = ""
            st.session_state.ddl_input = ""
            st.session_state.schema_origin = "sql"
            st.session_state.input_mode = INPUT_MODE_SQL
            st.session_state.last_input_mode = INPUT_MODE_SQL
            st.session_state.loaded_schema_file_digest = ""
            st.session_state.loaded_schema_file_name = ""
            st.session_state.schema_upload_nonce = int(st.session_state.get("schema_upload_nonce", 0)) + 1
            _clear_generation_outputs()
            st.rerun()
