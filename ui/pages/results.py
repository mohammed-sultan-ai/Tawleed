"""الصفحة الرابعة: عرض البيانات ونتائج التحقق."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.deferred_updates import materialize_deferred_updates
from core.verification_status import overall_verification_status
from ui.common import render_page_heading
from utils.formatting import result_metrics, table_dataframe, validation_metrics


def render_results_page() -> None:
    render_page_heading(
        "نتائج التوليد والتحقق",
        "راجع السجلات الطبيعية وحالات الحواف والاختبارات المخالفة، وافهم ما تم التحقق منه فعلياً.",
        "المرحلة 4 · النتائج والتحقق",
    )
    result = st.session_state.generation_result
    validation = st.session_state.validation
    if result is None or validation is None:
        st.info("لا توجد نتائج بعد. انتقل إلى إعداد التوليد وشغّل المحرك.")
        if st.button("الانتقال إلى إعداد التوليد", type="primary", key="results_to_generation_empty"):
            st.session_state.workflow_page = "generation"
            st.rerun()
        return

    metrics = result_metrics(result)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("الجداول", metrics["عدد الجداول"])
    m2.metric("السجلات الصالحة", metrics["السجلات الصالحة"])
    m3.metric("حالات الحواف الصالحة", metrics["حالات الحواف الصالحة"])
    m4.metric("اختبارات المخالفات", metrics["اختبارات المخالفات"])

    business_issues = st.session_state.business_rule_issues
    active_compilation = st.session_state.ai_compilation if st.session_state.schema_origin == "ai" else None
    unsupported_rules = active_compilation.unsupported_rules if active_compilation is not None else []
    overall_status = overall_verification_status(
        validation.status,
        business_issues,
        unsupported_rules,
        business_rules_available=st.session_state.business_rules_available,
        business_rules_enabled=st.session_state.business_rules_enabled,
    )
    if overall_status == "SUCCESS":
        st.success("SUCCESS — اجتازت السجلات الصالحة فحوص SQLite وقواعد العمل المدعومة، ورُفضت الاختبارات المخالفة كما هو متوقع.")
    elif overall_status == "PARTIALLY_VERIFIED":
        st.warning("PARTIALLY_VERIFIED — اجتازت البيانات الفحوص المدعومة، لكن توجد قواعد عمل مستخرجة لم يطبقها المحرك؛ لا تعتبر النتيجة تحققاً شاملاً.")
    elif overall_status == "EXPECTED_FAILURE":
        st.warning("EXPECTED_FAILURE — راجع تفاصيل الاختبارات المتعمدة.")
    else:
        st.error("UNEXPECTED_FAILURE — توجد مخالفة غير متوقعة في SQLite أو قواعد العمل المدعومة.")

    st.caption(
        f"فحص المفاتيح الخارجية: {validation.pragma_foreign_key_check or 'لا توجد مخالفات'} | "
        f"integrity_check: {validation.pragma_integrity_check}"
    )
    st.markdown("### ملخص التحقق")
    st.dataframe(
        pd.DataFrame([{"مؤشر": key, "القيمة": value} for key, value in validation_metrics(validation).items()]),
        width="stretch",
        hide_index=True,
    )

    if st.session_state.active_generation_rules:
        if business_issues:
            st.error(f"فشل التحقق من {len(business_issues)} مخالفة في قواعد العمل المدعومة.")
            st.dataframe(pd.DataFrame(business_issues), width="stretch", hide_index=True)
        elif unsupported_rules:
            st.warning("اجتازت البيانات الفحوص المدعومة فقط. القواعد غير المدعومة لم يتم التحقق منها.")
        elif st.session_state.business_rules_available and not st.session_state.business_rules_enabled:
            st.warning("لم تُفعّل قواعد العمل؛ هذه النتيجة لا تثبت الالتزام بها.")
        else:
            st.success("اجتازت السجلات الصالحة فحوص قواعد العمل التي يدعمها المحرك.")

    if result.warnings:
        with st.expander("تحذيرات التوليد", expanded=bool(result.warnings)):
            for warning in result.warnings:
                st.write(f"• {warning}")

    st.markdown("### البيانات حسب الجدول")
    display_valid_records = materialize_deferred_updates(result.valid_records, result.deferred_updates)
    if result.deferred_updates:
        st.caption("عُرضت قيم المفاتيح الخارجية النهائية بعد تطبيق التحديثات المؤجلة اللازمة للدورات العلائقية.")
    tabs = st.tabs(list(display_valid_records.keys()))
    for tab, (table_name, rows) in zip(tabs, display_valid_records.items()):
        with tab:
            st.markdown(f"#### السجلات الصالحة — {table_name}")
            st.dataframe(table_dataframe(rows), width="stretch", hide_index=True)
            edge_rows = result.valid_edge_records.get(table_name, [])
            if edge_rows:
                st.markdown(f"#### حالات الحواف الصالحة — {table_name}")
                st.dataframe(table_dataframe(edge_rows), width="stretch", hide_index=True)

    with st.expander("تفاصيل حالات الحواف"):
        if result.edge_case_metadata:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "الجدول": item.table,
                            "العمود": item.column,
                            "التصنيف": "صالحة" if item.category == "valid_edge" else "مخالفة متعمدة",
                            "القيمة": str(item.value)[:120],
                            "السبب": item.description,
                            "النتيجة المتوقعة": item.expected_validation_outcome,
                            "القيد المستهدف": item.intended_constraint or "—",
                            "أعمدة القيد": ", ".join(item.intended_columns) or "—",
                        }
                        for item in result.edge_case_metadata
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.write("لم ينتج محرك الحواف حالات إضافية لهذا المخطط.")

    with st.expander("السجلات المخالفة — محفوظة منفصلة"):
        all_invalid = [
            {"الجدول": table, "رقم الحالة": index + 1, **{key: str(value) for key, value in row.items()}}
            for table, rows in result.invalid_records.items()
            for index, row in enumerate(rows)
        ]
        if all_invalid:
            st.dataframe(pd.DataFrame(all_invalid), width="stretch", hide_index=True)
        else:
            st.write("لا توجد اختبارات مخالفة.")

    with st.expander("نتائج SQLite التفصيلية"):
        st.dataframe(pd.DataFrame([item.model_dump() for item in validation.details]), width="stretch", hide_index=True)

    st.markdown("---")
    back_col, next_col = st.columns(2)
    with back_col:
        if st.button("العودة إلى إعدادات التوليد", key="results_to_generation"):
            st.session_state.workflow_page = "generation"
            st.rerun()
    with next_col:
        if st.button("متابعة إلى التصدير ←", type="primary", key="results_to_export"):
            st.session_state.workflow_page = "export"
            st.rerun()
