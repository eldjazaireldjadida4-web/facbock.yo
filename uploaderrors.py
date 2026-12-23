"""uploaderrors.py — تصنيف أخطاء رفع YouTube ودوال الاستجابة لها.

الاستيراد آمن: لا اعتماديات خارجية ولا قراءة إعدادات عند import.
"""

from __future__ import annotations

import json

RETRYABLE_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "backendError", "internalError"}
QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
CHANNEL_LIMIT_REASONS = {"uploadLimitExceeded"}
# حالات لا تنفع معها إعادة المحاولة بالطلب نفسه أبداً: 413 الحمولة أكبر
# مما يقبله الخادم، 415 نوع وسائط غير مدعوم، 422 طلب غير قابل للمعالجة،
# 451 محجوب لأسباب قانونية. تُفحص صراحة قبل أسباب «قابل للإعادة» حتى لا
# يُعيد سبب عابر مرافق في الحمولة نفسها تصنيف رفض قاطع إلى محاولة أخرى.
FATAL_STATUSES = {413, 415, 422, 451}
NON_RETRYABLE_STATUSES = {400, 401, 409} | FATAL_STATUSES
# 404/410 داخل جلسة رفع قابلة للاستئناف تعني أن الجلسة انتهت أو أُلغيت، لا أن
# الطلب نفسه مرفوض: إعادة المحاولة على العنوان نفسه ميؤوس منها، وتسجيلها
# «مرفوضاً» يحذف الملف ويمنع الإعادة الآلية.
SESSION_EXPIRED_STATUSES = {404, 410}


def _http_status(error):
    resp = getattr(error, "resp", None)
    status = getattr(resp, "status", 0) if resp is not None else 0
    try:
        return int(status)
    except (TypeError, ValueError):
        return 0


def _error_payload(error):
    """حمولة الخطأ كقاموس، متسامحة مع str وبايتات وBOM في المقدمة."""
    content = getattr(error, "content", b"") or b""
    if isinstance(content, dict):
        return content
    if isinstance(content, (bytes, bytearray)):
        # utf-8-sig يجرّد BOM إن وجد ويتصرف كـ utf-8 بدونه.
        text = bytes(content).decode("utf-8-sig", "ignore")
    elif isinstance(content, str):
        text = content.lstrip("\ufeff")
    else:
        return {}
    text = text.strip().lstrip("\ufeff").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _http_reasons(error):
    """كل أسباب الخطأ في الحمولة بترتيبها، لا السبب الأول وحده.

    حمولة Google قد تحمل أكثر من سبب (مجهول أولاً ثم quotaExceeded
    مثلاً)؛ الاكتفاء بالأول كان يخفي الحصة/الحد اليومي خلف سبب لا
    نعرفه فيُعاد الرفع عبثاً.
    """
    try:
        data = _error_payload(error)
        error_body = data.get("error")
        if not isinstance(error_body, dict):
            return []
        reasons = []
        singular = error_body.get("reason")
        if isinstance(singular, str) and singular:
            reasons.append(singular)
        errors = error_body.get("errors") or []
        if isinstance(errors, dict):
            errors = [errors]
        if isinstance(errors, list):
            for entry in errors:
                if isinstance(entry, dict):
                    reason = entry.get("reason")
                    if isinstance(reason, str) and reason:
                        reasons.append(reason)
        return reasons
    except (ValueError, AttributeError, TypeError):
        return []


def _http_reason(error):
    reasons = _http_reasons(error)
    return reasons[0] if reasons else ""


def classify_upload_error(error):
    """يصنّف الحصة، حد القناة اليومي، التحديد المؤقت، والصلاحيات بشكل مستقل.

    `uploadLimitExceeded` هو حد رفع للقناة، وليس حصة مشروع API.
    """
    status = _http_status(error)
    reasons = set(_http_reasons(error))
    if reasons & CHANNEL_LIMIT_REASONS:
        return "channel_limit"
    if reasons & QUOTA_REASONS:
        return "quota"
    if status in FATAL_STATUSES:
        return "fatal"
    if reasons & RETRYABLE_REASONS:
        return "retryable"
    if status == 429 or status in (408, 425, 500, 502, 503, 504):
        return "retryable"
    if status == 403:
        return "auth"
    if status in SESSION_EXPIRED_STATUSES:
        return "session_expired"
    if status in NON_RETRYABLE_STATUSES:
        return "fatal"
    return "retryable"
