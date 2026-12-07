"""الصفحة الثانية: مراجعة المخطط والتحليل واعتماده."""
from __future__ import annotations

import html
import json

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from ai.analysis_models import SystemAnalysis
from ai.schema_compiler import (
    CompilationResult,
    compile_analysis,
    validate_generation_rules_compatible,
)
from core.schema_parser import parse_schema
from ui.state import (
    INPUT_MODE_AI,
    INPUT_MODE_COMBINED,
    _ai_analysis_is_current,
    _can_generate,
    _clear_generation_outputs,
    _current_ai_text,
    _on_ai_clarifications_input_change,
    _on_sql_input_change,
    _parse_current_sql,
    _run_ai_analysis,
    _run_source_analysis,
    _schema_matches_ddl,
)


_SOURCE_LABELS = {
    "explicit": "مذكور في الوصف",
    "inferred": "استنتاج يحتاج مراجعة",
}
_CARDINALITY_LABELS = {
    "one_to_one": "واحد إلى واحد",
    "one_to_many": "واحد إلى متعدد",
    "many_to_one": "متعدد إلى واحد",
    "many_to_many": "متعدد إلى متعدد",
}


def _esc(value: object) -> str:
    """Escape dynamic values before placing them in HTML fragments."""
    return html.escape(str(value or ""), quote=True)


def _render_review_heading(title: str, description: str, source_label: str) -> None:
    st.markdown(
        f"""
        <section class="tw-review-hero">
          <div class="tw-review-hero-main">
            <div class="tw-review-eyebrow">مراجعة المخطط</div>
            <h1>{_esc(title)}</h1>
            <p>{_esc(description)}</p>
          </div>
          <div class="tw-review-source-pill">{_esc(source_label)}</div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_section_heading(title: str, description: str | None = None, count: int | None = None) -> None:
    count_html = (
        f'<span class="tw-review-count">{int(count)}</span>' if count is not None else ""
    )
    description_html = f"<p>{_esc(description)}</p>" if description else ""
    st.markdown(
        f"""
        <div class="tw-review-section-heading">
          <div><h2>{_esc(title)}</h2>{description_html}</div>
          {count_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_metrics(schema=None, analysis=None) -> None:
    if analysis is not None:
        table_count = len(analysis.tables)
        column_count = sum(len(table.columns) for table in analysis.tables)
        relationship_count = len(analysis.relationships)
        rule_count = len(analysis.business_rules)
        fourth_label = "قواعد العمل"
    else:
        tables = list(schema.tables.values()) if schema is not None else []
        table_count = len(tables)
        column_count = sum(len(table.columns) for table in tables)
        relationship_count = sum(len(table.foreign_keys) for table in tables)
        rule_count = sum(
            (1 if table.primary_key else 0)
            + len(table.foreign_keys)
            + len(table.check_constraints)
            + len(table.unique_constraints)
            + sum(1 for column in table.columns if not column.nullable)
            for table in tables
        )
        fourth_label = "قيود ظاهرة"

    metrics = [
        ("الجداول", table_count),
        ("الأعمدة", column_count),
        ("العلاقات", relationship_count),
        (fourth_label, rule_count),
    ]
    columns = st.columns(4, gap="small")
    for column, (label, value) in zip(columns, metrics):
        with column:
            st.markdown(
                f"""
                <div class="tw-review-metric">
                  <span>{_esc(label)}</span>
                  <strong>{int(value)}</strong>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_source_badge(source: str) -> None:
    label = _SOURCE_LABELS.get(source, "المصدر غير محدد")
    css_class = "is-explicit" if source == "explicit" else "is-inferred"
    st.markdown(
        f'<span class="tw-review-source-badge {css_class}">{_esc(label)}</span>',
        unsafe_allow_html=True,
    )


def _render_ai_tables(analysis) -> None:
    _render_section_heading(
        "الجداول والأعمدة",
        "راجع أسماء الحقول وأنواعها والقيود المستخرجة لكل جدول.",
        len(analysis.tables),
    )
    if not analysis.tables:
        st.info("لم يستخرج التحليل جداول حتى الآن.")
        return

    for index, table in enumerate(analysis.tables):
        title = f"{table.display_name_ar}  ·  {table.name}"
        with st.expander(title, expanded=(index == 0)):
            top_left, top_right = st.columns([3, 1])
            with top_left:
                st.caption(table.purpose_ar)
            with top_right:
                _render_source_badge(table.source)
            if table.is_join_table:
                st.caption("جدول ربط بين أكثر من كيان.")

            rows = []
            for column in table.columns:
                rows.append(
                    {
                        "العمود": column.display_name_ar,
                        "المعرف": column.name,
                        "النوع": column.sql_type,
                        "المفتاح": "أساسي" if column.primary_key else (
                            "خارجي" if column.foreign_key_table else "—"
                        ),
                        "يسمح بـ NULL": "نعم" if column.nullable else "لا",
                        "فريد": "نعم" if column.unique else "لا",
                        "المرجع": (
                            f"{column.foreign_key_table}.{column.foreign_key_column}"
                            if column.foreign_key_table else "—"
                        ),
                        "الوصف": column.description_ar,
                        "مصدر المعلومة": _SOURCE_LABELS.get(column.source, "غير محدد"),
                    }
                )
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def _render_ai_relationships(analysis) -> None:
    _render_section_heading(
        "العلاقات",
        "تأكد من اتجاه الربط ومن أن كل علاقة تمثل طريقة ارتباط السجلات فعلياً.",
        len(analysis.relationships),
    )
    if not analysis.relationships:
        st.info("لم يستخرج النموذج علاقات مؤكدة. إذا كانت الجداول مرتبطة، أضف ذلك في الوصف أو التوضيحات.")
        return

    for relation in analysis.relationships:
        source_name = f"{relation.source_table}.{relation.source_column}"
        target_name = f"{relation.target_table}.{relation.target_column}"
        cardinality = _CARDINALITY_LABELS.get(relation.cardinality, relation.cardinality)
        with st.container(border=True):
            left, center, right = st.columns([4, 1, 4], vertical_alignment="center")
            with left:
                st.markdown(f"`{source_name}`")
            with center:
                st.markdown(
                    f'<div class="tw-review-relation-arrow">←</div>',
                    unsafe_allow_html=True,
                )
            with right:
                st.markdown(f"`{target_name}`")
            detail_col, source_col = st.columns([4, 1])
            with detail_col:
                st.caption(f"{cardinality} · {relation.description_ar}")
            with source_col:
                _render_source_badge(relation.source)


def _render_business_rules(analysis) -> None:
    _render_section_heading(
        "قواعد العمل",
        "هذه القواعد مستخرجة من الوصف. سيُطبق المحرك القواعد التي يدعمها فقط بعد اعتمادها.",
        len(analysis.business_rules),
    )
    if not analysis.business_rules:
        st.info("لم يحدد الوصف قواعد عمل إضافية. هذا لا يعني وجود خطأ؛ يمكنك إضافة الشروط المعروفة في صفحة مصدر المخطط.")
        return

    for rule in analysis.business_rules:
        with st.container(border=True):
            top_left, top_right = st.columns([4, 1])
            with top_left:
                st.markdown(f"**{rule.description_ar}**")
            with top_right:
                _render_source_badge(rule.source)
            meta = []
            if rule.table:
                meta.append(f"الجدول: `{rule.table}`")
            if rule.column:
                meta.append(f"العمود: `{rule.column}`")
            if rule.related_table:
                meta.append(f"الجدول المرتبط: `{rule.related_table}`")
            if rule.related_column:
                meta.append(f"العمود المرتبط: `{rule.related_column}`")
            if rule.via_fk:
                meta.append(f"مفتاح الربط: `{rule.via_fk}`")
            if rule.limit is not None:
                meta.append(f"الحد: `{rule.limit}`")
            if rule.expression:
                meta.append(f"التعبير: `{rule.expression}`")
            st.caption("  ·  ".join(meta) if meta else f"نوع القاعدة: {rule.rule_type}")


def _render_edge_cases(analysis) -> None:
    valid_cases = [item for item in analysis.edge_cases if item.is_valid]
    invalid_cases = [item for item in analysis.edge_cases if not item.is_valid]
    _render_section_heading(
        "حالات الاختبار المقترحة",
        "اقتراحات لمراجعتها. لا يعني ظهور الحالة هنا أنها نُفذت بالفعل.",
        len(analysis.edge_cases),
    )
    valid_tab, invalid_tab = st.tabs(
        [f"حالات غير معتادة صالحة ({len(valid_cases)})", f"مخالفات مقصودة ({len(invalid_cases)})"]
    )
    with valid_tab:
        if valid_cases:
            for item in valid_cases:
                with st.container(border=True):
                    st.markdown(f"**{item.description_ar}**")
                    st.caption(f"التصنيف: {item.category} · السلوك المتوقع: {item.expected_behavior_ar}")
        else:
            st.info("لم يقترح النموذج حالات حواف صالحة.")
    with invalid_tab:
        if invalid_cases:
            for item in invalid_cases:
                with st.container(border=True):
                    st.markdown(f"**{item.description_ar}**")
                    st.caption(f"التصنيف: {item.category} · السلوك المتوقع: {item.expected_behavior_ar}")
        else:
            st.info("لم يقترح النموذج مخالفات متعمدة.")
    st.caption(
        "المحرك ينشئ وينفذ الحالات التي يمكن تمثيلها بالقيود المدعومة. أما بقية الاقتراحات فتظل خطة اختبار للمراجعة."
    )


def _render_ai_analysis_review(*, show_approval: bool = True) -> None:
    analysis = st.session_state.ai_analysis
    current = _ai_analysis_is_current()
    if analysis is None:
        with st.container(border=True):
            st.info("لا يوجد تحليل لعرضه بعد. ارجع إلى مصدر المخطط وشغّل التحليل أولاً.")
            if st.button("العودة إلى مصدر المخطط", key="review_back_to_source_empty"):
                st.session_state.workflow_page = "source"
                st.rerun()
        return

    if analysis.clarification_required:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-question"><b>يلزم توضيح بعض المتطلبات قبل اعتماد المخطط</b>'
            '<span>أجب عن الأسئلة التالية ثم أعد التحليل حتى لا تُبنى الجداول على افتراضات غير محسومة.</span></div>',
            unsafe_allow_html=True,
        )
        for index, question in enumerate(analysis.clarifying_questions, start=1):
            with st.container(border=True):
                st.markdown(f"**السؤال {index}**")
                st.write(question)
        if not current:
            st.warning("تغير الوصف أو الإجابات منذ آخر تحليل. أعد التحليل باستخدام النص الحالي.")
        if "ai_clarifications_input" not in st.session_state:
            st.session_state.ai_clarifications_input = st.session_state.ai_clarifications
        st.text_area(
            "إجاباتك عن الأسئلة",
            key="ai_clarifications_input",
            on_change=_on_ai_clarifications_input_change,
            height=145,
            placeholder="اكتب إجاباتك أو القرارات التي تريد اعتمادها هنا.",
        )
        if st.button("إعادة التحليل بعد التوضيح", type="primary", key="reanalyze_after_clarification"):
            rerun_analysis = _run_source_analysis if st.session_state.input_mode == INPUT_MODE_COMBINED else _run_ai_analysis
            if rerun_analysis():
                st.rerun()
        return

    if not current:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-warning"><b>التحليل لا يطابق المدخلات الحالية</b>'
            '<span>تم تعديل الوصف أو التوضيحات بعد آخر تحليل. النتيجة الحالية للقراءة فقط؛ أعد التحليل قبل الاعتماد.</span></div>',
            unsafe_allow_html=True,
        )
        if st.button("العودة إلى مصدر المخطط لتحديث التحليل", key="review_back_to_source_stale"):
            st.session_state.workflow_page = "source"
            st.rerun()
        return

    with st.container(border=True):
        st.markdown('<div class="tw-review-summary-kicker">ملخص التحليل</div>', unsafe_allow_html=True)
        st.markdown(f"### {_esc(analysis.system_name)}")
        st.write(analysis.summary_ar)
        st.markdown('<span class="tw-review-status-chip is-current">التحليل مطابق للوصف الحالي</span>', unsafe_allow_html=True)

    _render_metrics(analysis=analysis)

    if analysis.assumptions:
        with st.expander(f"افتراضات استخدمها النموذج ({len(analysis.assumptions)})", expanded=True):
            st.caption("هذه نقاط لم يذكرها الوصف نصاً. راجعها قبل الاعتماد.")
            for item in analysis.assumptions:
                st.markdown(f"- {item}")

    _render_ai_tables(analysis)
    _render_ai_relationships(analysis)
    _render_business_rules(analysis)
    _render_edge_cases(analysis)

    with st.expander("تحرير التحليل المنظم يدوياً", expanded=False):
        st.caption("للمراجعة المتقدمة فقط. لن تُطبق التعديلات قبل اجتياز التحقق البنيوي والدلالي.")
        st.text_area("تحليل JSON", key="ai_edit_json", height=360, disabled=not current)
        if st.button("التحقق من التعديلات وتطبيقها", key="apply_ai_analysis_edits", disabled=not current):
            try:
                payload = json.loads(st.session_state.ai_edit_json)
                revised = SystemAnalysis.model_validate(payload)
                st.session_state.ai_analysis = revised
                st.session_state.ai_source_text = _current_ai_text()
                st.session_state.ai_review_checked = False
                st.session_state.ai_approved = False
                st.session_state.ai_compilation = None
                st.session_state.ai_generation_rules = {}
                st.session_state.schema = None
                st.session_state.combined_schema_approved = False
                st.session_state.combined_review_checked = False
                st.session_state.combined_continue_without_rules = False
                _clear_generation_outputs()
                st.success("اجتازت التعديلات التحقق. راجع التحليل المحدّث ثم اعتمده.")
                st.rerun()
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                st.error(f"لم تُطبق التعديلات لأن التحليل غير صالح: {exc}")

    if not show_approval:
        return

    if st.session_state.ai_approved:
        if _schema_matches_ddl():
            st.markdown(
                '<div class="tw-review-alert tw-review-alert-success"><b>تم اعتماد التحليل وإنشاء مخطط SQL</b>'
                '<span>يمكنك مراجعة SQL أدناه، ثم الانتقال إلى إعداد التوليد.</span></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="tw-review-alert tw-review-alert-warning"><b>تم اعتماد التحليل، لكن SQL يحتاج إلى إعادة التحليل</b>'
                '<span>تم تعديل نص SQL بعد إنشائه. أعد تحليله من قسم مخطط SQL قبل الانتقال إلى التوليد.</span></div>',
                unsafe_allow_html=True,
            )
        return

    st.markdown('<div class="tw-review-approval-heading"><h3>اعتماد التحليل</h3><p>لن يتحول التحليل إلى مخطط قابل للتوليد إلا بعد مراجعتك وموافقتك.</p></div>', unsafe_allow_html=True)
    reviewed = st.checkbox(
        "راجعت الجداول والعلاقات وقواعد العمل، وأوافق على تحويلها إلى مخطط قابل للتوليد.",
        key="ai_review_checked",
        disabled=not current,
    )
    if st.button(
        "اعتماد التحليل وإنشاء مخطط SQL",
        type="primary",
        disabled=not (reviewed and current),
        width="stretch",
        key="approve_ai_analysis",
    ):
        try:
            compilation: CompilationResult = compile_analysis(analysis)
            parsed_schema = parse_schema(compilation.sql)
            if not parsed_schema.tables:
                raise ValueError("لم يتمكن محلل SQL الحالي من قراءة المخطط الناتج.")
            if parsed_schema.unsupported_features:
                details = "؛ ".join(parsed_schema.unsupported_features)
                raise ValueError(f"المخطط الناتج يحتوي على ميزات SQL غير مدعومة: {details}")
            st.session_state.ddl = compilation.sql
            st.session_state.ddl_input = compilation.sql
            st.session_state.schema = parsed_schema
            st.session_state.schema_origin = "ai"
            st.session_state.ai_generation_rules = compilation.generation_rules
            st.session_state.ai_compilation = compilation
            st.session_state.ai_approved = True
            _clear_generation_outputs()
            st.rerun()
        except Exception as exc:
            st.error(f"تعذر تحويل التحليل إلى مخطط قابل للتوليد: {exc}")


def _compare_description_with_sql(analysis, schema) -> dict[str, object]:
    """Compare AI-described entities with the user-supplied SQL schema."""
    described_tables = {table.name.lower(): table for table in analysis.tables}
    sql_tables = {name.lower(): table for name, table in schema.tables.items()}

    missing_tables = sorted(set(described_tables) - set(sql_tables))
    extra_tables = sorted(set(sql_tables) - set(described_tables))
    missing_columns: list[tuple[str, str]] = []
    extra_columns: list[tuple[str, str]] = []

    for table_name in sorted(set(described_tables) & set(sql_tables)):
        described_columns = {column.name.lower() for column in described_tables[table_name].columns}
        sql_columns = {column.name.lower() for column in sql_tables[table_name].columns}
        missing_columns.extend((table_name, name) for name in sorted(described_columns - sql_columns))
        extra_columns.extend((table_name, name) for name in sorted(sql_columns - described_columns))

    expected_relationships = {
        (
            item.source_table.lower(), item.source_column.lower(),
            item.target_table.lower(), item.target_column.lower(),
        )
        for item in analysis.relationships
    }
    actual_relationships = set()
    for table in schema.tables.values():
        for foreign_key in table.foreign_keys:
            if foreign_key.referenced_column:
                actual_relationships.add((
                    table.name.lower(), foreign_key.column.lower(),
                    foreign_key.referenced_table.lower(), foreign_key.referenced_column.lower(),
                ))

    return {
        "missing_tables": missing_tables,
        "extra_tables": extra_tables,
        "missing_columns": missing_columns,
        "extra_columns": extra_columns,
        "missing_relationships": sorted(expected_relationships - actual_relationships),
        "extra_relationships": sorted(actual_relationships - expected_relationships),
    }


def _render_difference_group(title: str, rows: list, columns: list[str]) -> None:
    if not rows:
        return
    with st.expander(f"{title} ({len(rows)})", expanded=True):
        if rows and isinstance(rows[0], tuple):
            st.dataframe(pd.DataFrame(rows, columns=columns), width="stretch", hide_index=True)
        else:
            for value in rows:
                st.markdown(f"- `{value}`")


def _render_combined_comparison(analysis, schema) -> None:
    differences = _compare_description_with_sql(analysis, schema)
    difference_count = sum(len(value) for value in differences.values())

    _render_section_heading(
        "مقارنة الوصف مع SQL",
        "مقارنة بنيوية لأسماء الجداول والأعمدة والعلاقات. الاختلاف لا يعني بالضرورة وجود خطأ؛ قد يكون مقصوداً.",
    )
    m1, m2, m3 = st.columns(3)
    m1.metric("جداول في الوصف", len(analysis.tables))
    m2.metric("جداول في SQL", len(schema.tables))
    m3.metric("اختلافات للمراجعة", difference_count)

    if not difference_count:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-success"><b>تطابق بنيوي</b>'
            '<span>لم تظهر اختلافات في الجداول والأعمدة والعلاقات التي تقارنها هذه المراجعة.</span></div>',
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        '<div class="tw-review-alert tw-review-alert-warning"><b>توجد اختلافات بين الوصف والمخطط</b>'
        '<span>راجع البنود التالية وحدد ما إذا كان الاختلاف مقصوداً أو يحتاج إلى تعديل.</span></div>',
        unsafe_allow_html=True,
    )
    _render_difference_group("جداول وردت في الوصف ولم تظهر في SQL", differences["missing_tables"], ["الجدول"])
    _render_difference_group("جداول في SQL لم يذكرها الوصف", differences["extra_tables"], ["الجدول"])
    _render_difference_group("أعمدة وردت في الوصف ولم تظهر في SQL", differences["missing_columns"], ["الجدول", "العمود"])
    _render_difference_group("أعمدة في SQL لم يذكرها الوصف", differences["extra_columns"], ["الجدول", "العمود"])
    _render_difference_group(
        "علاقات وردت في الوصف ولم تظهر كمفاتيح خارجية في SQL",
        differences["missing_relationships"],
        ["جدول المصدر", "عمود المصدر", "الجدول المرجعي", "العمود المرجعي"],
    )
    _render_difference_group(
        "مفاتيح خارجية في SQL لم يذكرها الوصف",
        differences["extra_relationships"],
        ["جدول المصدر", "عمود المصدر", "الجدول المرجعي", "العمود المرجعي"],
    )


def _render_schema_details(schema) -> None:
    """Display the parsed SQL schema in a readable, review-focused layout."""
    _render_metrics(schema=schema)
    if schema.unsupported_features:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-warning"><b>توجد ميزات SQL غير مدعومة</b>'
            '<span>لن تُعامل هذه الميزات على أنها نُفذت أو تم التحقق منها.</span></div>',
            unsafe_allow_html=True,
        )
        for feature in schema.unsupported_features:
            st.write(f"• {feature}")
    if schema.parse_warnings:
        with st.expander(f"ملاحظات محلل SQL ({len(schema.parse_warnings)})", expanded=True):
            for warning in schema.parse_warnings:
                st.write(f"• {warning}")

    _render_section_heading(
        "الجداول والأعمدة",
        "هذه التفاصيل مستخرجة من تعريف SQL الذي قدمته.",
        len(schema.tables),
    )
    for index, (table_name, table) in enumerate(schema.tables.items()):
        with st.expander(f"{table_name}  ·  {len(table.columns)} أعمدة", expanded=(index == 0)):
            rows = []
            for column in table.columns:
                foreign_key = column.foreign_key
                rows.append(
                    {
                        "العمود": column.name,
                        "النوع": column.sql_type,
                        "يسمح بـ NULL": "نعم" if column.nullable else "لا",
                        "مفتاح أساسي": "نعم" if column.is_primary_key else "لا",
                        "مفتاح خارجي": (
                            f"{foreign_key.referenced_table}.{foreign_key.referenced_column}"
                            if foreign_key else "—"
                        ),
                        "UNIQUE": "نعم" if column.unique else "لا",
                        "القيمة الافتراضية": column.default or "—",
                        "CHECK": "؛ ".join(column.check_expressions) or "—",
                    }
                )
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if table.primary_key and len(table.primary_key.columns) > 1:
                st.caption("مفتاح أساسي مركب: " + "، ".join(table.primary_key.columns))
            if table.unique_constraints:
                st.caption(
                    "قيود UNIQUE: "
                    + "؛ ".join(", ".join(item.columns) for item in table.unique_constraints)
                )
            if table.check_constraints:
                st.markdown("**قيود CHECK**")
                for item in table.check_constraints:
                    st.code(item.expression, language="sql")

    relationships = [
        (table.name, foreign_key.column, foreign_key.referenced_table, foreign_key.referenced_column)
        for table in schema.tables.values()
        for foreign_key in table.foreign_keys
    ]
    _render_section_heading("العلاقات المكتشفة", "المفاتيح الخارجية كما استخرجها محلل SQL.", len(relationships))
    if relationships:
        for source_table, source_column, target_table, target_column in relationships:
            with st.container(border=True):
                left, arrow, right = st.columns([4, 1, 4], vertical_alignment="center")
                with left:
                    st.markdown(f"`{source_table}.{source_column}`")
                with arrow:
                    st.markdown('<div class="tw-review-relation-arrow">←</div>', unsafe_allow_html=True)
                with right:
                    st.markdown(f"`{target_table}.{target_column}`")
    else:
        st.info("لا توجد مفاتيح خارجية في المخطط الحالي.")


def _render_combined_review() -> None:
    """Review an AI requirements analysis alongside the actual SQL schema."""
    analysis = st.session_state.ai_analysis
    current = _ai_analysis_is_current()
    if analysis is None:
        st.warning("لم يتم العثور على تحليل للوصف. ارجع إلى مصدر المخطط وأعد التحليل.")
        return

    _render_ai_analysis_review(show_approval=False)
    if not current or analysis.clarification_required:
        return

    schema = st.session_state.schema
    if schema is None or not _schema_matches_ddl():
        st.warning("مخطط SQL غير محلل أو تغير منذ آخر تحليل. أعد تحليل SQL قبل اعتماده.")
        if st.button("إعادة تحليل SQL الحالي", key="combined_reparse_sql_stale"):
            if _parse_current_sql():
                st.rerun()
        return

    st.markdown('<div class="tw-review-divider"></div>', unsafe_allow_html=True)
    _render_section_heading("مخطط SQL المقدم", "المخطط الذي سيُستخدم فعلياً في التوليد.")
    _render_schema_details(schema)
    _render_combined_comparison(analysis, schema)

    with st.expander("عرض أو تعديل SQL المقدم", expanded=False):
        st.caption("سيبقى SQL الذي قدمته هو مصدر المخطط المستخدم في التوليد. لا يستبدله تحليل الذكاء الاصطناعي تلقائياً.")
        if "ddl_input" not in st.session_state:
            st.session_state.ddl_input = st.session_state.ddl
        st.text_area("مخطط SQL", key="ddl_input", on_change=_on_sql_input_change, height=300)
        if not _schema_matches_ddl():
            st.warning("تم تعديل SQL. أعد تحليله ثم راجع المقارنة مرة أخرى.")
            if st.button("إعادة تحليل SQL بعد التعديل", key="combined_reparse_sql_edited"):
                if _parse_current_sql():
                    st.rerun()

    if not _schema_matches_ddl():
        return

    _render_section_heading("اعتماد المخطط", "سيُستخدم SQL الذي قدمته. لن تُطبق قواعد العمل غير المتوافقة تلقائياً.")
    compilation = None
    compatibility_errors: list[str] = []
    try:
        compilation = compile_analysis(analysis)
        compatibility_errors = validate_generation_rules_compatible(schema, compilation.generation_rules)
    except Exception as exc:
        st.warning(f"تعذر تجهيز قواعد العمل المستخرجة للاستخدام مع SQL الحالي: {exc}")
        compatibility_errors = [str(exc)]

    continue_without_rules = False
    if compatibility_errors:
        st.warning("لن تُطبق قواعد العمل المستخرجة لأنها غير متوافقة مع SQL الحالي:")
        for error in compatibility_errors:
            st.write(f"• {error}")
        continue_without_rules = st.checkbox(
            "أوافق على متابعة التوليد باستخدام قيود SQL فقط، دون قواعد العمل غير المتوافقة.",
            key="combined_continue_without_rules",
        )

    reviewed = st.checkbox(
        "راجعت مقارنة الوصف مع SQL، وأؤكد أن هذا هو المخطط الذي أريد استخدامه.",
        key="combined_review_checked",
    )
    if st.button(
        "اعتماد SQL الحالي والمتابعة إلى التوليد",
        type="primary",
        width="stretch",
        disabled=not reviewed or (bool(compatibility_errors) and not continue_without_rules),
        key="approve_combined_schema",
    ):
        if compilation is not None and not compatibility_errors:
            st.session_state.ai_compilation = compilation
            st.session_state.ai_generation_rules = compilation.generation_rules
        else:
            st.session_state.ai_compilation = None
            st.session_state.ai_generation_rules = {}
        st.session_state.ai_approved = True
        st.session_state.ai_review_checked = True
        st.session_state.combined_schema_approved = True
        st.session_state.combined_rule_compatibility_errors = compatibility_errors
        st.session_state.schema_origin = "ai"
        st.session_state.workflow_page = "generation"
        st.rerun()


def _render_ai_sql_output() -> None:
    compilation = st.session_state.ai_compilation
    if not compilation:
        return

    _render_section_heading("مخطط SQL الناتج", "تم إنشاء SQL من التحليل المعتمد. يمكنك مراجعته قبل التوليد.")
    st.code(st.session_state.ddl, language="sql", line_numbers=True)
    with st.expander("تعديل مخطط SQL", expanded=False):
        st.caption("إذا عدلت SQL، أعد تحليله قبل الانتقال إلى إعداد التوليد.")
        if "ddl_input" not in st.session_state:
            st.session_state.ddl_input = st.session_state.ddl
        st.text_area("محرر SQL DDL", key="ddl_input", on_change=_on_sql_input_change, height=280)
        if compilation.applied_rules:
            st.caption(f"قواعد أُعدت للتطبيق بواسطة المحرك: {len(compilation.applied_rules)}")
        if compilation.unsupported_rules:
            st.warning("توجد قواعد مستخرجة لم يطبقها محرك التوليد آلياً:")
            for item in compilation.unsupported_rules:
                st.write(f"• {item}")
        for warning in compilation.warnings:
            st.caption(f"ملاحظة: {warning}")
        if not _schema_matches_ddl():
            st.warning("تغير محتوى SQL بعد آخر تحليل. أعد تحليله قبل الانتقال إلى التوليد.")
            if st.button("إعادة تحليل SQL", key="reparse_approved_ai_sql"):
                if _parse_current_sql(from_ai=True):
                    st.success("تم تحليل SQL المعدل بنجاح.")
                    st.rerun()


def _render_sql_only_review() -> None:
    schema = st.session_state.schema
    if schema is None:
        st.warning("لم يتم تحليل SQL بعد. ارجع إلى مصدر المخطط وأعد التحليل.")
        return

    st.markdown(
        '<div class="tw-review-alert tw-review-alert-info"><b>مراجعة بنيوية للمخطط</b>'
        '<span>تم استخراج الجداول والأعمدة والقيود من SQL. لا يتطلب هذا المسار اتصالاً بمزود ذكاء اصطناعي.</span></div>',
        unsafe_allow_html=True,
    )
    _render_schema_details(schema)
    with st.expander("عرض أو تعديل SQL", expanded=False):
        st.caption("يمكنك تعديل تعريفات الجداول هنا. سيُطلب منك إعادة التحليل بعد أي تغيير.")
        if "ddl_input" not in st.session_state:
            st.session_state.ddl_input = st.session_state.ddl
        st.text_area("محرر SQL DDL", key="ddl_input", on_change=_on_sql_input_change, height=330)
        if not _schema_matches_ddl():
            st.warning("تم تعديل SQL ولم تعد التفاصيل المعروضة تمثل النص الحالي.")
            if st.button("إعادة تحليل SQL بعد التعديل", key="reparse_standard_sql"):
                if _parse_current_sql():
                    st.success("تم تحليل المخطط المعدل بنجاح.")
                    st.rerun()


def render_review_page() -> None:
    mode = st.session_state.input_mode
    if mode == INPUT_MODE_COMBINED:
        _render_review_heading(
            "قارن المتطلبات بالمخطط الحالي",
            "راجع ما وصفته، ثم قارنه بالجداول والعلاقات الموجودة في SQL. أي اختلاف يظهر للمراجعة ولا يُعد خطأً تلقائياً.",
            "وصف عربي + SQL",
        )
        _render_combined_review()
    elif mode == INPUT_MODE_AI:
        _render_review_heading(
            "راجع التحليل المقترح",
            "تأكد من أن الجداول والأعمدة والعلاقات وقواعد العمل تمثل النظام الذي وصفته قبل إنشاء SQL.",
            "تحليل وصف النظام",
        )
        _render_ai_analysis_review()
        if st.session_state.ai_approved and _ai_analysis_is_current() and st.session_state.ai_compilation:
            _render_ai_sql_output()
    else:
        _render_review_heading(
            "راجع مخطط SQL",
            "افحص الجداول والأعمدة والمفاتيح والقيود التي استخرجها المحلل من SQL قبل بدء التوليد.",
            "مخطط SQL",
        )
        _render_sql_only_review()

    st.markdown('<div class="tw-review-footer"></div>', unsafe_allow_html=True)
    ready = _can_generate()
    if ready:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-success"><b>المخطط جاهز للتوليد</b>'
            '<span>تم استيفاء متطلبات الاعتماد. يمكنك الانتقال إلى إعداد البيانات.</span></div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="tw-review-alert tw-review-alert-info"><b>لم يكتمل اعتماد المخطط بعد</b>'
            '<span>راجع الملاحظات أعلاه، وأكمل التحليل أو أعد تحليل SQL بعد تعديله قبل المتابعة.</span></div>',
            unsafe_allow_html=True,
        )

    back_col, next_col = st.columns([1, 1], gap="medium")
    with back_col:
        if st.button("العودة إلى مصدر المخطط", key="review_to_source", width="stretch"):
            st.session_state.workflow_page = "source"
            st.rerun()
    with next_col:
        if st.button(
            "متابعة إلى إعداد التوليد ←",
            type="primary",
            disabled=not ready,
            key="review_to_generation",
            width="stretch",
        ):
            st.session_state.workflow_page = "generation"
            st.rerun()
