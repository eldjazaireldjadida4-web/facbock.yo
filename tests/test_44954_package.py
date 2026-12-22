"""4.49.54: حارس ثغرة Pillow CVE-2026-137940.

الثغرة في ImageMath (قسمة/باقي INT32_MIN على -1) ولا إصدار إصلاحي
لها بعد؛ Pillow 13.0.0 المثبّت في القفل هو الأحدث ويصلح 42 ثغرة
أخرى في 12.3.0. التطبيق لا يستخدم ImageMath إطلاقاً، فالتجاهل
الموثّق في خطوة pip-audit بـ CI آمن ما دام هذا الحارس قائماً:
أي استيراد ImageMath في كود الإنتاج يُسقط هذا الاختبار فوراً.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_production_code_never_uses_imagemath():
    offenders = []
    for path in sorted(ROOT.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "ImageMath" in text:
            offenders.append(path.name)
    assert offenders == [], (
        "ImageMath مستخدم في كود الإنتاج؛ تجاهل CVE-2026-137940 "
        f"في CI لم يعد آمناً: {offenders}")


def test_pillow_lock_pin_is_latest_fixed_release():
    lock = (ROOT / "requirements-lock.txt").read_text(encoding="utf-8")
    assert "Pillow==13.0.0" in lock
