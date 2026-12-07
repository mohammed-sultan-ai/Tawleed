هذا المجلد هو هدف ملفات خدمة Desktop المضمّنة.

- في وضع التطوير: يمكن أن يبقى دون الملف التنفيذي؛ يستخدم Tauri بيئة Python النشطة من جذر المشروع.
- في إصدار Windows النهائي: يجب أن يحتوي `tawleed-api.exe` ومجلد `_internal/` الناتجين عن PyInstaller.

لتجهيز المحتوى النهائي شغّل من جذر المشروع:

```powershell
.\scripts\build_desktop_backend.ps1
```
