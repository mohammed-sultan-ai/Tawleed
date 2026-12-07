"""مكونات واجهة مشتركة تستخدمها صفحات مساحة عمل توليد."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.state import PAGES, _page_allowed
from utils.formatting import schema_summary_rows


def render_topbar() -> None:
    st.markdown(
        """
        <div class="rf-topbar">
          <div class="rf-brand">
            <div class="rf-logo">ت</div>
            <div>
              <div class="rf-brand-name">توليد</div>
              <div class="rf-brand-sub">مساحة عمل قواعد البيانات</div>
            </div>
          </div>
          <div class="rf-top-note">إعداد المخططات ومراجعة بيانات الاختبار</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_navigation() -> None:
    page_index = next((i for i, item in enumerate(PAGES) if item[0] == st.session_state.workflow_page), 0)
    st.caption("مراحل العمل")
    cols = st.columns(len(PAGES), gap="small")
    for index, (key, short_label, _full_label) in enumerate(PAGES):
        is_current = key == st.session_state.workflow_page
        # Any earlier stage remains reachable so the user can review or correct
        # previous inputs. Forward navigation still follows the normal guards.
        is_previous = index < page_index
        allowed = is_previous or _page_allowed(key)
        label = f"{index + 1} · {short_label}"
        if is_previous and _page_allowed(key):
            label = f"✓ {label}"
        elif is_previous:
            label = f"↶ {label}"
        with cols[index]:
            if st.button(
                label,
                key=f"nav_{key}",
                type="primary" if is_current else "secondary",
                disabled=(not allowed or is_current),
                width="stretch",
                help=("العودة إلى هذه المرحلة" if is_previous else None),
            ):
                st.session_state.workflow_page = key
                st.rerun()
    st.progress((page_index + 1) / len(PAGES), text=f"المرحلة {page_index + 1} من {len(PAGES)}")
    if page_index > 0:
        st.caption("يمكنك الرجوع إلى أي مرحلة سابقة لمراجعة المدخلات أو تعديلها. المراحل التالية تتاح بعد استيفاء متطلباتها.")


def render_page_heading(title: str, description: str, eyebrow: str) -> None:
    st.markdown(
        f"""
        <div class="rf-hero">
          <div class="rf-eyebrow">{eyebrow}</div>
          <div class="rf-hero-title">{title}</div>
          <div class="rf-hero-copy">{description}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_schema_summary(schema) -> None:
    rows = schema_summary_rows(schema)
    table_count = len(schema.tables)
    column_count = sum(len(table.columns) for table in schema.tables.values())
    relationship_count = sum(len(table.foreign_keys) for table in schema.tables.values())
    m1, m2, m3 = st.columns(3)
    m1.metric("الجداول", table_count)
    m2.metric("الأعمدة", column_count)
    m3.metric("العلاقات", relationship_count)
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    if schema.unsupported_features:
        st.warning("ميزات SQL غير مدعومة أو غير منفّذة:")
        for feature in schema.unsupported_features:
            st.write(f"• {feature}")
    if schema.parse_warnings:
        with st.expander("تحذيرات تحليل المخطط"):
            for warning in schema.parse_warnings:
                st.write(f"• {warning}")

    st.markdown("#### تفاصيل الجداول")
    for table_name, table in schema.tables.items():
        with st.expander(f"{table_name} · {len(table.columns)} أعمدة", expanded=False):
            rows = []
            for column in table.columns:
                fk = column.foreign_key
                rows.append(
                    {
                        "العمود": column.name,
                        "النوع": column.sql_type,
                        "NULL مسموح": "نعم" if column.nullable else "لا",
                        "مفتاح أساسي": "نعم" if column.is_primary_key else "لا",
                        "مفتاح خارجي": f"{fk.referenced_table}.{fk.referenced_column}" if fk else "—",
                        "UNIQUE": "نعم" if column.unique else "لا",
                        "افتراضي": column.default or "—",
                        "CHECK": " ; ".join(column.check_expressions) or "—",
                    }
                )
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if table.unique_constraints:
                st.caption(
                    "قيود UNIQUE مركّبة: "
                    + "، ".join(", ".join(unique.columns) for unique in table.unique_constraints)
                )

    relationships = [
        f"{table.name}.{fk.column} ← {fk.referenced_table}.{fk.referenced_column}"
        for table in schema.tables.values()
        for fk in table.foreign_keys
    ]
    with st.expander("العلاقات المكتشفة", expanded=True):
        if relationships:
            for relation in relationships:
                st.write(f"• {relation}")
        else:
            st.info("لا توجد علاقات خارجية في المخطط الحالي.")


