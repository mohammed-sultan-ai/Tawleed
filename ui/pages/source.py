"""الصفحة الأولى: مساحة موحدة لإدخال وصف النظام ومخطط SQL."""
from __future__ import annotations

import hashlib

import streamlit as st

from ai.ai_service import (
    AIProviderError,
    SUPPORTED_PROVIDERS,
    get_default_model,
    get_provider_models,
    normalize_provider,
    validate_provider,
)
from ui.state import (
    _on_ai_description_input_change,
    _on_model_change,
    _on_provider_change,
    _on_sql_change,
    _on_sql_input_change,
    _run_source_analysis,
)


def _load_uploaded_sql(uploaded_file) -> None:
    """Load a .sql file into the editor once per file content fingerprint."""
    if uploaded_file is None:
        return

    content = uploaded_file.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    if digest == st.session_state.get("loaded_schema_file_digest"):
        return

    try:
        try:
            sql_text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            sql_text = content.decode("cp1256")
    except UnicodeDecodeError:
        st.error("تعذّر قراءة الملف. احفظ ملف SQL بترميز UTF-8 ثم أعد رفعه.")
        return

    st.session_state.ddl = sql_text
    st.session_state.ddl_input = sql_text
    st.session_state.loaded_schema_file_digest = digest
    st.session_state.loaded_schema_file_name = uploaded_file.name
    _on_sql_change()
    st.rerun()


def _render_ai_settings(description_present: bool) -> bool:
    """Show AI configuration openly and report whether description analysis can run."""
    st.markdown(
        """
        <div class="tw-ai-settings-heading">
          <div>
            <div class="tw-ai-settings-kicker">إعدادات التحليل</div>
            <h3>الاتصال بالذكاء الاصطناعي</h3>
            <p>اختر مزود الخدمة والنموذج، ثم أدخل مفتاح API. هذه الإعدادات مطلوبة عند استخدام وصف النظام، ولا تلزم عند إدخال SQL فقط.</p>
          </div>
          <span class="tw-ai-required-badge">مطلوبة للوصف العربي</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    provider_col, model_col = st.columns(2, gap="large")
    with provider_col:
        st.selectbox(
            "مزود الذكاء الاصطناعي *",
            options=list(SUPPORTED_PROVIDERS.keys()),
            format_func=lambda value: SUPPORTED_PROVIDERS[value],
            key="ai_provider",
            on_change=_on_provider_change,
            help="اختر الخدمة التي سيُرسل إليها وصف النظام لتحليله.",
        )

    provider = normalize_provider(st.session_state.ai_provider)
    models = get_provider_models(provider)
    if not models:
        st.error("لم تُحمّل قائمة النماذج لهذا المزود. تحقق من إعدادات التطبيق.")
        return False

    if st.session_state.ai_model not in models:
        st.session_state.ai_model = st.session_state.get(
            "groq_model" if provider == "groq" else "gemini_model",
            get_default_model(provider),
        )
    if st.session_state.ai_model not in models:
        st.session_state.ai_model = get_default_model(provider)

    with model_col:
        st.selectbox(
            "النموذج *",
            options=list(models.keys()),
            format_func=lambda value: models[value],
            key="ai_model",
            on_change=_on_model_change,
            help="النموذج الذي سيحلل الوصف ويستخرج الجداول والعلاقات.",
        )

    key_field = "groq_api_key" if provider == "groq" else "gemini_api_key"
    env_name = "GROQ_API_KEY" if provider == "groq" else "GEMINI_API_KEY"
    api_key = st.text_input(
        "مفتاح API *",
        type="password",
        key=key_field,
        placeholder="أدخل مفتاح {} هنا".format(SUPPORTED_PROVIDERS[provider]),
        help="يمكن بدلاً من ذلك ضبط متغير البيئة {} قبل تشغيل التطبيق.".format(env_name),
    )
    has_key = bool(str(api_key or "").strip())
    model_is_valid = st.session_state.get("ai_model") in models
    configuration_ready = has_key and model_is_valid

    status_col, test_col = st.columns([1.6, 1], gap="medium")
    with status_col:
        if description_present and not has_key:
            st.error(
                "مفتاح API غير موجود. أدخل مفتاح {} للمتابعة، أو أزل وصف النظام إذا كنت تريد تحليل SQL فقط.".format(
                    SUPPORTED_PROVIDERS[provider]
                )
            )
        elif description_present and not model_is_valid:
            st.error("اختر نموذجاً صالحاً قبل بدء التحليل.")
        elif description_present and configuration_ready:
            st.success("إعدادات التحليل مكتملة. يمكنك اختبار الاتصال أو بدء التحليل.")
        elif not description_present:
            st.info("لن تحتاج إلى مفتاح API عند استخدام مخطط SQL فقط. تصبح الإعدادات أعلاه مطلوبة عند إضافة وصف عربي.")
        elif has_key:
            st.success("مفتاح API متوفر.")

    with test_col:
        if st.button(
            "اختبار الاتصال",
            key="test_ai_connection",
            width="stretch",
            disabled=not configuration_ready,
            help=None if configuration_ready else "أدخل مفتاح API صالحاً وحدد نموذجاً أولاً.",
        ):
            try:
                validate_provider(
                    provider,
                    api_key,
                    model=st.session_state.ai_model,
                )
                st.success("تم الاتصال بـ {} بنجاح.".format(SUPPORTED_PROVIDERS[provider]))
            except (AIProviderError, ValueError) as exc:
                st.error("تعذر اختبار الاتصال: {}".format(exc))

    st.caption("يُستخدم المفتاح لإرسال طلب التحليل إلى المزود المحدد، ولا يُضاف إلى ملفات التصدير.")
    return configuration_ready


def render_source_page() -> None:
    """Render the unified entry page for requirements, SQL, or both."""
    st.markdown(
        """
        <section class="tw-source-hero tw-source-hero-single">
          <div class="tw-source-hero-copy">
            <div class="tw-source-eyebrow">مصدر المخطط</div>
            <h1>أخبرنا عن نظامك أو أضف مخططه الحالي.</h1>
            <p>اكتب وصفاً عادياً لما تريد أن يفعله النظام، أو أضف تعريفات SQL الموجودة لديك. يمكنك تقديم الاثنين معاً حتى نقارن المتطلبات بالمخطط.</p>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="tw-source-section-head">
          <div>
            <div class="tw-source-section-kicker">معلومات قاعدة البيانات</div>
            <h2>ما المعلومات المتوفرة لديك؟</h2>
            <p>استخدم الوصف أو SQL أو كليهما. لا تحتاج إلى إعادة كتابة مخطط موجود إذا كان لديك بالفعل.</p>
          </div>
          <div class="tw-combine-note"><span class="tw-combine-mark">+</span> يمكن الجمع بين الوصف وSQL</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    description_col, sql_col = st.columns([1, 1], gap="large")

    with description_col:
        with st.container(border=True):
            st.markdown(
                """
                <div class="tw-input-heading">
                  <div class="tw-input-icon tw-input-icon-description">01</div>
                  <div class="tw-input-heading-copy">
                    <h3>وصف النظام ومتطلباته</h3>
                    <p>هذا النص سيقرأه نموذج الذكاء الاصطناعي لفهم النظام واقتراح مخطط قاعدة البيانات.</p>
                  </div>
                  <span class="tw-optional-label">اختياري</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if "ai_description_input" not in st.session_state:
                st.session_state.ai_description_input = st.session_state.ai_description
            st.text_area(
                "اكتب وصف النظام بلغة طبيعية",
                key="ai_description_input",
                on_change=_on_ai_description_input_change,
                height=235,
                placeholder=(
                    "مثال: أريد نظاماً لإدارة مكتبة. يحتوي على مؤلفين وكتب. "
                    "يمكن للمؤلف كتابة عدة كتب، ويرتبط كل كتاب بمؤلف واحد. "
                    "أريد حفظ اسم المؤلف وعنوان الكتاب وسنة النشر، وأن يكون عنوان الكتاب إلزامياً."
                ),
                label_visibility="collapsed",
            )
            st.markdown(
                "<div class='tw-field-guidance'><b>اكتب كما تشرح فكرة النظام لشخص آخر.</b> "
                "اذكر ما الذي يفعله النظام، وما المعلومات التي يحتفظ بها، وكيف ترتبط ببعضها، وأي شروط تعرفها. "
                "لا تكتب أوامر SQL في هذا الحقل؛ سيحلل النموذج وصفك ويقترح الجداول والأعمدة والعلاقات.</div>",
                unsafe_allow_html=True,
            )
    with sql_col:
        with st.container(border=True):
            st.markdown(
                """
                <div class="tw-input-heading">
                  <div class="tw-input-icon tw-input-icon-sql">02</div>
                  <div class="tw-input-heading-copy">
                    <h3>مخطط SQL الحالي</h3>
                    <p>إذا كانت قاعدة البيانات مصممة مسبقاً، أضف تعريف الجداول والمفاتيح والقيود.</p>
                  </div>
                  <span class="tw-optional-label">اختياري</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            uploaded_file = st.file_uploader(
                "رفع ملف SQL",
                type=["sql"],
                key=f"schema_sql_upload_{st.session_state.schema_upload_nonce}",
                help="يمكن رفع ملف SQL نصي بترميز UTF-8 أو Windows-1256.",
            )
            _load_uploaded_sql(uploaded_file)
            if st.session_state.get("loaded_schema_file_name"):
                st.caption("الملف المحمّل: {}".format(st.session_state.loaded_schema_file_name))

            if "ddl_input" not in st.session_state:
                st.session_state.ddl_input = st.session_state.ddl
            st.text_area(
                "تعريفات SQL",
                key="ddl_input",
                on_change=_on_sql_input_change,
                height=235,
                placeholder=(
                    "CREATE TABLE authors (\n"
                    "    author_id INTEGER PRIMARY KEY,\n"
                    "    full_name TEXT NOT NULL\n"
                    ");\n\n"
                    "CREATE TABLE books (\n"
                    "    book_id INTEGER PRIMARY KEY,\n"
                    "    title TEXT NOT NULL,\n"
                    "    author_id INTEGER REFERENCES authors(author_id)\n"
                    ");"
                ),
                label_visibility="collapsed",
                help="هذا الحقل مخصص لأوامر SQL مثل CREATE TABLE، وليس لوصف النظام باللغة الطبيعية.",
            )
            st.markdown(
                "<div class='tw-field-guidance'>استخدم هذا الحقل لأوامر SQL الفعلية. "
                "إذا لم يكن لديك مخطط جاهز، اتركه فارغاً واكتب وصف النظام في القسم المقابل.</div>",
                unsafe_allow_html=True,
            )

    description_present = bool(st.session_state.ai_description.strip())
    sql_present = bool(st.session_state.ddl.strip())

    with st.container(border=True):
        ai_configuration_ready = _render_ai_settings(description_present)

    if description_present and sql_present:
        note_title = "الوصف ومخطط SQL"
        note_body = "سيُحلل الوصف بالذكاء الاصطناعي، ويُحلل SQL كمصدر للمخطط. ستتم مراجعة ما يتطابق وما يحتاج إلى توضيح؛ ولن يُعدّل SQL تلقائياً."
        action_label = "تحليل الوصف ومراجعة المخطط"
    elif description_present:
        note_title = "تحليل وصف النظام"
        note_body = "سيحوّل النموذج وصفك إلى تحليل منظم للجداول والأعمدة والعلاقات. ستراجع التحليل قبل اعتماد المخطط."
        action_label = "تحليل وصف النظام"
    elif sql_present:
        note_title = "تحليل مخطط SQL"
        note_body = "سيحلل التطبيق تعريفات الجداول والعلاقات والقيود الموجودة في SQL. لا يلزم مفتاح API لهذا المسار."
        action_label = "تحليل مخطط SQL"
    else:
        note_title = "أدخل وصف النظام أو مخطط SQL"
        note_body = "يمكنك البدء بشرح النظام بلغة طبيعية، أو إضافة SQL جاهز، أو تقديم الاثنين معاً."
        action_label = "أدخل المعلومات للمتابعة"

    st.markdown(
        f"""
        <div class="tw-source-summary">
          <div class="tw-source-summary-title">{note_title}</div>
          <p>{note_body}</p>
          <div class="tw-source-summary-status">
            <span class="{'is-present' if description_present else ''}">وصف النظام {'مضاف' if description_present else 'غير مضاف'}</span>
            <span class="{'is-present' if sql_present else ''}">مخطط SQL {'مضاف' if sql_present else 'غير مضاف'}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    input_present = description_present or sql_present
    ai_requirement_missing = description_present and not ai_configuration_ready
    st.markdown('<div class="tw-source-action">', unsafe_allow_html=True)
    if st.button(
        action_label,
        type="primary",
        width="stretch",
        key="run_unified_source_analysis",
        disabled=(not input_present) or ai_requirement_missing,
        help=(
            "أكمل إعدادات الذكاء الاصطناعي الموضحة أعلاه قبل تحليل الوصف."
            if ai_requirement_missing
            else ("أدخل وصف النظام أو مخطط SQL أولاً." if not input_present else None)
        ),
    ):
        if _run_source_analysis():
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
    st.caption("عند استخدام الوصف العربي، يُرسل النص إلى مزود الذكاء الاصطناعي الذي اخترته. لا تُرسل بيانات قاعدة بيانات حقيقية أو أسراراً في الوصف.")

