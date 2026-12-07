# Tawleed — البنية المعمارية بعد إعادة التنظيم

## الهدف

تحويل المشروع إلى بنية قابلة لتعدد الواجهات (Streamlit، Web، Desktop) مع إبقاء محرك SQL والتوليد والتحقق الحالي هو مصدر التنفيذ الوحيد. في هذا الدمج، واجهة Web هي المسار الافتراضي الذي يتلقى تحسينات Backend الجديدة؛ بقيت ملفات Streamlit (`app.py` و`ui/`) كما هي دون تعديل، وبقيت خوارزميات `core/` الأساسية من نسخة المحرك المطوّرة.

## الطبقات والاعتماديات

```text
Presentation
├── ui/                       واجهة Streamlit الحالية (متوافقة)
├── web/                      HTML + CSS + JavaScript (واجهة المتصفح)
└── presentation/api/         FastAPI + REST endpoints
              │
              ▼
Application
├── application/contracts.py
└── application/services/
    ├── workspace_service.py  إعداد المصدر واعتماد المخطط
    ├── schema_service.py     تحقق وتحليل DDL
    ├── generation_service.py توليد البيانات والتحقق
    └── export_service.py     تنسيق ملفات التصدير وتجميعها
       │              │                │
       ▼              ▼                ▼
Domain Facade     Legacy Core       Infrastructure
├── domain/       └── core/         └── infrastructure/ai/provider_gateway.py
└── re-exports        محرك SQL           └── ai/ clients & provider service
    core models       والتوليد

workspace_service → ai.analysis_models + ai.schema_compiler
```

## ملكية المسؤوليات

- **Domain / Engine:** `core/schema_models.py` و`core/` يحتفظان بنماذج قاعدة البيانات ومحرك التوليد وإدارة العلاقات والحالات الحدّية والتحقق عبر SQLite والتصدير منخفض المستوى. `domain/models.py` هو سطح استيراد ثابت للطبقة الجديدة مع الإبقاء على الاستيرادات القديمة.
- **Application:** ينسق حالات الاستخدام، ويطبق حدود التحقق، ولا يعتمد على Streamlit أو HTTP أو DOM. هذه الخدمات هي المدخل المشترك لواجهات المشروع.
- **Infrastructure:** يغلّف اتصال Groq وGemini الحالي ولا يسرّب ترويسات أو مفاتيح API إلى طبقة التطبيق.
- **Presentation:** Streamlit القديم باقٍ للتوافق؛ واجهة Web الجديدة تتصل بـ FastAPI، وTauri يضم الواجهة نفسها ويشغّل API محلياً.

## تدفق Web بعد دمج جلسات المراجعة

```text
DDL / Description + AI API Key
  → workspace/prepare
  → local SQL parse (إن وُجد) + AI review
  → SQL structure consistency check (retry once, then fail closed)
  → user chooses as_is or improve
  → optional accepted improvements → separate SQL draft
  → re-prepare and review the accepted draft
  → session-bound approval (review_id + fingerprint)
  → generation using server-approved SQL and rules
  → SQLite validation → export
```

## تدفق الوصف العربي

```text
Arabic description + provider key
  → AIProviderGateway (Groq/Gemini)
  → SystemAnalysis (Pydantic) + assumptions + optional suggestions
  → human review of schema and assumptions
  → compile_analysis (simple PK per table for description-only schemas)
  → local SQL parser
  → session-bound approval
  → same GenerationEngine and DataValidator
```

الذكاء الاصطناعي لا ينشئ السجلات النهائية؛ دوره استخراج وصف بنيوي قابل للمراجعة. عند استخدام SQL مع الوصف، يظل SQL الذي يقدمه المستخدم هو المخطط الفعلي وتُفحص توافقية القواعد المستخرجة معه.

## حدود التوافق

- لم تُحذف الوحدات القديمة أو تتغير أسماء الوحدات الأساسية حتى لا تنكسر الاختبارات أو الاستيرادات الحالية.
- `app.py` و`ui/` يحتفظان بمصدر واجهة Streamlit القديمة دون تعديل.
- `run_app.bat` و`run_web.bat` يشغّلان واجهة Web الجديدة مع FastAPI، بينما تبقى Streamlit قابلة للتشغيل يدوياً عبر `python -m streamlit run app.py`.
- منفذ API الافتراضي `127.0.0.1:8765`، ولا يقبل مشغل PowerShell/CLI عنوان ربط شبكياً عاماً افتراضياً.
- مفاتيح AI المرسلة من Web تبقى داخل ذاكرة الصفحة وطلب HTTPS/HTTP المحلي الحالي فقط؛ لا تُكتب في ملفات المشروع أو سجل التطبيق أو مخرجات التصدير. لا تستخدم مفاتيح حقيقية في أوصاف الاختبار.

## حدود المرحلة

هذا تنظيم تدريجي محافظ، وليس نقلاً مادياً لكل ملف `core/` إلى مجلد `domain/`. بقيت النماذج والخوارزميات داخل `core/` لأجل توافق حقيقي مثبت بالاختبارات، وأضيفت واجهة Domain مستقرة وخدمات Application فوقها. النقل المادي اللاحق لا يبرر مخاطرة إعادة تسمية imports ما دامت لا تضيف قيمة وظيفية.

## الاعتماديات الفعلية في مرحلة الانتقال

هذا التقسيم ليس بعدُ تطبيقاً كاملاً لمبدأ Dependency Inversion. خدمات `application/` تستدعي وحدات `core/` مباشرةً لتفويض تحليل SQL والتوليد والتحقق والتصدير إلى المحرك الأصلي الذي نريد الحفاظ عليه. كما يستدعي `workspace_service.py` نماذج التحليل ومترجم القواعد من `ai/` مباشرةً، بينما تمر طلبات الشبكة إلى Groq وGemini عبر `infrastructure/ai/provider_gateway.py`. ويعيد `domain/models.py` تصدير نماذج `core/schema_models.py` بدلاً من نسخها.

هذه جسور توافق مقصودة في هذا الإصدار، وتُعد حدوداً يجب على الفريق احترامها: لا تنقل أو تعِد تسمية وحدات `core/` و`ai/` دون خطة انتقال واختبارات تغطي جميع المستهلكين. الإصلاح الحالي يثبت عقود الاتصال ولا يحاول فرض إعادة هيكلة أوسع قد تغير منطق المشروع.
