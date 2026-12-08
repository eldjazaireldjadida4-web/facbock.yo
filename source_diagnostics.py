from __future__ import annotations

from safe_logging import redact_sensitive_text

_SUCCESS_CODES = frozenset({"healthy", "no_new_items"})
_ATTENTION_SEVERITIES = frozenset({"warning", "error"})


def sanitize_source_status(value: object, limit: int = 500) -> str:
    """Redact secrets before a source status is persisted or shown in the UI."""
    return redact_sensitive_text(value).strip()[: max(1, int(limit))]


def diagnose_source_status(status: object) -> dict[str, str]:
    """Map a human-readable crawl result to a stable code and safe next step."""
    text = sanitize_source_status(status)
    folded = text.casefold()

    if not folded:
        return {
            "code": "pending",
            "severity": "pending",
            "action": "بانتظار تنفيذ أول فحص.",
        }
    if "تسجيل الدخول" in folded or "login required" in folded:
        return {
            "code": "facebook_login_required",
            "severity": "error",
            "action": "جدّد جلسة Facebook أو كوكيزها، وأكمل أي تحقق يدوياً.",
        }
    if "تعطل المتصفح" in folded or "فشل بعد إعادة تشغيل المتصفح" in folded:
        # قبل فرع الشبكة قصداً: نص إعادة التشغيل يحمل خطأ المحاولة
        # الأصلية (ومنها «تعذر الاتصال»)، وحقيقة فشل إعادة التشغيل
        # نفسها هي التشخيص الأهم لا سبب المحاولة الأولى.
        return {
            "code": "browser_error",
            "severity": "error",
            "action": "أغلق Chrome وأعد تشغيل التطبيق، ثم أعد فحص الصفحة.",
        }
    if (
        "تعذر تشغيل المتصفح" in folded
        or "selenium.webdriver.chrome.webdriver" in folded
        or ("no module named" in folded and "selenium" in folded)
    ):
        # قبل فرع الشبكة قصداً: نص فشل تشغيل المتصفح قد يحمل سبب
        # المحاولة الأولى («تعذر الاتصال»)، وحقيقة تعذّر تشغيل
        # المتصفح نفسها هي التشخيص الأهم لا سبب المحاولة الأولى.
        return {
            "code": "browser_unavailable",
            "severity": "error",
            "action": "ثبّت Chrome وحدّث التطبيق، ثم شغّل فحص الجاهزية.",
        }
    if (
        "تعذر الاتصال بفيسبوك" in folded
        or "network unavailable" in folded
        or "connection reset" in folded
    ):
        return {
            "code": "network_unavailable",
            "severity": "error",
            "action": "تحقق من الإنترنت وإعداد الوكيل، ثم أعد فحص المصدر.",
        }
    if "لم تُرجع الصفحة روابط فيديو" in folded or "لم ترجع الصفحة روابط فيديو" in folded:
        return {
            "code": "empty_source_result",
            "severity": "warning",
            "action": "تحقق من رابط تبويب Reels وإمكانية الوصول إلى المنشورات.",
        }
    if "لا توجد روابط جديدة" in folded:
        # قبل فرع «خطأ:» العام قصداً: «خطأ: لا توجد روابط جديدة»
        # نتيجة طبيعية لا خطأ استخراج.
        return {
            "code": "no_new_items",
            "severity": "ok",
            "action": "لا إجراء؛ ستتم إعادة الفحص في الدورة التالية.",
        }
    if "تعذر استخراج روابط الفيديو" in folded or "خطأ:" in folded or "خطأ بعد" in folded:
        return {
            "code": "scrape_error",
            "severity": "warning",
            "action": "راجع سجل التشغيل، وتحقق من الرابط والجلسة ثم أعد الفحص.",
        }
    if "تم الفحص" in folded:
        return {
            "code": "healthy",
            "severity": "ok",
            "action": "لا إجراء؛ المصدر يعمل.",
        }
    return {
        "code": "unknown_status",
        "severity": "warning",
        "action": "راجع سجل التشغيل لمعرفة التفاصيل قبل إعادة المحاولة.",
    }


def _non_negative_int(value: object, default: int = 0) -> int:
    try:
        return max(0, min(int(value), 1_000_000))
    except (TypeError, ValueError, OverflowError):
        return default


def clean_source_status_record(record: object) -> dict | None:
    """Normalize one persisted record, including files written by older versions."""
    if not isinstance(record, dict):
        return None
    status = sanitize_source_status(record.get("status", ""))
    diagnosis = diagnose_source_status(status)
    timestamp = sanitize_source_status(record.get("time", ""), 40)
    failure_streak = _non_negative_int(record.get("failure_streak", 0))
    if "failure_streak" not in record and diagnosis["severity"] in _ATTENTION_SEVERITIES:
        failure_streak = 1
    last_success = sanitize_source_status(record.get("last_success", ""), 40)
    if not last_success and diagnosis["code"] in _SUCCESS_CODES:
        last_success = timestamp
    return {
        "time": timestamp,
        "found": _non_negative_int(record.get("found", 0)),
        "new": _non_negative_int(record.get("new", 0)),
        "status": status,
        "code": diagnosis["code"],
        "severity": diagnosis["severity"],
        "action": diagnosis["action"],
        "failure_streak": failure_streak,
        "last_success": last_success,
    }


def advance_source_status_record(payload: object, previous: object = None) -> dict | None:
    """Create the next source record while keeping last success through failures."""
    record = clean_source_status_record(payload)
    if record is None:
        return None
    previous_record = clean_source_status_record(previous) or {}
    if record["severity"] in _ATTENTION_SEVERITIES:
        record["failure_streak"] = _non_negative_int(previous_record.get("failure_streak", 0)) + 1
        record["last_success"] = previous_record.get("last_success", "")
    elif record["code"] == "pending":
        # فحص غير حاسم (حالة فارغة): لا يصفّر السلسلة ولا يمحو آخر
        # نجاح؛ يُبقي ما كان قبل الفحص حتى يأتي فحص حاسم.
        record["failure_streak"] = _non_negative_int(previous_record.get("failure_streak", 0))
        record["last_success"] = previous_record.get("last_success", "")
    else:
        record["failure_streak"] = 0
        if record["code"] in _SUCCESS_CODES:
            record["last_success"] = record["time"]
        else:
            record["last_success"] = previous_record.get("last_success", "")
    return record


def source_health_counts(pages: object, page_status: object) -> dict[str, int]:
    """Count enabled sources as healthy, needing action, or awaiting first check."""
    counts = {"healthy": 0, "needs_action": 0, "waiting": 0}
    if not isinstance(pages, (list, tuple)) or not isinstance(page_status, dict):
        return counts
    for page in pages:
        if not isinstance(page, dict) or not page.get("enabled", True):
            continue
        url = page.get("url")
        record = clean_source_status_record(page_status.get(url)) if isinstance(url, str) else None
        if record is None or record["severity"] == "pending":
            counts["waiting"] += 1
        elif record["severity"] in _ATTENTION_SEVERITIES:
            counts["needs_action"] += 1
        else:
            counts["healthy"] += 1
    return counts
