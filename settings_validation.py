from __future__ import annotations

import configparser
import math
import os
from urllib.parse import urlsplit

from content_safety import RIGHTS_BASIS_LABELS, validate_automatic_rights_settings
from control_plane import validate_publication_controls
from local_transcription import SUPPORTED_DEVICES as LOCAL_TRANSCRIPTION_DEVICES
from local_transcription import SUPPORTED_MODELS as LOCAL_TRANSCRIPTION_MODELS


BOOLEAN_SETTINGS = (
    ("SETTINGS", "HEADLESS"),
    ("SETTINGS", "DELETE_AFTER_UPLOAD"),
    ("SETTINGS", "REMOVE_TAGS"),
    ("SETTINGS", "DRY_RUN"),
    ("SETTINGS", "SHORTS_FIRST"),
    ("WATCH", "AUTO_START"),
    ("WATCH", "FAST_SCRAPE"),
    ("WATCH", "NETWORK_PREFLIGHT"),
    ("WATCH", "FORCE_IPV4"),
    ("STUDIO", "TITLE_OPTIMIZE"),
    ("STUDIO", "PRESERVE_FACEBOOK_TITLE"),
    ("STUDIO", "OMIT_SOURCE_PAGE_NAME_FROM_TITLE"),
    ("STUDIO", "AUTO_SHORTS"),
    ("STUDIO", "AUTO_HASHTAGS"),
    ("STUDIO", "DEDUPE_CONTENT"),
    ("STUDIO", "RIGHTS_AUTO_DRAFT"),
    ("STUDIO", "LOGO_ENABLED"),
    ("STUDIO", "LOGO_COVER_OLD"),
    ("STUDIO", "LOGO_PLATE"),
    ("STUDIO", "LOGO_SECONDARY"),
    ("STUDIO", "LOGO_SECONDARY_COVER_OLD"),
    ("STUDIO", "LOGO_HW_ENCODE"),
    ("STUDIO", "REVIEW_BEFORE_UPLOAD"),
    ("STUDIO", "THUMBNAIL_ENABLED"),
    ("STUDIO", "SHORTS_CUT"),
    ("STUDIO", "SCHEDULE"),
    ("STUDIO", "COOKIES_ENABLED"),
    ("STUDIO", "TELEGRAM_ERRORS"),
    ("AI", "ENABLED"),
    ("AI", "TRANSCRIBE_LOCAL"),
    ("SAFETY", "ENABLED"),
    ("SAFETY", "ALLOW_PUBLIC_AUTOMATION"),
    ("BRIDGE", "ENABLED"),
    ("BRIDGE", "AUTOSTART"),
)

INTEGER_RANGES = {
    ("SETTINGS", "BETWEEN_VIDEOS"): (0, 86400),
    ("SETTINGS", "DAILY_UPLOAD_LIMIT"): (1, 1000),
    ("SETTINGS", "MAX_ATTEMPTS"): (1, 10),
    ("SETTINGS", "FAILED_MAX_AGE_DAYS"): (0, 3650),  # 0 يعطّل التقليم (موثّق في config.ini.example)
    ("WATCH", "INTERVAL_MINUTES"): (1, 720),
    ("WATCH", "DOWNLOAD_SOCKET_TIMEOUT"): (5, 300),
    ("WATCH", "DOWNLOAD_RETRIES"): (1, 10),
    ("WATCH", "SCRAPE_SOCKET_TIMEOUT"): (5, 120),
    ("WATCH", "SCRAPE_RETRIES"): (1, 10),
    ("WATCH", "PAGE_LOAD_TIMEOUT"): (5, 120),
    ("WATCH", "NETWORK_PREFLIGHT_TIMEOUT"): (5, 120),
    ("STUDIO", "PG_SCROLL"): (0, 100),
    ("STUDIO", "PG_LIMIT"): (1, 100),
    # نفس حدود فحص وقت التشغيل في _capture_worker_settings؛ اختلافهما كان يسمح
    # بحفظ إعداد ثم رفض بدء العامل به.
    ("STUDIO", "LOGO_SCALE"): (1, 60),
    ("STUDIO", "LOGO_OPACITY"): (5, 100),
    ("STUDIO", "LOGO_COVER_WIDTH"): (10, 40),
    ("STUDIO", "SCHEDULE_MIN"): (1, 10080),
    ("STUDIO", "SCHEDULE_MAX"): (1, 10080),
    ("STUDIO", "MIN_DURATION"): (0, 43200),
    ("STUDIO", "MAX_DURATION"): (0, 43200),
    ("BRIDGE", "PORT"): (1024, 65535),
    ("SETTINGS", "DRY_RUN_LIMIT"): (0, 1000),  # 0 = بلا حد في CLI الصريح؛ الجسر يفرض حداً دائماً
    ("SETTINGS", "QUEUE_ALERT_THRESHOLD"): (0, 100000),  # 0 = إطفاء تنبيه حجم القائمة
}

# معرّفات تصنيفات YouTube المقبولة؛ أي رقم آخر يُرفض بـ400 invalidCategory.
YOUTUBE_CATEGORY_IDS = frozenset({
    "1", "2", "10", "15", "17", "19", "20", "22", "23", "24", "25", "26", "27", "28", "29",
})

PATH_SETTINGS = (
    ("SETTINGS", "VIDEO_DIRECTORY"),
    ("SETTINGS", "CLIENT_SECRETS_FILE"),
    ("STUDIO", "COOKIES_FILE"),
    ("STUDIO", "RIGHTS_MANIFEST_FILE"),
    ("STUDIO", "LOGO_PATH"),
    ("SAFETY", "CUTTER_ROOT"),
    ("SAFETY", "CUTTER_PYTHON"),
)


def _get(cfg: configparser.ConfigParser, section: str, key: str, fallback: str = "") -> str:
    try:
        return cfg.get(section, key, fallback=fallback).strip()
    except (configparser.Error, ValueError):
        return fallback


def _boolean(cfg: configparser.ConfigParser, section: str, key: str, fallback: bool = False) -> bool:
    try:
        return cfg.getboolean(section, key, fallback=fallback)
    except (configparser.Error, ValueError):
        return fallback


# قيم تعدادية مجهولة موجودة أصلاً على القرص (كتبها إصدار أحدث أو يدوياً)
# لا يجب أن تمنع كل حفظ لاحق من الواجهة — حتى إطفاء الجسر. عند تمرير
# grandfathered_values (لقطة ما قبل الحفظ) تُعفى القيمة المجهولة فقط إن
# بقيت كما هي على القرص؛ أي قيمة مجهولة جديدة أو معدّلة في هذا الحفظ
# تُرفض كما قبل. الإعفاء مقصور على هذه المفاتيح التعدادية: أخطاء الأنواع
# والنطاقات والجسر وغيرها تبقى رافضة حتى لو كانت سابقة على القرص.
_GRANDFATHERABLE_ENUMS = frozenset({
    ("SETTINGS", "PRIVACY"),
    ("STUDIO", "RIGHTS_GATE_MODE"),
    ("STUDIO", "RIGHTS_OPERATOR_BASIS"),
    ("STUDIO", "CATEGORY"),
    ("AI", "TRANSCRIPTION_MODEL"),
    ("AI", "TRANSCRIPTION_DEVICE"),
    ("AI", "MODEL"),
})
# مفاتيح تُطبَّع لحروف صغيرة في التحقق والتشغيل؛ مقارنتها باللقطة كذلك
# حتى لا يُعدّ مجرد اختلاف حالة الأحرف (CUDA→cuda) تغييراً من المستخدم.
_CASE_INSENSITIVE_ENUMS = _GRANDFATHERABLE_ENUMS - {("STUDIO", "CATEGORY"), ("AI", "MODEL")}


def _is_grandfathered(grandfathered_values, section: str, key: str, current: str) -> bool:
    """هل القيمة الحالية هي نفسها قيمة ما قبل الحفظ على القرص؟"""
    if not grandfathered_values or (section, key) not in _GRANDFATHERABLE_ENUMS:
        return False
    if (section, key) not in grandfathered_values:
        return False
    previous = str(grandfathered_values[(section, key)] or "").strip()
    current = str(current or "").strip()
    if (section, key) in _CASE_INSENSITIVE_ENUMS:
        return previous.lower() == current.lower()
    return previous == current


def validate_configuration(
    cfg: configparser.ConfigParser,
    grandfathered_values: dict | None = None,
) -> list[str]:
    errors: list[str] = []
    for section, key in BOOLEAN_SETTINGS:
        if not cfg.has_option(section, key):
            continue
        try:
            cfg.getboolean(section, key)
        except (configparser.Error, ValueError):
            errors.append(f"{section}.{key} يجب أن تكون true أو false.")
    for (section, key), (minimum, maximum) in INTEGER_RANGES.items():
        if not cfg.has_option(section, key):
            continue
        try:
            value = cfg.getint(section, key)
        except (configparser.Error, ValueError):
            errors.append(f"{section}.{key} يجب أن تكون عدداً صحيحاً.")
            continue
        if not minimum <= value <= maximum:
            errors.append(f"{section}.{key} خارج النطاق المسموح ({minimum}–{maximum}).")
    if cfg.has_option("SETTINGS", "MIN_DISK_GB"):
        try:
            disk_gb = cfg.getfloat("SETTINGS", "MIN_DISK_GB")
            if not math.isfinite(disk_gb) or not 0 <= disk_gb <= 100000:
                raise ValueError
        except (configparser.Error, ValueError, OverflowError):
            errors.append("SETTINGS.MIN_DISK_GB يجب أن تكون عدداً موجباً محدوداً.")
    for section, key in PATH_SETTINGS:
        value = _get(cfg, section, key)
        if value and ("\x00" in value or len(value) > 4096):
            errors.append(f"{section}.{key} يحتوي مساراً غير صالح.")
    for section, key in (("SETTINGS", "VIDEO_DIRECTORY"), ("SETTINGS", "CLIENT_SECRETS_FILE")):
        if not _get(cfg, section, key):
            errors.append(f"{section}.{key} مطلوب.")
    video_directory = _get(cfg, "SETTINGS", "VIDEO_DIRECTORY")
    if video_directory:
        # ملف عادي بهذا الاسم كان يُسقط استيراد التطبيق قبل أي تحقق؛
        # المسار النسبي يُحلّ مقابل الدليل الحالي كما يفعل التطبيق
        # عند التشغيل من مجلد المشروع.
        candidate = video_directory if os.path.isabs(video_directory) else os.path.abspath(video_directory)
        if os.path.lexists(candidate) and not os.path.isdir(candidate):
            errors.append("SETTINGS.VIDEO_DIRECTORY موجود لكنه ليس مجلداً؛ اختر مجلداً صالحاً.")
    privacy = _get(cfg, "SETTINGS", "PRIVACY", "private").lower()
    privacy_grandfathered = privacy not in {"private", "unlisted", "public"} and _is_grandfathered(
        grandfathered_values, "SETTINGS", "PRIVACY", privacy)
    if privacy not in {"private", "unlisted", "public"} and not privacy_grandfathered:
        errors.append("SETTINGS.PRIVACY يجب أن تكون private أو unlisted أو public.")
    rights_mode = _get(cfg, "STUDIO", "RIGHTS_GATE_MODE", "strict").lower()
    rights_mode_grandfathered = rights_mode not in {"strict", "operator_confirmed"} and _is_grandfathered(
        grandfathered_values, "STUDIO", "RIGHTS_GATE_MODE", rights_mode)
    if rights_mode not in {"strict", "operator_confirmed"} and not rights_mode_grandfathered:
        errors.append("STUDIO.RIGHTS_GATE_MODE يجب أن تكون strict أو operator_confirmed.")
    rights_basis = _get(cfg, "STUDIO", "RIGHTS_OPERATOR_BASIS", "owned").lower()
    rights_basis_grandfathered = rights_basis not in RIGHTS_BASIS_LABELS and _is_grandfathered(
        grandfathered_values, "STUDIO", "RIGHTS_OPERATOR_BASIS", rights_basis)
    if rights_basis not in RIGHTS_BASIS_LABELS and not rights_basis_grandfathered:
        errors.append("STUDIO.RIGHTS_OPERATOR_BASIS غير صالح.")
    category = _get(cfg, "STUDIO", "CATEGORY", "25").strip()
    if category and category not in YOUTUBE_CATEGORY_IDS and not _is_grandfathered(
            grandfathered_values, "STUDIO", "CATEGORY", category):
        errors.append("STUDIO.CATEGORY ليس معرّف تصنيف صالحاً في YouTube.")
    tags = _get(cfg, "STUDIO", "TAGS", "")
    transcription_model = _get(cfg, "AI", "TRANSCRIPTION_MODEL", "base").lower()
    if transcription_model not in LOCAL_TRANSCRIPTION_MODELS and not _is_grandfathered(
            grandfathered_values, "AI", "TRANSCRIPTION_MODEL", transcription_model):
        errors.append("AI.TRANSCRIPTION_MODEL يجب أن تكون tiny أو base أو small.")
    transcription_device = _get(cfg, "AI", "TRANSCRIPTION_DEVICE", "auto").lower()
    if transcription_device not in LOCAL_TRANSCRIPTION_DEVICES and not _is_grandfathered(
            grandfathered_values, "AI", "TRANSCRIPTION_DEVICE", transcription_device):
        errors.append("AI.TRANSCRIPTION_DEVICE يجب أن تكون auto أو cpu أو cuda.")
    ai_model = _get(cfg, "AI", "MODEL", "").strip()
    if ai_model:
        # استيراد مؤجّل: ai_client لا يعتمد على هذا الملف، لكنه يبقي
        # التحقق مستقلاً عن ترتيب الاستيراد.
        from ai_client import GEMINI_MODELS

        if ai_model not in GEMINI_MODELS and not _is_grandfathered(
                grandfathered_values, "AI", "MODEL", ai_model):
            errors.append(f"AI.MODEL غير مدعوم؛ القيم المقبولة: {', '.join(GEMINI_MODELS)}.")

    if len(tags) > 500:
        errors.append("STUDIO.TAGS يتجاوز حد YouTube البالغ 500 حرف.")
    proxy = _get(cfg, "WATCH", "PROXY", "")
    if proxy:
        try:
            parsed = urlsplit(proxy)
            port = parsed.port
            valid_proxy = (
                parsed.scheme.lower() in {"http", "https", "socks4", "socks5", "socks5h"}
                and bool(parsed.hostname)
                and parsed.username is None
                and parsed.password is None
                and parsed.path in {"", "/"}
                and not parsed.query
                and not parsed.fragment
                and (port is None or 1 <= port <= 65535)
            )
        except ValueError:
            valid_proxy = False
        if not valid_proxy:
            errors.append("WATCH.PROXY يجب أن يكون عنوان بروكسي صالحاً بلا اسم مستخدم أو كلمة مرور أو مسار.")
    min_duration = _safe_int(cfg, "STUDIO", "MIN_DURATION", 0)
    max_duration = _safe_int(cfg, "STUDIO", "MAX_DURATION", 0)
    if max_duration and min_duration >= max_duration:
        errors.append("STUDIO.MAX_DURATION يجب أن تكون أكبر من MIN_DURATION أو تساوي 0 بلا حد أقصى.")
    min_schedule = _safe_int(cfg, "STUDIO", "SCHEDULE_MIN", 20)
    max_schedule = _safe_int(cfg, "STUDIO", "SCHEDULE_MAX", 60)
    if max_schedule < min_schedule:
        errors.append("STUDIO.SCHEDULE_MAX يجب ألا تقل عن SCHEDULE_MIN.")
    review_before_upload = _boolean(cfg, "STUDIO", "REVIEW_BEFORE_UPLOAD", True)
    schedule_enabled = _boolean(cfg, "STUDIO", "SCHEDULE", False)
    allow_public = _boolean(cfg, "SAFETY", "ALLOW_PUBLIC_AUTOMATION", False)
    dry_run = _boolean(cfg, "SETTINGS", "DRY_RUN", False)
    # أخطاء مشتقة من قيمة تعدادية معفاة وحدها لا تمنع الحفظ أيضاً:
    # خصوصية مجهولة سابقة تُعامل private (الأكثر تقييداً) لهذا الفحص،
    # ووضع حقوق مجهول سابق لا يُفعّل operator_confirmed في التشغيل
    # (البوابة تبقى مغلقة كـstrict) فتخطي فحص الإقرار الآلي لا يفتح
    # رفعاً؛ وأساس مجهول سابق يُعامل owned لفحص البيان/الدليل فقط.
    # بقية الفحوص المستقلة (جدولة بلا معاينة، بيان فارغ...) تبقى.
    errors.extend(validate_publication_controls(
        "private" if privacy_grandfathered else privacy,
        schedule_enabled,
        review_before_upload,
        allow_public,
        dry_run=dry_run,
    ))
    if not rights_mode_grandfathered:
        errors.extend(validate_automatic_rights_settings({
            "rights_gate_mode": rights_mode,
            "review_before_upload": review_before_upload,
            "dry_run": dry_run,
            "rights_operator_basis": "owned" if rights_basis_grandfathered else rights_basis,
            "rights_operator_statement": _get(cfg, "STUDIO", "RIGHTS_OPERATOR_STATEMENT"),
            "rights_operator_evidence": _get(cfg, "STUDIO", "RIGHTS_OPERATOR_EVIDENCE"),
        }))
    # جسر التقارير: مفعّلاً بلا رمز قوي يعني واجهة تحكم مكشوفة؛ ارفض الحفظ.
    # ورمز غير لاتيني مكتوب يدوياً كان يعطّل الجسر؛ ارفضه برسالة واضحة.
    if _boolean(cfg, "BRIDGE", "AUTOSTART", False) and not _boolean(cfg, "BRIDGE", "ENABLED", False):
        errors.append(
            "BRIDGE.AUTOSTART مفعّل والجسر نفسه معطّل؛ فعّل BRIDGE.ENABLED "
            "مع رمز قوي أولاً أو عطّل التشغيل التلقائي."
        )
    if _boolean(cfg, "BRIDGE", "ENABLED", False):
        from bridge import MIN_TOKEN_LENGTH, token_charset_ok

        bridge_token = _get(cfg, "BRIDGE", "TOKEN")
        if len(bridge_token) < MIN_TOKEN_LENGTH:
            errors.append(
                f"BRIDGE.TOKEN قصير أو فارغ؛ ولّد رمزاً من الواجهة "
                f"({MIN_TOKEN_LENGTH} محرفاً فأكثر) قبل تفعيل الجسر."
            )
        elif not token_charset_ok(bridge_token):
            errors.append(
                "BRIDGE.TOKEN يجب أن يكون بأحرف لاتينية وأرقام ورموز "
                "ASCII فقط وبلا مسافات؛ ولّد رمزاً من الواجهة بدل كتابته يدوياً."
            )
    return list(dict.fromkeys(errors))


def _safe_int(cfg: configparser.ConfigParser, section: str, key: str, fallback: int) -> int:
    try:
        return cfg.getint(section, key, fallback=fallback)
    except (configparser.Error, ValueError):
        return fallback
