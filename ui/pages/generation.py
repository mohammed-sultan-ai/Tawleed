"""الصفحة الثالثة: إعداد التوليد وتشغيل المحرك المحلي."""
from __future__ import annotations

import streamlit as st

from application.services.generation_service import generate_data
from ui.common import render_page_heading
from ui.state import _can_generate


def render_generation_page() -> None:
    render_page_heading(
        "جهّز بيانات الاختبار",
        "حدد حجم البيانات ونوع الاختبارات. سيستخدم توليد المخطط المعتمد ومحركه المحلي لإنشاء السجلات والتحقق منها.",
        "المرحلة 3 · إعداد التوليد",
    )
    if not _can_generate():
        st.warning("المخطط غير جاهز أو تغير SQL بعد آخر تحليل.")
        if st.button("العودة إلى المراجعة", key="generation_back_to_review"):
            st.session_state.workflow_page = "review"
            st.rerun()
        return

    schema = st.session_state.schema
    table_names = list(schema.tables.keys()) if schema is not None else []
    st.markdown("#### ملخص المخطط المعتمد")
    m1, m2, m3 = st.columns(3)
    m1.metric("الجداول", len(table_names))
    m2.metric("الأعمدة", sum(len(table.columns) for table in schema.tables.values()))
    m3.metric("العلاقات", sum(len(table.foreign_keys) for table in schema.tables.values()))
    st.caption("الجداول: " + " · ".join(table_names))

    st.markdown("---")
    st.markdown("### إعدادات البيانات")
    records_col, edge_col = st.columns(2)
    with records_col:
        st.number_input(
            "عدد السجلات لكل جدول",
            min_value=1,
            max_value=100,
            step=1,
            key="records_per_table",
            on_change=_on_generation_settings_change,
            help="عدد السجلات الطبيعية المطلوبة لكل جدول (من 1 إلى 100 في هذه النسخة).",
        )
    with edge_col:
        st.toggle(
            "توليد حالات الحواف والمخالفات",
            key="edge_mode",
            on_change=_on_generation_settings_change,
            help="ينشئ قيماً غير معتادة لكنها صالحة، واختبارات مخالفة متعمدة للقيود المدعومة.",
        )

    st.markdown("### إعادة إنتاج النتائج")
    seed_col, seed_note = st.columns([1, 2])
    with seed_col:
        st.checkbox("استخدام بذرة ثابتة", key="use_seed", on_change=_on_generation_settings_change)
        st.number_input(
            "قيمة Seed",
            step=1,
            key="seed",
            on_change=_on_generation_settings_change,
            disabled=not st.session_state.use_seed,
        )
    with seed_note:
        st.markdown(
            "<div class='rf-info-strip'>استخدم قيمة ثابتة إذا أردت إعادة توليد التسلسل نفسه عند تكرار التجربة بالإعدادات والمخطط وإصدارات المكتبات نفسها.</div>",
            unsafe_allow_html=True,
        )

    with st.expander("خيارات متقدمة", expanded=False):
        st.toggle(
            "تطبيق قواعد العمل التي يدعمها المحرك",
            key="use_rules",
            on_change=_on_generation_settings_change,
            help="القواعد غير المدعومة ستظهر كتحذيرات، ولن يدّعي التطبيق تطبيقها.",
        )
        st.caption("اللغة المحلية للقيم المولدة: en_US في هذا الإصدار.")
        if st.session_state.schema_origin == "ai" and st.session_state.ai_compilation:
            unsupported = st.session_state.ai_compilation.unsupported_rules
            if unsupported:
                st.warning("قواعد مستخرجة غير مدعومة آلياً:")
                for item in unsupported:
                    st.write(f"• {item}")

    if st.session_state.generation_error:
        st.error(st.session_state.generation_error)

    generate_col, back_col = st.columns([2, 1])
    with generate_col:
        generate_clicked = st.button("توليد البيانات والتحقق", type="primary", width="stretch", key="run_generation")
    with back_col:
        if st.button("العودة إلى المراجعة", width="stretch", key="generation_to_review"):
            st.session_state.workflow_page = "review"
            st.rerun()

    if generate_clicked:
        st.session_state.generation_error = None
        with st.spinner("يولّد السجلات محلياً ويختبرها في SQLite..."):
            try:
                if st.session_state.schema_origin == "ai":
                    declared_rules = st.session_state.ai_generation_rules
                    compilation = st.session_state.ai_compilation
                    rules_available = bool(declared_rules) or bool(
                        compilation and (compilation.applied_rules or compilation.unsupported_rules)
                    )
                else:
                    declared_rules = {}
                    rules_available = False

                generation_rules = declared_rules
                outcome = generate_data(
                    ddl=st.session_state.ddl,
                    records_per_table=int(st.session_state.records_per_table),
                    edge_case_mode=bool(st.session_state.edge_mode),
                    seed=int(st.session_state.seed) if st.session_state.use_seed else None,
                    use_seed=bool(st.session_state.use_seed),
                    business_rules=generation_rules,
                    use_business_rules=bool(st.session_state.use_rules),
                    business_rules_available=rules_available,
                )
                st.session_state.generation_result = outcome.result
                st.session_state.validation = outcome.validation
                st.session_state.active_generation_rules = generation_rules if st.session_state.use_rules else {}
                st.session_state.business_rules_available = outcome.business_rules_available
                st.session_state.business_rules_enabled = outcome.business_rules_enabled
                st.session_state.business_rule_issues = outcome.business_rule_issues
                st.session_state.workflow_page = "results"
                st.rerun()
            except Exception as exc:
                st.session_state.generation_error = f"فشل التوليد: {exc}"
                st.error(st.session_state.generation_error)
                with st.expander("تفاصيل تقنية"):
                    st.exception(exc)
