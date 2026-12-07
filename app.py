"""توليد — نقطة تشغيل واجهة مساحة العمل متعددة الصفحات."""
from __future__ import annotations

import streamlit as st

from ui.common import render_navigation, render_topbar
from ui.pages import (
    render_export_page,
    render_generation_page,
    render_results_page,
    render_review_page,
    render_source_page,
)
from ui.state import initialize_session_state
from ui.theme import apply_theme


st.set_page_config(
    page_title="توليد | مساحة العمل",
    page_icon="🔗",
    layout="wide",
    initial_sidebar_state="collapsed",
)

initialize_session_state()
apply_theme()
render_topbar()
render_navigation()

page = st.session_state.workflow_page
page_renderers = {
    "source": render_source_page,
    "review": render_review_page,
    "generation": render_generation_page,
    "results": render_results_page,
    "export": render_export_page,
}

renderer = page_renderers.get(page)
if renderer is None:
    st.session_state.workflow_page = "source"
    st.rerun()
else:
    renderer()
