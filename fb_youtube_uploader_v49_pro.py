"""
╔══════════════════════════════════════════════════════════════╗
║   FB → YouTube Uploader  v4.49.59 PRO — Reliable Core      ║
║   سجل رفع آمن • سحب أوضح • إعدادات اعتماديات موحّدة         ║
╚══════════════════════════════════════════════════════════════╝
"""

from dependency_check import missing_runtime_dependencies


def _check_dependencies():
    missing = missing_runtime_dependencies()
    if missing:
        print("حزم ناقصة أو غير مكتملة: " + ", ".join(missing))
        import sys as _sys
        if getattr(_sys, "frozen", False):
            print("الحل: أعد تثبيت أحدث إصدار من حزمة facbock.yo ثم أعد التشغيل.")
        else:
            print("الحل: شغّل setup.bat (Windows) أو ./setup.sh، ثم أعد التشغيل.")
            print("أو أعد تثبيتها داخل البيئة الافتراضية من requirements-lock.txt.")
        raise SystemExit(2)


_check_dependencies()

import argparse
import time, os, re, json, logging, threading, queue, configparser, shutil, hashlib, unicodedata, math
import subprocess, sys, tempfile, webbrowser
import html as html_module
import http.cookiejar
import urllib.error, urllib.request
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from config_store import (ConfigRecoveryError, read_config,
                          read_config_strict, write_config_atomically)
from console_encoding import read_confirmation, reconfigure_std_streams_utf8
from file_security import open_private_append, restrict_file_permissions
from pipeline_errors import PipelineFailure
from upload_pipeline import (
    MAX_RETRIES,
    YT_CATEGORIES,
    _backoff_seconds,
    duration_ok,
    commit_publish_time,
    finalize_video,
    next_publish_time,
    peek_publish_time,
    upload_video,
    validate_media,
)
from local_transcription import (
    LocalTranscriptionError,
    SUPPORTED_DEVICES as TRANSCRIPTION_DEVICES,
    SUPPORTED_MODELS as TRANSCRIPTION_MODELS,
    TranscriptionCancelled,
    transcribe_video_file,
    transcription_runtime_status,
)
from safe_logging import SecureRotatingFileHandler, mask_secret, redact_sensitive_text, secure_log_handler
from settings_validation import validate_configuration
from source_diagnostics import (
    advance_source_status_record,
    clean_source_status_record,
    diagnose_source_status,
    source_health_counts,
)
from source_health_history import (
    FAILURE_ALERT_THRESHOLD,
    clean_source_health_history,
    record_source_health_check,
    should_alert_on_failure_streak,
    summarize_source_health,
)
from media_processing import (
    LOGO_POSITIONS,
    SHORTS_MIN_SOURCE,
    THUMB_BUDGET_UNITS,
    THUMB_CANDIDATE_COUNT,
    THUMB_HEIGHT,
    THUMB_WIDTH,
    YOUTUBE_THUMB_MAX_BYTES,
    _audio_rms_per_second,
    _clean_thumbnail_title,
    _draw_thumbnail_title,
    _extract_thumbnail_candidates,
    _ffmpeg_error_detail,
    _fit_thumbnail_lines,
    _http_error_reason,
    _load_caption_font,
    _pick_best_frame,
    _thumbnail_display_text,
    _thumbnail_frame_score,
    _thumbnail_text_width,
    _thumbnail_upload_path,
    _thumbnail_uses_raqm,
    _wrap_text,
    apply_logo_overlay,
    build_overlay_filter,
    create_logo_badge,
    create_thumbnail_preview,
    cut_shorts_clip,
    ffmpeg_available,
    find_hot_segment,
    generate_thumbnail,
    nvenc_available,
    probe_video,
    remove_thumbnail_preview,
    render_thumbnail_title_from_base,
    upload_thumbnail,
)

from PIL import Image


import yt_dlp
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
from facebook_auth import (
    facebook_cookie_setup_status,
    inspect_facebook_cookies,
    load_facebook_cookies as load_cookies_to_driver,
)
from facebook_preflight import probe_facebook_page_access, safe_facebook_page_url
from facebook_scraper import (
    FacebookLoginRequired,
    FacebookNetworkUnavailable,
    facebook_auth_block_reason,
    DEFAULT_NETWORK_PREFLIGHT_TIMEOUT,
    canonicalize_facebook_video_url,
    facebook_media_id,
    facebook_network_route,
    facebook_network_route_detailed,
    is_transient_facebook_error,
)

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from google.auth.transport.requests import Request

import tkinter as tk
from tkinter import messagebox, ttk, filedialog, simpledialog
from content_safety import (
    DEFAULT_OPERATOR_RIGHTS_STATEMENT,
    RIGHTS_BASIS_LABELS,
    extract_video_fingerprint,
    find_video_fingerprint_matches,
    build_auto_rights_record,
    build_operator_rights_record,
    get_rights_record,
    new_rights_record,
    rights_record_errors,
    save_rights_record,
    migrate_legacy_rights_gate_config,
    validate_automatic_rights_settings,
)
from content_review_bridge import (
    build_review_caption,
    validate_report as validate_content_review,
)
from diagnostic_report import write_diagnostic_report
import bridge as bridge_module
import updater
from control_plane import (
    AutomationAlreadyRunning,
    AutomationRunLock,
    automation_exit_code,
    begin_upload_attempt,
    deduplicate_queue_items,
    mark_upload_result_unknown,
    recover_interrupted_uploads,
    reconcile_upload_result,
    extract_youtube_video_id,
    youtube_video_belongs_to_current_channel,
    remove_queue_item,
    upsert_queue_item,
    AUTH_ERROR,
    PROTECTED_QUEUE_STATUSES,
    UPLOAD_RESULT_UNKNOWN,
    UPLOAD_REJECTED,
    UPLOAD_NOT_STARTED,

    build_upload_review_warnings,
    release_policy_holds,
    release_policy_holds_for_ids,
    filter_bulk_review_items,
    queue_reason_label,
    QUEUE_REASON_LABELS,
    release_rights_holds,
    run_policy_review,
    run_readiness_check,
    run_automation_preflight,
    split_duplicate_review_queue,
    validate_content_review_settings,
    validate_publication_controls,
)

# ════════════════════════════════════════════════════
# CONSTANTS & CONFIG
# ════════════════════════════════════════════════════
BG      = "#0d1117"
CARD    = "#161b22"
PANEL   = "#1c2128"
ACCENT  = "#2f6feb"
BORDER  = "#30363d"
TXT     = "#e6e8eb"
TXT2    = "#9aa4b2"
INP     = "#21262d"
ERR     = "#d1242f"
SUCCESS = "#1a7f37"
WARN    = "#9a6700"
INFO    = "#8b949e"

FB  = ("Segoe UI", 10)
FS  = ("Segoe UI", 12, "bold")
FSM = ("Segoe UI", 9)
FM  = ("Consolas", 10)

from version import APP_VERSION as __version__


def _resolve_app_directory() -> str:
    """مجلد البرنامج وملفات حالته القابلة للكتابة.

    في النسخة المجمّدة (PyInstaller one-dir) يشير ``__file__`` إلى داخل
    مجلد ``_internal`` للمكتبات، فيُحلّ المسار من المنفّذ بدلاً منه —
    وإلا وُضعت config.ini والرموز والإيصالات داخل ``_internal`` وتُجاهل
    نسخة مجلد التثبيت التي يضعها المثبّت.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DIRECTORY = _resolve_app_directory()


def _app_path(path):
    """Resolve relative application files beside the program, not the caller's CWD."""
    value = os.path.expandvars(os.path.expanduser(os.fspath(path)))
    if os.path.isabs(value):
        return os.path.normpath(value)
    return os.path.abspath(os.path.join(APP_DIRECTORY, value))

ERROR_LOG_FILE = _app_path("errors.log")
CONFIG_FILE = _app_path("config.ini")


_FACEBOOK_NETWORK_ROUTE: str | None = None
try:
    config, recovered_config_from = read_config(CONFIG_FILE)
except ConfigRecoveryError as error:
    print(f"توقف التشغيل: {error}")
    raise SystemExit(2) from error
if recovered_config_from and os.path.abspath(recovered_config_from) != os.path.abspath(CONFIG_FILE):
    print(f"استُعيد config.ini من النسخة الاحتياطية {recovered_config_from.name}.")

SCOPES              = [
    "https://www.googleapis.com/auth/youtube.upload",
    # readonly للتحقق من حالة الفيديو/الجدولة بعد الرفع (v4.9)
    "https://www.googleapis.com/auth/youtube.readonly",
]
VIDEO_DIRECTORY     = _app_path(config.get('SETTINGS', 'VIDEO_DIRECTORY', fallback='videos/').strip() or 'videos/')
CLIENT_SECRETS_FILE = _app_path(config.get('SETTINGS', 'CLIENT_SECRETS_FILE', fallback='client_secrets.json').strip() or 'client_secrets.json')
UPLOADED_IDS_FILE   = _app_path("uploaded_ids.txt")
SEEN_IDS_FILE       = _app_path("seen_ids.txt")
PAGES_FILE          = _app_path("pages.json")
ACCOUNTS_FILE       = _app_path("accounts.json")
STATS_FILE          = _app_path("stats.json")
PAGE_STATUS_FILE    = _app_path("page_status.json")
SOURCE_HEALTH_HISTORY_FILE = _app_path("source_health_history.json")
STATE_FILE          = _app_path("state.json")
FAILED_QUEUE_FILE   = _app_path("failed_queue.json")
UPLOAD_RECEIPTS_FILE = _app_path("upload_receipts.json")
UPLOAD_RECEIPTS_ARCHIVE_FILE = _app_path("upload_receipts_archive.json")
# بعد سنة يصبح الإيصال أرشيفاً بارداً؛ منع التكرار النشط يبقى في uploaded_ids.
RECEIPT_ARCHIVE_MAX_AGE_DAYS = 365
HISTORY_FILE        = _app_path("history.jsonl")
HISTORY_MAX_BYTES   = 10_000_000   # تدوير الأرشيف عند 10MB (v4.24)
HISTORY_BACKUPS     = 3
FAILED_QUEUE_MAX_AGE_DAYS = 14    # تقليم عناصر الفشل الأقدم من هذا العمر (v4.24)
CHANNEL_INDEX_FILE  = _app_path("channel_video_index.json")
RIGHTS_MANIFEST_FILE = _app_path("rights_manifest.json")
BRIDGE_REPORTS_FILE = _app_path("bridge_reports.json")
# حد عناصر دورة المحاكاة: غرضها الاختبار السريع لا معالجة القائمة كلها
# (محاكاة حية 2026-12-20 عالجت 128 عنصراً لساعات). 0 في الإعدادات يعني
# بلا حد في CLI الصريح فقط؛ محاكاة الجسر محدودة دائماً من جهة الخادم.
DEFAULT_DRY_RUN_LIMIT = 10
# سقف محاكاة الجسر من جهة الخادم، مطابق لحد التحقق في
# settings_validation (DRY_RUN_LIMIT بين 0 و1000) حتى لا تمرّر قيمة
# config ضخمة كُتبت يدوياً وتجاوزت التحقق.
MAX_BRIDGE_DRY_RUN_LIMIT = 1000
CHANNEL_INDEX_TTL_SECONDS = 24 * 60 * 60
# بعد فشل تحديث فهرس القناة (مثلاً الشبكة مقطوعة) لا تُعاد المحاولة
# لكل عنصر في الدورة؛ تُستخدم النسخة المحلية بهدوء حتى انقضاء هذه المدة.
CHANNEL_INDEX_RETRY_SECONDS = 10 * 60
_channel_index_fail = {"account": "", "at": 0.0}
CLOSE_WAIT_SECONDS  = 5

# الصفحات المحفوظة في المشروع — تُكتب تلقائياً في pages.json عند أول تشغيل
DEFAULT_PAGES = [
    {"url": "https://www.facebook.com/elwataniatvweb/reels/", "name": "الوطنية TV",
     "scroll": 5, "limit": 30, "enabled": True},
    {"url": "https://www.facebook.com/ElwataniaSport/reels/", "name": "الوطنية سبورت",
     "scroll": 5, "limit": 30, "enabled": True},
]

try:
    os.makedirs(VIDEO_DIRECTORY, exist_ok=True)
except (OSError, ValueError) as error:
    # ملف عادي باسم مجلد الفيديو كان يُسقط الاستيراد كله بتتبّع
    # FileExistsError قبل أي تحقق أو إصلاح؛ خطأ نظيف برمز 2 بدل ذلك.
    print(f"توقف التشغيل: تعذر إنشاء مجلد الفيديو {VIDEO_DIRECTORY}: {error}")
    raise SystemExit(2) from error

import ai_client
import notify
from texttools import (AR_STOPWORDS, BIDI_OVERRIDE_CHARS, EDGE_SEPARATORS,
                       FILLER_PATTERNS, HASHTAG_RE, INVALID_TITLE_CHARS,
                       JUNK_STATS, MENTION_RE, SYMBOL_RUN_RE, URL_RE,
                       YOUTUBE_DESCRIPTION_MAX, YOUTUBE_TAGS_MAX, YOUTUBE_TITLE_MAX,
                       _arabic_plural, _clean_title_component,
                       _collapse_symbol_runs, _compose_title_parts,
                       _drop_truncated_brand, _is_unicode_word_char,
                       _name_variants, _remove_hashtags, _truncate_smart,
                       _truncate_suffix_component, _unicode_word_tokens,
                       pick_caption_line,
                       _youtube_tag_cost, build_description, build_title,
                       clean_title, ensure_source_attribution,
                       extract_hashtags, is_generic_title, normalize_generated_title,
                       normalize_youtube_tags, normalize_youtube_title,
                       optimize_title, prepare_public_title, preserve_source_title,
                       sanitize_public_text)

__all__ = [
    "next_publish_time", "peek_publish_time", "commit_publish_time",
    "CHANNEL_LIMIT_REASONS", "FACEBOOK_HOSTS", "NON_RETRYABLE_STATUSES",
    "QUOTA_REASONS", "RETRYABLE_REASONS", "_http_reason", "_http_status",
    "_safe_normalize_channel_url", "classify_upload_error",
    "normalize_channel_url", "order_reels", "reel_id_from_url_any",
    "AR_STOPWORDS", "BIDI_OVERRIDE_CHARS", "EDGE_SEPARATORS",
    "FILLER_PATTERNS", "HASHTAG_RE", "INVALID_TITLE_CHARS", "JUNK_STATS",
    "MENTION_RE", "SYMBOL_RUN_RE", "URL_RE", "YOUTUBE_TAGS_MAX",
    "YOUTUBE_TITLE_MAX", "_arabic_plural", "_clean_title_component",
    "_collapse_symbol_runs", "_compose_title_parts",
    "_drop_truncated_brand", "_http_reason", "_http_status",
    "_is_unicode_word_char", "_name_variants", "_remove_hashtags",
    "_safe_normalize_channel_url", "_truncate_smart", "_truncate_suffix_component",
    "_unicode_word_tokens", "_youtube_tag_cost", "build_description",
    "_ffmpeg_error_detail", "build_overlay_filter", "create_logo_badge",
    "_audio_rms_per_second", "_http_error_reason", "create_thumbnail_preview",
    "cut_shorts_clip", "find_hot_segment", "generate_thumbnail",
    "remove_thumbnail_preview", "render_thumbnail_title_from_base",
    "upload_thumbnail", "THUMB_BUDGET_UNITS",
    "apply_logo_overlay", "ffmpeg_available", "nvenc_available", "LOGO_POSITIONS",
    "SHORTS_MIN_SOURCE",
    "probe_video", "THUMB_CANDIDATE_COUNT", "THUMB_HEIGHT", "THUMB_WIDTH",
    "YOUTUBE_THUMB_MAX_BYTES", "_clean_thumbnail_title", "_draw_thumbnail_title",
    "_extract_thumbnail_candidates", "_fit_thumbnail_lines", "_load_caption_font",
    "_pick_best_frame", "_thumbnail_display_text", "_thumbnail_frame_score",
    "_thumbnail_text_width", "_thumbnail_upload_path", "_thumbnail_uses_raqm",
    "_wrap_text",
    "build_title", "classify_upload_error", "clean_title",
    "ensure_source_attribution", "extract_hashtags", "is_generic_title",
    "normalize_channel_url", "normalize_generated_title", "normalize_youtube_tags",
    "normalize_youtube_title", "optimize_title", "order_reels",
    "prepare_public_title", "reel_id_from_url_any",
    "sanitize_public_text",
]
# لا نكتب ملف errors.log عند تشغيل الاختبارات حتى لا يمتلئ بسجلات وهمية.
if "pytest" not in sys.modules:
    _log_handler = SecureRotatingFileHandler(ERROR_LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    _log_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logging.getLogger().addHandler(secure_log_handler(_log_handler))
logging.getLogger().setLevel(logging.INFO)

# توقيت المحيط الهادئ — حصة يوتيوب تُصفَّر منتصف الليل بهذا التوقيت
try:
    from zoneinfo import ZoneInfo
    PT_TZ = ZoneInfo("America/Los_Angeles")
except Exception as error:
    PT_TZ = None
    PT_TZ_ERROR = redact_sensitive_text(error)
else:
    PT_TZ_ERROR = ""

def pt_now():
    """الوقت الحالي بتوقيت المحيط الهادئ باستخدام قاعدة مناطق زمنية دقيقة."""
    if PT_TZ is None:
        raise RuntimeError("قاعدة America/Los_Angeles غير متاحة؛ ثبّت tzdata ثم أعد التشغيل.") from None
    return datetime.now(PT_TZ)

# ════════════════════════════════════════════════════
# HELPERS — DATA & UTILS
# ════════════════════════════════════════════════════
# يمنع أن يقرأ خيطان إيصالات الرفع ويحفظا نسختين متداخلتين (آخر كاتب يفوز).
_STATE_LOCK = threading.RLock()


def _preserve_corrupt_copy(path):
    """يحفظ نسخة من ملف حالة تالف قبل استبداله، للتشخيص لا للاستخدام."""
    try:
        if not os.path.isfile(path) or os.path.islink(path):
            return None
        if os.path.getsize(path) > 5 * 1024 * 1024:
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = f"{path}.corrupt-{stamp}"
        if os.path.exists(destination):
            return destination
        shutil.copy2(path, destination)
        logging.error("حُفظت نسخة تشخيصية من الملف التالف: %s", os.path.basename(destination))
        return destination
    except OSError:
        return None


def _read_json(path, default, *, expected_type=None, fail_closed=False):
    path = os.fspath(path)
    if not os.path.exists(path):
        return default

    def read_candidate(candidate):
        if os.path.islink(candidate) or not os.path.isfile(candidate):
            raise OSError("state file is not a regular file")
        with open(candidate, "r", encoding="utf-8") as source:
            value = json.load(source)
        if expected_type is not None and not isinstance(value, expected_type):
            raise ValueError("state file has an unexpected structure")
        return value

    try:
        value = read_candidate(path)
        restrict_file_permissions(path)
        return value
    except Exception as primary_error:
        for index in range(1, 4):
            backup = f"{path}.bak{index}"
            try:
                value = read_candidate(backup)
                _write_json(path, value, backup=False)
                logging.warning("استُعيد %s من النسخة الاحتياطية رقم %s", os.path.basename(path), index)
                return value
            except Exception:
                continue
        if fail_closed:
            _preserve_corrupt_copy(path)
            raise RuntimeError(
                f"تعذرت قراءة {os.path.basename(path)}؛ أُوقف التشغيل لحماية البيانات ومنع إعادة الرفع. "
                f"احتفظ بالنسخة المشخَّصة {os.path.basename(path)}.corrupt-* قبل أي إصلاح يدوي."
            ) from primary_error
        _preserve_corrupt_copy(path)
        logging.warning("تعذرت قراءة %s؛ استُخدمت قيمة افتراضية.", os.path.basename(path))
        return default


def _write_json(path, data, *, backup=True):
    path = os.fspath(path)
    if os.path.islink(path):
        raise OSError("refusing to replace a symbolic-link state file")
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    critical_names = {
        "failed_queue.json", "upload_receipts.json", "pages.json", "accounts.json",
        "state.json", "channel_video_index.json",
    }
    if backup and os.path.exists(path):
        if not _backup_json(path) and os.path.basename(path) in critical_names:
            raise OSError("required state backup could not be created")
    fd, temporary_path = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, path)
        restrict_file_permissions(path)
        if os.name == "posix":
            directory_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except Exception:
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise


def _backup_json(path, keep=3):
    path = os.fspath(path)
    if not os.path.isfile(path) or os.path.islink(path) or os.path.getsize(path) <= 0:
        return True
    directory = os.path.dirname(os.path.abspath(path))
    fd, temporary_path = tempfile.mkstemp(
        prefix=f".{os.path.basename(path)}.backup.", suffix=".tmp", dir=directory
    )
    try:
        with open(path, "rb") as source, os.fdopen(fd, "wb") as target:
            shutil.copyfileobj(source, target)
            target.flush()
            os.fsync(target.fileno())
        restrict_file_permissions(temporary_path)
        for index in range(keep - 1, 0, -1):
            src, dst = f"{path}.bak{index}", f"{path}.bak{index + 1}"
            if os.path.islink(src) or os.path.islink(dst):
                raise OSError("state backup is a symbolic link")
            if os.path.exists(src):
                os.replace(src, dst)
                restrict_file_permissions(dst)
        first_backup = f"{path}.bak1"
        if os.path.islink(first_backup):
            raise OSError("state backup is a symbolic link")
        os.replace(temporary_path, first_backup)
        restrict_file_permissions(first_backup)
        return True
    except OSError:
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        logging.warning("تعذر إنشاء نسخة احتياطية لملف %s.", os.path.basename(path))
        return False


def _harden_secret_file(path, log_cb=None):
    """يقيّد أذونات الملفات السرية ونسخها الاحتياطية على POSIX."""
    if os.name != "posix":
        return
    base_path = os.fspath(path)
    paths = [base_path, *(f"{base_path}.bak{index}" for index in range(1, 4))]
    for secret_path in paths:
        if not os.path.isfile(secret_path):
            continue
        try:
            os.chmod(secret_path, 0o600)
            if log_cb and secret_path == base_path:
                log_cb(f"ضُبطت أذونات {os.path.basename(secret_path)} (600).")
        except OSError as error:
            logging.debug("تعذر ضبط أذونات %s: %s", secret_path, error)

def load_accounts():
    accounts = _read_json(ACCOUNTS_FILE, ["account1"], expected_type=list, fail_closed=True)
    if any(not isinstance(account, str) or not account.strip() for account in accounts):
        raise RuntimeError("accounts.json contains invalid entries; no upload was started.")
    return accounts or ["account1"]

def save_accounts(accounts):
    if not isinstance(accounts, list) or any(not isinstance(account, str) or not account.strip() for account in accounts):
        raise ValueError("قائمة الحسابات غير صالحة.")
    _write_json(ACCOUNTS_FILE, accounts)

ID_FILE_MAX_ENTRIES = 100_000   # سقف ملفات المعرفات قبل تقليم الأقدم (v4.48.5)
_ID_SET_CACHE = {}
_ID_SET_CACHE_STAMPS = {}


def _trim_id_file(path, max_entries=ID_FILE_MAX_ENTRIES):
    """يقلم ملف المعرفات احتفاظاً بأحدث السجلات عند تجاوز السقف."""
    try:
        # كل سطر سجل يحتاج بايتين على الأقل (حرف + سطر جديد)؛ ما دون هذا الحجم
        # لا يمكن أن يتجاوز السقف أصلًا، فنكتفي بالعودة دون قراءة الملف.
        if not os.path.exists(path) or os.path.getsize(path) < max_entries * 2:
            return
        with open(path, "r", encoding="utf-8") as source:
            lines = [line for line in source if line.strip()]
        if len(lines) <= max_entries:
            return
        kept = lines[-max_entries:]
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as target:
                target.writelines(kept)
                target.flush()
                os.fsync(target.fileno())
            restrict_file_permissions(tmp)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    except OSError:
        logging.exception("تعذر تقليم ملف المعرفات %s", os.path.basename(path))


def _id_file_stamp(path):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _load_id_set(path):
    if not os.path.exists(path):
        _ID_SET_CACHE.pop(path, None)
        _ID_SET_CACHE_STAMPS.pop(path, None)
        return set()
    if os.path.islink(path):
        raise RuntimeError(f"{os.path.basename(path)} is a symbolic link; no upload was started.")
    restrict_file_permissions(path)
    stamp = _id_file_stamp(path)
    cached = _ID_SET_CACHE.get(path)
    # An external edit (mtime/size change) must invalidate the cache,
    # or seen/uploaded IDs go stale forever.
    if cached is not None and stamp is not None \
            and _ID_SET_CACHE_STAMPS.get(path) == stamp:
        return set(cached)
    try:
        with open(path, "r", encoding="utf-8") as source:
            values = {line.strip() for line in source if line.strip()}
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f"Could not read {os.path.basename(path)}; no upload was started.") from error
    if any("\n" in value or "\r" in value for value in values):
        raise RuntimeError(f"{os.path.basename(path)} contains invalid records; no upload was started.")
    _ID_SET_CACHE[path] = frozenset(values)
    _ID_SET_CACHE_STAMPS[path] = _id_file_stamp(path)
    return set(values)

def _append_id(path, vid):
    value = str(vid or "").strip()
    if not value or "\n" in value or "\r" in value:
        raise ValueError("معرّف السجل فارغ أو غير صالح.")
    if value in _load_id_set(path):
        return False
    try:
        with open_private_append(path) as output:
            output.write(f"{value}\n")
            output.flush()
            os.fsync(output.fileno())
    except OSError as error:
        raise RuntimeError(f"Could not securely update {os.path.basename(path)}.") from error
    cached = _ID_SET_CACHE.get(path)
    _ID_SET_CACHE[path] = frozenset((cached or set()) | {value})
    _ID_SET_CACHE_STAMPS[path] = _id_file_stamp(path)
    _trim_id_file(path)
    # Trimming rewrites the file; drop the cache so the next load re-reads.
    if _id_file_stamp(path) != _ID_SET_CACHE_STAMPS.get(path):
        _ID_SET_CACHE.pop(path, None)
        _ID_SET_CACHE_STAMPS.pop(path, None)
    return True

def load_uploaded_ids():
    return _load_id_set(UPLOADED_IDS_FILE)

def save_uploaded_id(video_id):
    _append_id(UPLOADED_IDS_FILE, video_id)


_RECEIPTS_COMPACTED = False


def _maybe_compact_receipts():
    """أرشفة الإيصالات القديمة مرة واحدة في كل تشغيل، لا في كل دورة."""
    global _RECEIPTS_COMPACTED
    if _RECEIPTS_COMPACTED:
        return
    _RECEIPTS_COMPACTED = True
    try:
        compact_upload_receipts()
    except Exception:
        logging.exception("تعذر أرشفة إيصالات الرفع القديمة؛ استُمر التشغيل بالسجل الكامل")


def _clear_shorts_marker(shorts_source_id, failed_q=None):
    """يحذف علامة Shorts من قائمة الانتظار بعد نتيجة محسومة.

    When the cycle's live failed_q is passed, the marker is removed from
    that list (and saved with the whole remainder) instead of reloading
    from disk — a disk reload + save would erase unprocessed items and
    the cycle's final save would resurrect/erase the marker.
    """
    try:
        if failed_q is not None:
            updated = remove_queue_item(failed_q, shorts_source_id)
            if updated != list(failed_q):
                failed_q[:] = updated
                save_failed_queue(failed_q)
            return
        queue = load_failed_queue()
        updated = remove_queue_item(queue, shorts_source_id)
        if updated != queue:
            save_failed_queue(updated)
    except Exception:
        logging.exception("تعذر حذف علامة Shorts %s من قائمة الانتظار", shorts_source_id)


def is_shorts_marker(item):
    """مدخل Shorts في قائمة الانتظار علامة مطابقة لا مصدر كشط."""
    if not isinstance(item, dict):
        return False
    return bool(item.get("shorts_of")) or str(item.get("id") or "").endswith("_shorts")


def _active_uploaded_ids(receipts, uploaded_ids):
    """يعيد (المرفوع فعلاً، المرفوض) من سجل الإيصالات.

    فيديو رفضه YouTube بعد القبول يبقى في ``uploaded_ids.txt``؛ اعتباره
    «مرفوعاً» كان يحذفه من قائمة الإعادة في الدورة التالية نهائياً.
    """
    rejected = {
        source_id for source_id, record in (receipts or {}).items()
        if isinstance(record, dict) and record.get("status") == "rejected"
    }
    return set(uploaded_ids or set()) - rejected, rejected


def load_upload_receipts(path=None):
    path = UPLOAD_RECEIPTS_FILE if path is None else path
    store = _read_json(
        path,
        {"schema_version": 1, "receipts": {}},
        expected_type=dict,
        fail_closed=True,
    )
    if store.get("schema_version") != 1 or not isinstance(store.get("receipts"), dict):
        raise RuntimeError("upload_receipts.json has an unsupported or invalid structure; no upload was started.")
    receipts = {}
    for source_id, record in store["receipts"].items():
        if not isinstance(source_id, str) or not source_id.strip() or not isinstance(record, dict):
            raise RuntimeError("upload_receipts.json contains an invalid receipt; no upload was started.")
        video_id = extract_youtube_video_id(str(record.get("youtube_id") or ""))
        if video_id is None or record.get("source_id") != source_id:
            raise RuntimeError("upload_receipts.json contains an invalid receipt; no upload was started.")
        receipts[source_id] = dict(record)
    return receipts


def load_archived_receipts(path=None):
    """أرشيف الإيصالات البارد؛ فشله لا يوقف التشغيل (ليس مرجع منع التكرار)."""
    path = UPLOAD_RECEIPTS_ARCHIVE_FILE if path is None else path
    store = _read_json(path, {"schema_version": 1, "receipts": {}}, expected_type=dict)
    receipts = store.get("receipts") if isinstance(store, dict) else None
    if not isinstance(receipts, dict):
        logging.warning("ملف أرشيف الإيصالات غير صالح؛ عُومل كفارغ.")
        return {}
    return {key: dict(value) for key, value in receipts.items() if isinstance(value, dict)}


def _receipt_timestamp(record):
    raw = str((record or {}).get("confirmed_at") or (record or {}).get("rejected_at") or "")
    try:
        moment = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def compact_upload_receipts(
    *, max_age_days=RECEIPT_ARCHIVE_MAX_AGE_DAYS, now=None, path=None, archive_path=None
):
    """ينقل الإيصالات الأقدم من سنة إلى أرشيف منفصل. يعيد عدد المنقول.

    الملف النشط كان ينمو سجلاً لكل رفع ويُعاد قراءته ونسخه بالكامل عند كل
    رفع. منع التكرار النشط يبقى في uploaded_ids.txt.
    """
    if max_age_days <= 0:
        return 0
    path = UPLOAD_RECEIPTS_FILE if path is None else path
    archive_path = UPLOAD_RECEIPTS_ARCHIVE_FILE if archive_path is None else archive_path
    receipts = load_upload_receipts(path)
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=max_age_days)
    kept, moved = {}, {}
    for source_id, record in receipts.items():
        stamped = _receipt_timestamp(record)
        if stamped is not None and stamped < cutoff:
            moved[source_id] = record
        else:
            kept[source_id] = record
    if not moved:
        return 0
    archive = load_archived_receipts(archive_path)
    for source_id, record in moved.items():
        existing = archive.get(source_id)
        if existing is None:
            archive[source_id] = record
            continue
        # إعادة الرفع: الإيصال الأحدث يحلّ محل الأقدم، وإلا اختفى
        # الإيصال الجديد من الملفين معاً عند التقليم الثاني.
        moved_stamp = _receipt_timestamp(record)
        existing_stamp = _receipt_timestamp(existing)
        if moved_stamp is not None and (existing_stamp is None or moved_stamp > existing_stamp):
            archive[source_id] = record
    # الأرشيف أولاً ثم تقليم النشط: إن فشلت كتابة الأرشيف (قرص ممتلئ،
    # صلاحيات) تبقى الإيصالات في الملف النشط ولا تُفقد من الملفين معاً.
    _write_json(archive_path, {"schema_version": 1, "receipts": archive})
    save_upload_receipts(kept, path)
    logging.info("أُرشف %d إيصال رفع أقدم من %d يوماً", len(moved), max_age_days)
    return len(moved)


def save_upload_receipts(receipts, path=None):
    path = UPLOAD_RECEIPTS_FILE if path is None else path
    if not isinstance(receipts, dict):
        raise ValueError("سجل إيصالات YouTube غير صالح.")
    validated = {}
    video_ids = set()
    for source_id, record in receipts.items():
        source = str(source_id or "").strip()
        if not source or not isinstance(record, dict):
            raise ValueError("سجل إيصالات YouTube يحتوي مدخلاً غير صالح.")
        video_id = extract_youtube_video_id(str(record.get("youtube_id") or ""))
        if video_id is None or record.get("source_id") != source or video_id in video_ids:
            raise ValueError("سجل إيصالات YouTube يحتوي معرّفاً غير صالح أو مكرراً.")
        video_ids.add(video_id)
        validated[source] = dict(record)
    _write_json(path, {"schema_version": 1, "receipts": validated})


def persist_upload_receipt(source_id, youtube_video_id, *, account="", url="", page="", title="", path=None):
    path = UPLOAD_RECEIPTS_FILE if path is None else path
    source = str(source_id or "").strip()
    video_id = extract_youtube_video_id(str(youtube_video_id or ""))
    if not source or video_id is None:
        raise ValueError("لا يمكن حفظ إيصال رفع بلا معرّف مصدر ومعرّف YouTube صالح.")
    with _STATE_LOCK:
        return _persist_upload_receipt_locked(source, video_id, path, account, url, page, title)


def _persist_upload_receipt_locked(source, video_id, path, account, url, page, title):
    receipts = load_upload_receipts(path)
    existing = receipts.get(source)
    if existing:
        if existing.get("youtube_id") == video_id:
            return existing, False
        if existing.get("status") == "rejected":
            # فيديو رفضه YouTube بعد القبول: إعادة المحاولة اليدوية بعد إصلاح
            # السبب يجب ألا تصطدم بإيصال ميت.
            receipts.pop(source, None)
        else:
            raise RuntimeError("يوجد إيصال مختلف للمصدر نفسه؛ لا تُعد الرفع قبل المطابقة اليدوية.")
    if any(record.get("youtube_id") == video_id for record in receipts.values()):
        raise RuntimeError("معرّف YouTube مرتبط بمصدر آخر؛ أُوقف حفظ الإيصال منعاً للتكرار.")
    record = {
        "source_id": source,
        "youtube_id": video_id,
        "account": str(account or "")[:120],
        "url": str(url or "")[:2048],
        "page": str(page or "")[:240],
        "title": str(title or "")[:100],
        "status": "uploaded",
        "confirmed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    receipts[source] = record
    save_upload_receipts(receipts, path)
    return record, True


def mark_upload_receipt_rejected(youtube_video_id, reason="", path=None):
    """يعلّم إيصالاً «مرفوضاً» بعد أن يقبل YouTube الطلب ثم يرفض المعالجة."""
    path = UPLOAD_RECEIPTS_FILE if path is None else path
    video_id = extract_youtube_video_id(str(youtube_video_id or ""))
    if video_id is None:
        raise ValueError("معرّف YouTube غير صالح لتعليم الإيصال كمرفوض.")
    with _STATE_LOCK:
        return _mark_upload_receipt_rejected_locked(video_id, reason, path)


def _mark_upload_receipt_rejected_locked(video_id, reason, path):
    receipts = load_upload_receipts(path)
    changed = False
    for record in receipts.values():
        if record.get("youtube_id") == video_id:
            record["status"] = "rejected"
            record["rejected_reason"] = str(reason or "")[:200]
            record["rejected_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            changed = True
    if changed:
        save_upload_receipts(receipts, path)
    return changed

def load_seen_ids():
    """معرّفات استُنفدت محاولاتها — لا تُعاد معالجتها أبداً."""
    return _load_id_set(SEEN_IDS_FILE)

def save_seen_id(video_id):
    _append_id(SEEN_IDS_FILE, video_id)

def _non_negative_int(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def load_stats():
    stats = _read_json(STATS_FILE, {}, expected_type=dict)
    for key in ("total_uploaded", "total_failed", "total_downloaded", "cycles"):
        stats[key] = _non_negative_int(stats.get(key))
    daily = stats.get("daily")
    if not isinstance(daily, dict):
        # setdefault لا يصلح النوع: {"daily": null} كان يُسقط أول رفع ناجح.
        daily = {}
    daily["date"] = str(daily.get("date") or "")[:20]
    daily["uploaded"] = _non_negative_int(daily.get("uploaded"))
    stats["daily"] = daily
    return stats

def save_stats(stats):
    _write_json(STATS_FILE, stats)


def _is_valid_facebook_status_url(value):
    return safe_facebook_page_url(value) is not None


def _clean_page_status_records(records):
    if not isinstance(records, dict):
        return {}
    cleaned = {}
    for url, record in records.items():
        if not isinstance(url, str) or not _is_valid_facebook_status_url(url) or not isinstance(record, dict):
            continue
        normalized = clean_source_status_record(record)
        if normalized is not None:
            cleaned[url.strip()[:2048]] = normalized
    if len(cleaned) > 500:
        cleaned = dict(sorted(cleaned.items(), key=lambda item: item[1]["time"])[-500:])
    return cleaned


def load_page_status(path=PAGE_STATUS_FILE):
    # ذاكرة عرض فقط: تلفها يكلف إعادة رسم، ولا يجوز أن يمنع بدء التطبيق.
    return _clean_page_status_records(_read_json(path, {}, expected_type=dict))


def save_page_status(records, path=PAGE_STATUS_FILE):
    _write_json(path, _clean_page_status_records(records))


def load_source_health_history(path=SOURCE_HEALTH_HISTORY_FILE):
    """Load only bounded daily aggregates; a damaged history never blocks startup."""
    return clean_source_health_history(_read_json(path, {}, expected_type=dict))


def save_source_health_history(history, path=SOURCE_HEALTH_HISTORY_FILE):
    """Persist privacy-preserving health aggregates without rotating backups."""
    _write_json(path, clean_source_health_history(history), backup=False)


def bump_daily_uploads(stats):
    today = pt_now().date().isoformat()
    daily = stats.get("daily")
    if not isinstance(daily, dict):
        daily = {"date": today, "uploaded": 0}
    if daily.get("date") != today:
        daily["date"], daily["uploaded"] = today, 0
    daily["uploaded"] = _non_negative_int(daily.get("uploaded")) + 1
    stats["daily"] = daily

def _normalize_state(state):
    """Coerce known nested state fields to their schema; never crash.

    A hand-edited/corrupt state.json with e.g. {"ai_cache": [...]} or
    {"title_fingerprints": {...}} used to crash the cycle mid-item.
    Unknown keys are preserved untouched.
    """
    if not isinstance(state, dict):
        return {}
    state = dict(state)
    for key in ("title_fingerprints", "content_sha256"):
        value = state.get(key)
        if value is not None:
            state[key] = ([str(v) for v in value if isinstance(v, (str, int, float))]
                          if isinstance(value, list) else [])
    frames = state.get("video_frame_fingerprints")
    if frames is not None:
        cleaned = []
        if isinstance(frames, list):
            for entry in frames:
                if isinstance(entry, dict) and isinstance(entry.get("frames"), list):
                    cleaned.append(entry)
        state["video_frame_fingerprints"] = cleaned
    cache = state.get("ai_cache")
    if cache is not None:
        state["ai_cache"] = (
            {str(k): v for k, v in cache.items() if isinstance(v, dict)}
            if isinstance(cache, dict) else {})
    stats = state.get("video_stats")
    if stats is not None and not isinstance(stats, dict):
        state["video_stats"] = {}
    for key in ("next_publish_at", "youtube_uploads_date",
                "last_summary_date"):
        value = state.get(key)
        if value is not None and not isinstance(value, str):
            state[key] = str(value) if isinstance(value, (int, float)) else ""
    if "youtube_uploads_used" in state:
        state["youtube_uploads_used"] = _non_negative_int(
            state.get("youtube_uploads_used"))
    return state


def load_state():
    return _normalize_state(
        _read_json(STATE_FILE, {}, expected_type=dict, fail_closed=True))

def save_state(state):
    _write_json(STATE_FILE, state)

def load_failed_queue():
    """عناصر فشلت وستُعاد محاولتها في الدورات القادمة."""
    items = _read_json(FAILED_QUEUE_FILE, [], expected_type=list, fail_closed=True)
    if any(
        not isinstance(item, dict)
        or not str(item.get("id") or "").strip()
        or not str(item.get("url") or "").strip()
        for item in items
    ):
        raise RuntimeError("failed_queue.json contains invalid entries; no upload was started.")
    normalized = []
    for item in items:
        entry = dict(item)
        # "3" في attempts كان يجعل أول فشل يرفع TypeError فتعلق الدورة عليه.
        if "attempts" in entry:
            entry["attempts"] = _non_negative_int(entry.get("attempts"))
        if "failed_at" in entry:
            try:
                entry["failed_at"] = float(entry["failed_at"])
                if not math.isfinite(entry["failed_at"]):
                    entry.pop("failed_at", None)
            except (TypeError, ValueError):
                entry.pop("failed_at", None)
        # Wrong-type scalar fields (dict/list from a hand edit) crash
        # string handling deep in the cycle; coerce/drop them on load.
        for field in ("id", "url", "page", "title_hint", "last_error",
                      "upload_title", "upload_account", "upload_privacy",
                      "scheduled_for", "shorts_of", "failure_reason",
                      "upload_error"):
            if field in entry and not isinstance(entry[field], str):
                value = entry[field]
                entry[field] = (str(value) if isinstance(
                    value, (int, float)) and not isinstance(value, bool)
                    else "")
        if "duration" in entry:
            duration = _known_duration(entry)
            if duration is None:
                entry.pop("duration", None)
            else:
                entry["duration"] = duration
        entry.pop("retry", None)
        normalized.append(entry)
    return deduplicate_queue_items(normalized)

def save_failed_queue(items):
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("قائمة إعادة المحاولة غير صالحة؛ لم تُحفظ.")
    _write_json(FAILED_QUEUE_FILE, deduplicate_queue_items(items))

def _rotate_history_if_needed(max_bytes=10_000_000, backups=3):
    """يدوّر الأرشيف عند تجاوز الحد بدل أن ينمو بلا سقف (مثل errors.log)."""
    try:
        if not os.path.exists(HISTORY_FILE) or os.path.getsize(HISTORY_FILE) < max_bytes:
            return
        for i in range(backups - 1, 0, -1):
            src, dst = f"{HISTORY_FILE}.bak{i}", f"{HISTORY_FILE}.bak{i + 1}"
            if os.path.exists(src):
                shutil.move(src, dst)
        shutil.move(HISTORY_FILE, f"{HISTORY_FILE}.bak1")
    except OSError:
        logging.exception("تعذر تدوير ملف الأرشيف")


_HISTORY_LOCK = threading.Lock()


def append_history(record):
    """أرشيف دائم لكل عملية (سطر JSON لكل حدث) مع دوران تلقائي."""
    record = dict(record)
    record.setdefault("ts", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    for key in ("url", "error", "title", "caption", "previous_title"):
        if isinstance(record.get(key), str):
            record[key] = redact_sensitive_text(record[key])[:2000]
    def _sanitize(value):
        if isinstance(value, float):
            return value if math.isfinite(value) else str(value)
        if isinstance(value, dict):
            return {str(k): _sanitize(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_sanitize(v) for v in value]
        if isinstance(value, (str, int, bool, type(None))):
            return value
        return str(value)[:500]

    record = _sanitize(record)
    line = json.dumps(record, ensure_ascii=False, allow_nan=False,
                      default=str) + "\n"
    with _HISTORY_LOCK:
        _rotate_history_if_needed()
        try:
            with open_private_append(HISTORY_FILE) as output:
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(output.fileno(), msvcrt.LK_LOCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(output.fileno(), fcntl.LOCK_EX)
                except (OSError, ImportError):
                    pass
                output.write(line)
                output.flush()
                os.fsync(output.fileno())
            return True
        except OSError:
            logging.exception("تعذرت الكتابة في ملف الأرشيف")
            return False


_HISTORY_CAPTION_MAX = 1000
_HISTORY_CAPTION_KEYS = ("caption", "source_caption", "title_hint",
                         "source_title", "original_title", "description",
                         "desc")


def _source_caption_for_history(item, video_data=None):
    """تسمية المصدر لحفظها في سجل الرفع، محدودة ومنقّحة من الأسرار.

    بلا هذه التسمية تصبح أداة إعادة عنونة العدّادات ميتة عملياً:
    السجلات الحقيقية لم تحمل أي تسمية فلا عنوان مقترح أبداً.
    الأولوية لتسمية العنصر الملتقطة من المصدر، ثم بيانات الفيديو؛
    القيم العامة (عدّاد/نص واجهة) تُتخطى بحثاً عن تسمية حقيقية.
    """
    for source in (item, video_data):
        if not isinstance(source, dict):
            continue
        for key in _HISTORY_CAPTION_KEYS:
            value = str(source.get(key) or "").strip()
            if not value or is_generic_title(value):
                continue
            return redact_sensitive_text(value)[:_HISTORY_CAPTION_MAX].strip()
    return ""


def prune_failed_queue(items, max_age_days=14):
    """يحذف من قائمة الفشل العناصر الأقدم من العمر المسموح؛ عناوين ميتة لا تعود للدوران."""
    if not isinstance(items, list) or max_age_days <= 0:
        return items
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).timestamp()
    kept, dropped = [], []
    for item in items:
        ts = item.get("failed_at")
        try:
            moment = float(ts)
            stale = math.isfinite(moment) and moment < cutoff
        except (TypeError, ValueError):
            stale = False
        if stale and item.get("last_error") not in PROTECTED_QUEUE_STATUSES:
            dropped.append(item)
        else:
            kept.append(item)
    for item in dropped:
        archived = append_history({"source_id": item.get("id", ""), "url": item.get("url", ""),
                                   "page": item.get("page", ""), "status": "expired",
                                   "error": f"تجاوز عمر {max_age_days} يوماً في قائمة الفشل"})
        if not archived:
            kept.append(item)
    if dropped and len(kept) < len(items):
        logging.info("أُسقطت %d عنصراً منتهياً بعد حفظها في الأرشيف", len(items) - len(kept))
    return kept

def _bounded_int(value, default, low, high):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(number, high))


def _normalize_page_entry(entry):
    """مدخل صفحة صالح فقط؛ يُسقط ما لا يصلح بدل إسقاط التشغيل لاحقاً."""
    if not isinstance(entry, dict):
        return None
    url = safe_facebook_page_url(str(entry.get("url") or "").strip())
    if not url:
        return None
    return {
        **entry,
        "url": url,
        "enabled": bool(entry.get("enabled", True)),
        "name": str(entry.get("name") or "")[:200],
        "scroll": _bounded_int(entry.get("scroll", 5), 5, 1, 100),
        "limit": _bounded_int(entry.get("limit", 30), 30, 1, 100),
    }


def load_pages():
    """الصفحات المخزنة؛ الافتراضيات تُزرع مرة واحدة عند غياب الملف فقط.

    القائمة الفارغة قرار مشغّل (حذف كل الصفحات)؛ إحياء صفحات افتراضية مكانها
    كان يعيد الكشط والرفع من صفحات حذفها صاحبها.
    """
    stored = _read_json(PAGES_FILE, None, expected_type=list, fail_closed=True)
    if stored is None:
        pages = [_normalize_page_entry(dict(item)) for item in DEFAULT_PAGES]
        pages = [page for page in pages if page]
        try:
            save_pages(pages)
        except OSError:
            logging.exception("تعذر حفظ pages.json")
        return pages

    pages = []
    dropped = 0
    for item in stored:
        page = _normalize_page_entry(item)
        if page is None:
            dropped += 1
            continue
        pages.append(page)
    if dropped:
        logging.warning("أُسقطت %d صفحة غير صالحة من pages.json", dropped)
        try:
            save_pages(pages)
        except OSError:
            logging.exception("تعذر إعادة كتابة pages.json بعد التنظيف")
    return pages

def save_pages(pages):
    _write_json(PAGES_FILE, pages)

def disk_free_gb():
    try:
        return round(shutil.disk_usage(VIDEO_DIRECTORY).free / (1024**3), 2)
    except Exception:
        return 0.0

def reel_id_from_url(url):
    return facebook_media_id(url) or str(url or "").strip()

def _known_duration(item):
    try:
        duration = float(item.get("duration") or 0)
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def sort_shorts_first(items):
    """القصيرة أولاً عند معرفة المدة؛ المجهولة أخيراً، والترتيب ثابت.

    Age-weighted: an item waiting >1 day advances ahead of fresh items,
    and each additional day of waiting advances it further (age tier is
    the primary key), so fresh shorts can never starve a long/unknown
    item until the age prune deletes it. Within one age tier the
    shortest known duration still goes first. Reordering only: rights,
    review and dedupe gates run on every item wherever it lands.
    """
    now = time.time()

    def key(it):
        try:
            failed_at = float(it.get("failed_at") or 0)
        except (TypeError, ValueError):
            failed_at = 0.0
        age_days = (now - failed_at) / 86400.0 if failed_at > 0 else 0.0
        tier = int(age_days) if age_days > 1 else 0
        duration = _known_duration(it)
        return (-tier,
                0 if duration is not None else 1,
                duration or 0.0)

    return sorted(items, key=key)

def filter_new_reels(links, uploaded_ids, seen_ids, queued_ids):
    """يوحّد صيغ روابط فيسبوك ويستبعد العناصر التي رُفعت أو دخلت الطابور سابقاً."""
    fresh, seen_here = [], set()
    for link in links:
        raw = link if isinstance(link, dict) else {"url": link}
        canonical_url = canonicalize_facebook_video_url(str(raw.get("url") or ""))
        if not canonical_url:
            continue
        reel_id = reel_id_from_url(canonical_url)
        if not reel_id or reel_id in seen_here:
            continue
        seen_here.add(reel_id)
        if reel_id in uploaded_ids or reel_id in seen_ids or reel_id in queued_ids:
            continue
        entry = {
            "url": canonical_url,
            "id": reel_id,
            "title_hint": str(raw.get("title_hint") or "").strip()[:300],
        }
        duration = _known_duration(raw)
        if duration is not None:
            entry["duration"] = duration
        fresh.append(entry)
    return fresh

def cookies_arg(settings):
    """يعيد مسار ملف الكوكيز إن كانت الميزة مفعّلة والملف موجوداً، وإلا None."""
    if not settings.get("cookies_enabled"):
        return None
    path = (settings.get("cookies_file") or "").strip()
    if not path:
        return None
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(APP_DIRECTORY, path)
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return None
    _harden_secret_file(path)
    return path


def facebook_cookie_fingerprint(path):
    if not path:
        return None
    try:
        stat = os.stat(path)
        status = inspect_facebook_cookies(path)
    except (OSError, UnicodeError, ValueError):
        return None
    return (
        os.path.normcase(os.path.abspath(path)),
        stat.st_mtime_ns,
        stat.st_size,
        bool(status.get("has_active_session_pair")),
    )


def refresh_facebook_cookie_settings(settings, config_path=None):
    latest = configparser.ConfigParser(interpolation=None)
    path = config_path or os.path.join(APP_DIRECTORY, "config.ini")
    try:
        latest.read(path, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return settings
    try:
        settings["cookies_enabled"] = latest.getboolean(
            "STUDIO", "COOKIES_ENABLED", fallback=settings.get("cookies_enabled", False)
        )
    except (configparser.Error, ValueError):
        pass
    settings["cookies_file"] = latest.get(
        "STUDIO", "COOKIES_FILE", fallback=settings.get("cookies_file", "cookies.txt")
    )
    return settings

# ════════════════════════════════════════════════════
# CONTENT DEDUP — منع رفع نفس المقطع من صفحتين
# ════════════════════════════════════════════════════
def content_fingerprint(title):
    """بصمة عنوان عربية موحدة تتجاهل التشكيل وعلامات الترقيم."""
    text = unicodedata.normalize("NFKC", (title or "").casefold())
    text = "".join(char for char in text if not unicodedata.category(char).startswith("M"))
    return "".join(char for char in text if char.isalnum())

def is_duplicate_content(title, threshold=0.90, lookback=600):
    """يقارن العنوان بآخر العناوين التي رفعها هذا المشروع."""
    from difflib import SequenceMatcher
    fingerprint = content_fingerprint(title)
    if not fingerprint or is_generic_title(title):
        return False
    state = load_state()
    exact_only = len(fingerprint) < 10
    for previous in state.get("title_fingerprints", [])[-lookback:]:
        if fingerprint == previous:
            return True
        if exact_only:
            continue
        if SequenceMatcher(None, fingerprint, previous, autojunk=False).ratio() >= threshold:
            return True
    return False

def file_sha256(path, chunk_size=1024 * 1024):
    """بصمة محتوى دقيقة للملف، تقرأه على دفعات حتى لا تستهلك الذاكرة."""
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()

def is_known_media_hash(digest):
    if not digest:
        return False
    return digest in load_state().get("content_sha256", [])

def _youtube_duration_seconds(value):
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value or "")
    if not match:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds

def fetch_channel_video_index(youtube, account_key="", force=False, log_cb=None):
    """يبني فهرساً مخزناً مؤقتاً لعناوين فيديوهات القناة ومددها عبر YouTube Data API."""
    cached = _read_json(CHANNEL_INDEX_FILE, {}, expected_type=dict)
    if not isinstance(cached, dict):
        cached = {}
    raw_videos = cached.get("videos")
    cached_videos = [video for video in raw_videos if isinstance(video, dict)] if isinstance(raw_videos, list) else []
    cached_account = str(cached.get("account_key", ""))
    same_cached = bool(cached_videos) and cached_account == str(account_key)
    try:
        age = time.time() - float(cached.get("fetched_at", 0) or 0)
    except (TypeError, ValueError):
        age = CHANNEL_INDEX_TTL_SECONDS + 1
    if not force and same_cached and age < CHANNEL_INDEX_TTL_SECONDS:
        return cached_videos
    if (not force and same_cached
            and _channel_index_fail["account"] == str(account_key)
            and 0 <= time.time() - _channel_index_fail["at"] < CHANNEL_INDEX_RETRY_SECONDS):
        return [dict(video, _stale_index=True) for video in cached_videos]

    try:
        channel_response = youtube.channels().list(
            part="snippet,contentDetails", mine=True, maxResults=1
        ).execute()
        channels = channel_response.get("items", [])
        if not channels:
            raise RuntimeError("لم يعثر YouTube على قناة للحساب الحالي")
        channel = channels[0]
        channel_id = channel.get("id", "")
        uploads_id = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        if not uploads_id:
            raise RuntimeError("تعذر العثور على قائمة فيديوهات القناة")

        entries = {}
        page_token = None
        while True:
            response = youtube.playlistItems().list(
                part="snippet,contentDetails", playlistId=uploads_id,
                maxResults=50, pageToken=page_token
            ).execute()
            for item in response.get("items", []):
                snippet = item.get("snippet", {})
                video_id = (item.get("contentDetails", {}).get("videoId")
                            or snippet.get("resourceId", {}).get("videoId"))
                title = snippet.get("title", "")
                if video_id and title and title.casefold() not in {"deleted video", "private video"}:
                    entries[video_id] = {
                        "video_id": video_id,
                        "title": title,
                        "published_at": item.get("contentDetails", {}).get("videoPublishedAt")
                                        or snippet.get("publishedAt", ""),
                        "duration": None,
                    }
            page_token = response.get("nextPageToken")
            if not page_token:
                break

        video_ids = list(entries)
        for offset in range(0, len(video_ids), 50):
            batch = video_ids[offset:offset + 50]
            details = youtube.videos().list(
                part="contentDetails", id=",".join(batch), maxResults=50
            ).execute()
            for item in details.get("items", []):
                if item.get("id") in entries:
                    entries[item["id"]]["duration"] = _youtube_duration_seconds(
                        item.get("contentDetails", {}).get("duration", "")
                    )

        result = {
            "account_key": str(account_key),
            "channel_id": channel_id,
            "channel_title": channel.get("snippet", {}).get("title", ""),
            "fetched_at": time.time(),
            "videos": list(entries.values()),
        }
        _channel_index_fail.update({"account": "", "at": 0.0})
        _write_json(CHANNEL_INDEX_FILE, result)
        if log_cb:
            log_cb(f"فُحص سجل القناة: {len(entries)} فيديوً للمقارنة مع المحتوى الجديد.")
        return result["videos"]
    except Exception as error:
        if _is_definitive_youtube_auth_failure(error):
            # Dead credentials must reach the caller so it can trip the
            # youtube_auth_required breaker; serving the stale index
            # here hid the failure and watch mode looped undiagnosed.
            # Not recorded in _channel_index_fail: after re-auth the
            # next cycle must retry the API immediately.
            raise
        if same_cached:
            _channel_index_fail.update({"account": str(account_key), "at": time.time()})
            if log_cb:
                log_cb("تعذر تحديث سجل القناة؛ استُخدمت النسخة المحلية المحفوظة.")
            logging.warning("تعذر تحديث سجل فيديوهات القناة: %s", error)
            return [dict(video, _stale_index=True) for video in cached_videos]
        raise

def find_channel_title_matches(title, duration, channel_videos, threshold=0.90, limit=3):
    """يعيد أقرب العناوين في القناة؛ التطابق عنواني ولا يثبت تطابق ملف الفيديو."""
    from difflib import SequenceMatcher
    fingerprint = content_fingerprint(title)
    if not fingerprint or is_generic_title(title):
        return []
    exact_only = len(fingerprint) < 10
    matches = []
    for video in channel_videos or []:
        previous = content_fingerprint(video.get("title", ""))
        if not previous:
            continue
        score = SequenceMatcher(None, fingerprint, previous, autojunk=False).ratio()
        if exact_only:
            if fingerprint != previous:
                continue
        elif score < threshold and fingerprint != previous:
            continue
        previous_duration = video.get("duration")
        delta = None
        if duration is not None and previous_duration is not None:
            try:
                delta = abs(float(duration) - float(previous_duration))
            except (TypeError, ValueError):
                delta = None
        # عنوانان متشابهان بمدة مختلفة جداً هما حلقتان لا نسخة مكررة؛
        # كان الفارق يُحسب للعرض فقط فتُحجب الحلقة الجديدة إلى الأبد.
        if delta is not None and delta > max(5.0, 0.15 * float(duration)):
            continue
        matches.append({
            "video_id": video.get("video_id", ""),
            "title": video.get("title", ""),
            "published_at": video.get("published_at", ""),
            "duration": previous_duration,
            "similarity": round(score, 3),
            "duration_delta": round(delta, 1) if delta is not None else None,
        })
    # تشابه أعلى أولاً، ثم أقرب مدة، ثم ما لا مدة له في الآخر.
    return sorted(
        matches,
        key=lambda item: (
            -item["similarity"],
            item["duration_delta"] is None,
            item["duration_delta"] or 0.0,
        ),
    )[:limit]

def should_pause_for_unverified_channel(dedupe_enabled, review_enabled, index_verified):
    return bool(dedupe_enabled and not review_enabled and not index_verified)

def remember_content(title, media_hash=None, frame_fingerprint=None, video_id=None, duration=None):
    """يحفظ بصمات المحتوى بعد نجاح الرفع."""
    state = load_state()
    fingerprint = "" if is_generic_title(title) else content_fingerprint(title)
    fingerprints = state.get("title_fingerprints", [])
    if fingerprint:
        # القاعدة ">= 10" تخصّ المقارنة التقريبية فقط؛ إسقاط البصمات القصيرة
        # كان يجعل فرع التطابق الحرفي في is_duplicate_content غير قابل للوصول.
        fingerprints.append(fingerprint)
        state["title_fingerprints"] = fingerprints[-2000:]
    hashes = state.get("content_sha256", [])
    if media_hash:
        hashes.append(media_hash)
        state["content_sha256"] = list(dict.fromkeys(hashes))[-2000:]
    frames = list(frame_fingerprint or [])
    if frames:
        saved = state.get("video_frame_fingerprints", [])
        if not isinstance(saved, list):
            saved = []
        saved.append({
            "video_id": str(video_id or ""),
            "title": str(title or ""),
            "duration": duration,
            "frames": frames,
        })
        state["video_frame_fingerprints"] = saved[-2000:]
    save_state(state)

LEGACY_DEFAULT_QUOTA_UNITS = 10000
LEGACY_UPLOAD_COST_UNITS = 1600
# حصة مشروع Google الافتراضية 10,000 وحدة يومياً، وvideos.insert يكلّف 1,600،
# فالسقف الحقيقي 6 رفعات. الحد المحلي 100 كان لا يتدخل أبداً قبل أن يرفض
# YouTube الطلب السابع برسالة حصة مربكة.
DEFAULT_DAILY_UPLOAD_LIMIT = LEGACY_DEFAULT_QUOTA_UNITS // LEGACY_UPLOAD_COST_UNITS


def _legacy_quota_to_upload_limit(value):
    try:
        units = max(1, int(value))
    except (TypeError, ValueError):
        return DEFAULT_DAILY_UPLOAD_LIMIT
    return max(1, units // LEGACY_UPLOAD_COST_UNITS)


def _daily_upload_limit_from_config(cfg):
    try:
        if cfg.has_option("SETTINGS", "DAILY_UPLOAD_LIMIT"):
            value = cfg.getint("SETTINGS", "DAILY_UPLOAD_LIMIT")
        else:
            legacy_units = cfg.getint("SETTINGS", "DAILY_QUOTA", fallback=LEGACY_DEFAULT_QUOTA_UNITS)
            return _legacy_quota_to_upload_limit(legacy_units)
    except (ValueError, configparser.Error):
        return DEFAULT_DAILY_UPLOAD_LIMIT
    return max(1, value)


# ════════════════════════════════════════════════════
# QUOTA MANAGER — حصة الرفع المشتركة لمشروع Google Cloud
# ════════════════════════════════════════════════════
_QUOTA_LOCK = threading.RLock()


class QuotaManager:
    """يتتبع طلبات videos.insert في عداد واحد مشترك بين حسابات OAuth للمشروع.

    Every operation re-reads state from disk under a shared lock and
    merges (max) instead of trusting a stale in-memory copy, so two
    managers/processes cannot lose each other's registrations. The
    stored date never moves backwards: a future-dated state (clock
    rollback) keeps its date and count rather than resetting quota.
    """

    COST_UPLOAD = 1

    def __init__(self, daily_limit=DEFAULT_DAILY_UPLOAD_LIMIT, log_cb=None, account=""):
        try:
            self.daily_limit = max(1, int(daily_limit))
        except (TypeError, ValueError):
            self.daily_limit = DEFAULT_DAILY_UPLOAD_LIMIT
        self.log_cb = log_cb
        self.account = account
        self._k_used = "youtube_uploads_used"
        self._k_date = "youtube_uploads_date"
        self.date = ""
        self.used = 0
        with _QUOTA_LOCK:
            state = load_state()
            today = pt_now().date().isoformat()
            if self._k_used in state and self._k_date in state:
                self._merge_disk_locked(state, today)
            else:
                migrated = self._migrate_legacy_usage(state, today)
                self.date = today
                self.used = migrated
                if migrated and self.log_cb:
                    self.log_cb(f"نُقل عداد الرفع السابق إلى الحصة المشتركة: {migrated} / {self.daily_limit}")
            self._persist_locked()

    @staticmethod
    def _valid_date(value):
        text = str(value or "")
        return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else ""

    def _merge_disk_locked(self, state, today):
        """Merge disk state into memory; date/used only move forward."""
        disk_date = self._valid_date(state.get(self._k_date))
        disk_used = _non_negative_int(state.get(self._k_used))
        latest = max(today, self.date or "", disk_date)
        if latest == disk_date and disk_date:
            # Disk is at least as new as memory: adopt its count, but
            # never drop registrations this instance already made today.
            self.used = max(disk_used,
                            self.used if self.date == disk_date else 0)
        elif latest == today and today > (self.date or "") and today > disk_date:
            # Genuinely a new day everywhere: reset.
            self.used = 0
            if self.date and self.log_cb:
                self.log_cb("بدأ يوم جديد بتوقيت المحيط الهادئ — صُفّر عداد الرفع للمشروع")
        # else: memory date is the latest; keep memory count.
        self.date = latest
        return state

    def _sync_locked(self):
        today = pt_now().date().isoformat()
        return self._merge_disk_locked(load_state(), today)

    @staticmethod
    def _migrate_legacy_usage(state, today):
        migrated = 0
        for used_key, value in state.items():
            if used_key == "quota_used":
                date_key = "quota_date"
            elif used_key.startswith("quota_used_"):
                date_key = "quota_date_" + used_key[len("quota_used_"):]
            else:
                continue
            if state.get(date_key) != today:
                continue
            try:
                old_units = max(0, int(value))
            except (TypeError, ValueError):
                continue
            # التقريب للأعلى كان يخترع رفعاً كاملاً من بقايا 500 وحدة.
            migrated += old_units // LEGACY_UPLOAD_COST_UNITS
        return migrated

    def _persist_locked(self):
        # Re-read before writing so other keys / a newer quota state
        # written by another manager are never clobbered backwards.
        state = load_state()
        disk_date = self._valid_date(state.get(self._k_date))
        if disk_date > self.date:
            self.date = disk_date
            self.used = max(self.used, _non_negative_int(state.get(self._k_used)))
        elif disk_date == self.date:
            self.used = max(self.used, _non_negative_int(state.get(self._k_used)))
        state[self._k_date] = self.date
        state[self._k_used] = self.used
        save_state(state)

    def _persist(self):
        with _QUOTA_LOCK:
            self._persist_locked()

    def _refresh(self):
        with _QUOTA_LOCK:
            self._sync_locked()
            self._persist_locked()

    @staticmethod
    def _count(count):
        try:
            return max(1, int(count))
        except (TypeError, ValueError):
            return 1

    def can_afford(self, count=1):
        with _QUOTA_LOCK:
            self._sync_locked()
            return self.used + self._count(count) <= self.daily_limit

    def register(self, count=1):
        with _QUOTA_LOCK:
            self._sync_locked()
            self.used += self._count(count)
            self._persist_locked()

    def refund(self, count=1):
        """يعيد مقعداً حُجز لرفع لم يبدأ فعلياً."""
        with _QUOTA_LOCK:
            self._sync_locked()
            self.used = max(0, self.used - self._count(count))
            # Persist directly: _persist_locked max-merges with disk and
            # would undo the refund, so write the refunded value while
            # still refusing to move the date backwards.
            state = load_state()
            disk_date = self._valid_date(state.get(self._k_date))
            if disk_date > self.date:
                # A newer day appeared after sync; its count is not ours
                # to refund against.
                self.date = disk_date
                self.used = _non_negative_int(state.get(self._k_used))
            state[self._k_date] = self.date
            state[self._k_used] = self.used
            save_state(state)

    def mark_exhausted(self):
        with _QUOTA_LOCK:
            self._sync_locked()
            self.used = max(self.used, self.daily_limit)
            self._persist_locked()

    def seconds_until_reset(self):
        now = pt_now()
        nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
        return max(60, int(nxt.timestamp() - now.timestamp()))

# ════════════════════════════════════════════════════
# GEMINI AI — تحسين المحتوى بالذكاء الاصطناعي مع تدوير المفاتيح
# ════════════════════════════════════════════════════
AI_KEYS_FILE = _app_path("ai_keys.json")
# ════════════════════════════════════════════════════
# AI — Gemini (منطق العميل معزول في ai_client.py)
# ════════════════════════════════════════════════════
from ai_client import (AI_STYLES, GEMINI_MODELS, METADATA_PROMPT_VERSION,
                       _extract_json, _iso_in_past, ai_ping_key)

def load_ai_keys():
    """كل عنصر: {key, exhausted_until (ISO أو ''), last_error}."""
    return ai_client.load_ai_keys(AI_KEYS_FILE, _read_json)

def save_ai_keys(keys):
    """Persist AI keys; failure is logged, never fatal to a cycle."""
    try:
        ai_client.save_ai_keys(keys, AI_KEYS_FILE, _write_json,
                               harden=_harden_secret_file)
        return True
    except Exception:
        logging.exception("تعذر حفظ مفاتيح Gemini؛ تستمر الدورة دون حفظ حالة المفاتيح")
        return False

def ai_mark_exhausted(keys, index, reason=""):
    ai_client.ai_mark_exhausted(keys, index, reason, AI_KEYS_FILE, _write_json,
                                harden=_harden_secret_file)

def gemini_keys_health_check(log_cb=None, timeout=5):
    """فحص صحة مفاتيح Gemini: الميت يُعلَّم ويُتخطى للجلسة، بلا قيم مفاتيح."""
    try:
        return ai_client.gemini_keys_health(
            load_ai_keys(), timeout=timeout, log_cb=log_cb)
    except Exception:
        logging.exception("تعذر فحص صحة مفاتيح Gemini")
        return {"total": 0, "valid": 0, "dead": 0, "exhausted": 0,
                "unknown": 0, "statuses": []}


def gemini_generate(prompt, model, log_cb=None, max_tokens=700):
    """يولّد نصاً عبر Gemini مع تدوير المفاتيح تلقائياً عند نفاد الحصة.

    يعيد (النص، المفاتيح المحدّثة) أو (None، المفاتيح) إذا استُنفدت كلها.
    """
    try:
        return ai_client.gemini_generate(
            prompt, model, AI_KEYS_FILE, _read_json, _write_json,
            log_cb=log_cb, max_tokens=max_tokens, harden=_harden_secret_file)
    except Exception:
        # Includes save_ai_keys failures inside ai_client: AI metadata is
        # optional, a key-store write error must not kill the cycle.
        logging.exception("تعذر توليد بيانات Gemini؛ تستمر الدورة بنص المصدر")
        if log_cb:
            log_cb("تعذر توليد بيانات Gemini؛ سيُستخدم نص المصدر.")
        return None, []

def ai_generate_metadata(raw_title, raw_desc, page_name, duration, model,
                         style_name, log_cb=None, performance_hint="", transcript_text="",
                         preserve_title=False):
    """يسأل Gemini عن بيانات الفيديو، ويعيد عنواناً/وصفاً/وسوماً منظّفة.

    ``preserve_title=True`` (الوضع الافتراضي) يعني ألا يُطلب عنوان جديد
    أصلاً: لا تُهدر رموز على نص لن يُستخدم، ولا يغري النموذج بإعادة صياغة
    عنوان المصدر.
    """
    # عنوان عام مثل "Video" أو "Reel" لا يُمرَّر للنموذج كأنه عنوان حقيقي؛
    # يُستنتج من الوصف/التفريغ بدلاً من إعادة صياغة نص واجهة فيسبوك.
    prompt_title = "" if is_generic_title(str(raw_title or "")) else str(raw_title or "")
    prompt = ai_client.build_metadata_prompt(
        prompt_title,
        str(raw_desc or ""),
        str(page_name or ""),
        duration,
        style_name,
        performance_hint=performance_hint,
        transcript_text=transcript_text,
        preserve_title=preserve_title,
    )
    text, _keys = gemini_generate(prompt, model, log_cb, max_tokens=900)
    data = _extract_json(text or "")
    if not isinstance(data, dict):
        if log_cb:
            log_cb("أعاد الذكاء الاصطناعي رداً غير قابل للقراءة؛ سيُستخدم نص المصدر.")
        return None

    title = ""
    if not preserve_title:
        title = normalize_generated_title(
            ai_client.clean_generated_title_text(data.get("title"), page_names=page_name)
        )
        if not title or is_generic_title(title):
            # عنوان سيئ لا يُسقط وصفاً ووسوماً جيدين؛ الدورة تعود إلى
            # تحسين القواعد للعنوان بينما تبقى بقية البيانات مفيدة.
            if log_cb:
                log_cb("أعاد الذكاء الاصطناعي عنواناً فارغاً أو عاماً؛ سيُستخدم تحسين القواعد للعنوان.")
            title = ""

    description = ai_client.clean_generated_description(data.get("description"),
                                                        page_names=page_name)
    tags = ai_client.clean_generated_tags(data.get("tags"), page_names=page_name)
    if not description and not tags:
        return None
    return {"title": title, "description": description, "tags": tags}

# ════════════════════════════════════════════════════
# TELEGRAM — إشعارات اختيارية (المنطق معزول في notify.py)
# ════════════════════════════════════════════════════
from notify import send_telegram


def send_cycle_summary(ctx, settings, stats, log_cb=None):
    notify.send_cycle_summary(ctx, settings, stats, log_cb, send=send_telegram)

# ════════════════════════════════════════════════════
# BRIDGE — تقارير وتحكم آمن عبر Tailscale (المنطق معزول في bridge.py)
# ════════════════════════════════════════════════════
# الخادم يستمع على 127.0.0.1 فقط ويقف خلف `tailscale serve` (HTTPS على
# اسم MagicDNS). لا نقطة رفع حي ولا كتابة إعدادات ولا تحكم ببوابة الحقوق:
# القراءة (حالة/تقارير) + فحص جاهزية + دورة محاكاة قسرية فقط.

_bridge_server = None
_bridge_server_key = None
# Set only by an explicit --bridge (force_enable) start in this process:
# the token provider then authenticates even when BRIDGE.ENABLED=false,
# instead of denying every request (or worse, running unauthenticated).
_bridge_force_enabled = False
_bridge_state_lock = threading.Lock()
_bridge_dry_run_active = False
# تقدم الدورة الجارية لعرضه في /status: مرحلة وفهرس وآخر سطر سجل منقّح.
# قراءة فقط — لا نقطة تحكم جديدة، ولا أسرار (التنقيح عند الكتابة).
_cycle_progress = None


def _set_cycle_progress(phase=None, index=None, total=None, last_log=None,
                        started=False):
    global _cycle_progress
    with _bridge_state_lock:
        if started or _cycle_progress is None:
            _cycle_progress = {
                "phase": phase or "starting",
                "index": index or 0,
                "total": total or 0,
                "last_log": "",
                "started_at": bridge_module.utc_now_iso(),
            }
        if phase is not None:
            _cycle_progress["phase"] = phase
        if index is not None:
            _cycle_progress["index"] = index
        if total is not None:
            _cycle_progress["total"] = total
        if last_log is not None:
            _cycle_progress["last_log"] = redact_sensitive_text(last_log)[:200]


def _clear_cycle_progress():
    global _cycle_progress
    with _bridge_state_lock:
        _cycle_progress = None


def _cycle_progress_payload():
    with _bridge_state_lock:
        return dict(_cycle_progress) if _cycle_progress else None


def bridge_settings_from_config(cfg=None):
    """يقرأ إعدادات الجسر من قسم [BRIDGE] مع افتراضيات آمنة (معطّل)."""
    cfg = cfg if cfg is not None else config
    try:
        enabled = cfg.getboolean("BRIDGE", "ENABLED", fallback=False)
    except (ValueError, configparser.Error):
        enabled = False
    try:
        port = cfg.getint("BRIDGE", "PORT", fallback=bridge_module.DEFAULT_PORT)
    except (ValueError, configparser.Error):
        port = bridge_module.DEFAULT_PORT
    try:
        autostart = cfg.getboolean("BRIDGE", "AUTOSTART", fallback=False)
    except (ValueError, configparser.Error):
        autostart = False
    try:
        token = cfg.get("BRIDGE", "TOKEN", fallback="").strip()
    except (ValueError, configparser.Error):
        token = ""
    return {"enabled": bool(enabled), "port": port, "token": token,
            "autostart": bool(autostart)}


def _config_bool(section, key, fallback=False):
    try:
        return config.getboolean(section, key, fallback=fallback)
    except (ValueError, configparser.Error):
        return fallback


def _config_int(section, key, fallback=0):
    try:
        return config.getint(section, key, fallback=fallback)
    except (ValueError, configparser.Error):
        return fallback


def dry_run_limit_from_settings(settings, *, bridge=False):
    """حد عناصر المحاكاة الفعّال؛ 0 يعني بلا حد (CLI الصريح فقط).

    محاكاة الجسر محدودة دائماً: قيمة 0 أو سالبة في الإعدادات تعود إلى
    الافتراضي، وقيمة ضخمة تُقصّ إلى MAX_BRIDGE_DRY_RUN_LIMIT، وجسم
    طلب الجسر لا يصل إلى هنا أصلاً فلا يستطيع رفع الحد.
    """
    try:
        limit = int(settings.get("dry_run_limit", DEFAULT_DRY_RUN_LIMIT))
    except (TypeError, ValueError):
        limit = DEFAULT_DRY_RUN_LIMIT
    if bridge:
        if limit <= 0:
            return DEFAULT_DRY_RUN_LIMIT
        return min(limit, MAX_BRIDGE_DRY_RUN_LIMIT)
    return max(0, limit)


# ─── تشغيل الجسر تلقائياً عند تسجيل الدخول (Windows، اختياري) ───
# مفتاح Run في HKCU: بلا صلاحية مسؤول، للمستخدم الحالي فقط، ويشغّل
# `--bridge-autostart-run` وحده (لا واجهة ولا دورات). هذا الوضع مميّز
# عن `--bridge` اليدوي: يحترم BRIDGE.ENABLED وBRIDGE.AUTOSTART معاً
# ويخرج بهدوء إن لم يكونا مفعّلين، فتسجيل قديم باقٍ في Run لا يعيد
# تشغيل جسر عطّله المستخدم. حد أمان الجسر كما هو: استماع محلي ورمز قوي.
BRIDGE_AUTOSTART_VALUE = "facbock-yo-bridge"
BRIDGE_AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def bridge_autostart_command():
    """أمر تشغيل الجسر عند تسجيل الدخول كما يُسجَّل في مفتاح Run."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --bridge-autostart-run'
    script = os.path.join(APP_DIRECTORY, "fb_youtube_uploader_v49_pro.py")
    return f'"{sys.executable}" "{script}" --bridge-autostart-run'


def set_bridge_autostart(enabled):
    """يسجّل/يحذف تشغيل الجسر عند تسجيل الدخول؛ يعيد (نجاح، رسالة).

    Windows فقط؛ غيره no-op برسالة واضحة. لا يلمس إعدادات الجسر نفسها:
    التفعيل والرمز يبقيان شرط البدء عند كل تشغيل.
    """
    if os.name != "nt":
        return False, "التشغيل التلقائي للجسر متاح على Windows فقط."
    try:
        import winreg
    except ImportError:
        return False, "تعذر الوصول إلى سجل Windows (winreg غير متاح)."
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, BRIDGE_AUTOSTART_KEY, 0,
                winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, BRIDGE_AUTOSTART_VALUE, 0,
                                  winreg.REG_SZ, bridge_autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, BRIDGE_AUTOSTART_VALUE)
                except FileNotFoundError:
                    pass
    except OSError as error:
        return False, f"تعذر تحديث تشغيل الجسر التلقائي في سجل Windows: {error}"
    if enabled:
        return True, "سيبدأ الجسر تلقائياً عند تسجيل الدخول إلى Windows."
    return True, "أُلغي تشغيل الجسر التلقائي عند تسجيل الدخول."


def bridge_autostart_registered_command():
    """قيمة Run الفعلية المسجلة حالياً، أو None إن لم توجد قيمة.

    القيمة الفارغة تُعاد كما هي (وجودها تسجيل قديم يجب حذفه/إصلاحه)،
    وNone تعني غياب القيمة أو تعذّر قراءتها أو نظاماً غير Windows.
    """
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, BRIDGE_AUTOSTART_KEY, 0,
                winreg.KEY_QUERY_VALUE) as key:
            value, _kind = winreg.QueryValueEx(key, BRIDGE_AUTOSTART_VALUE)
        return str(value)
    except (ImportError, OSError):
        return None


def bridge_autostart_registered():
    """هل القيمة المسجلة هي أمر التشغيل التلقائي الحالي نفسه؟

    قيمة غير فارغة بمسار قديم/منقول أو بالأمر اليدوي `--bridge` ليست
    تسجيلاً صحيحاً: تُعدّ غير مسجلة حتى تُعاد كتابتها بالأمر الحالي.
    """
    return bridge_autostart_registered_command() == bridge_autostart_command()


def sync_bridge_autostart(log_cb=None):
    """يطابق تسجيل التشغيل التلقائي مع الإعدادات المحفوظة.

    يُسجَّل فقط إن كان الجسر مفعّلاً والتشغيل التلقائي مفعّلاً معاً؛
    إطفاء أيٍّ منهما يحذف التسجيل فلا يبدأ جسر معطّل عند تسجيل الدخول.
    القيمة الفعلية تُقارن بالأمر الحالي: مسار قديم/منقول يُعاد كتابته
    عند بقاء التشغيل مطلوباً، ويُحذف عند إطفائه ولو لم يطابق الأمر.
    """
    settings = bridge_settings_from_config()
    wanted = bool(settings["enabled"] and settings["autostart"])
    actual = bridge_autostart_registered_command()
    if wanted and actual == bridge_autostart_command():
        return True, ""
    if not wanted and actual is None:
        return True, ""
    ok, message = set_bridge_autostart(wanted)
    if log_cb and message:
        log_cb(message if ok else f"تنبيه: {message}")
    return ok, message


def _bridge_history_videos(since_epoch):
    """نتائج الفيديوهات من history.jsonl منذ بدء الدورة (أفضل جهد)."""
    videos = []
    try:
        with open(HISTORY_FILE, encoding="utf-8") as source:
            lines = source.readlines()[-500:]
    except OSError:
        return videos
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        try:
            stamp = datetime.fromisoformat(str(entry.get("ts") or ""))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp.timestamp() < since_epoch - 1:
                continue
        except ValueError:
            continue
        video = {
            "title": entry.get("title", ""),
            "status": entry.get("status", ""),
            "page": entry.get("page", ""),
        }
        youtube_id = str(entry.get("youtube_id") or "").strip()
        if youtube_id and extract_youtube_video_id(youtube_id) == youtube_id:
            video["youtube_url"] = f"https://youtu.be/{youtube_id}"
        if entry.get("error"):
            video["error"] = entry["error"]
        videos.append(video)
    return videos[-bridge_module.MAX_REPORT_VIDEOS:]


def record_bridge_cycle_report(ctx, settings, stats, cycle_started_epoch):
    """يحفظ تقرير الدورة للجسر؛ فشله لا يكسر الدورة أبداً."""
    try:
        quota = ctx.get("quota") if isinstance(ctx, dict) else None
        report = {
            "started_at": datetime.fromtimestamp(
                cycle_started_epoch, timezone.utc).isoformat(timespec="seconds"),
            "finished_at": bridge_module.utc_now_iso(),
            "dry_run": bool(settings.get("dry_run")),
            "counts": {
                "uploaded": stats.get("up_count", 0),
                "failed": stats.get("fail_count", 0),
                "pending": stats.get("pending", 0),
                "dry_run": stats.get("dry_count", 0),
            },
            "quota": {
                "used": getattr(quota, "used", 0),
                "limit": getattr(quota, "daily_limit", 0),
            },
            "videos": _bridge_history_videos(cycle_started_epoch),
            "errors": [],
        }
        bridge_module.record_cycle_report(BRIDGE_REPORTS_FILE, report)
    except Exception:
        logging.exception("تعذر تسجيل تقرير دورة الجسر")


_config_reload_lock = threading.Lock()
_config_reload_error = ""


def _reload_config_fresh():
    """يعيد قراءة config.ini من القرص ويحدّث النسخة العامة، قراءة فقط.

    طلبات الجسر (حالة/جاهزية/محاكاة) ترى تعديلات الإعدادات دون إعادة
    تشغيل العملية: مسار الشعار والصفحات والحدود تُقرأ طازجة كل طلب.
    تغيير [BRIDGE] ENABLED/PORT/TOKEN ما زال يتطلب إعادة تشغيل الجسر
    لأن مقبس الاستماع والرمز يُثبَّتان عند بدء الخادم.

    إعادة التحميل لا تكتب أبداً: ملف مفقود/فارغ/تالف يُبقي النسخة
    السابقة في الذاكرة مع تحذير، ولا يُسترد من .bak1 ولا تُمسّ
    بايتات config.ini — طلب GET /status لا يغيّر شيئاً على القرص.
    الاسترداد من النسخ الاحتياطية يبقى لقراءة بدء التشغيل فقط.
    """
    cfg, _error = _reload_config_fresh_checked()
    return cfg


def _reload_config_fresh_checked():
    """Reload config; return (cfg, error). On error cfg is the stale copy
    and error is non-empty — security-sensitive callers (bridge token)
    must fail closed instead of trusting the stale copy."""
    global config, _config_reload_error
    with _config_reload_lock:
        try:
            cfg = read_config_strict(CONFIG_FILE)
        except Exception as error:
            _config_reload_error = redact_sensitive_text(str(error))[:200]
            logging.warning(
                "تعذر إعادة قراءة config.ini (%s)؛ أبقي الإعدادات السابقة "
                "دون أي تعديل على الملف.",
                redact_sensitive_text(str(error))[:200],
            )
            return config, _config_reload_error
        _config_reload_error = ""
        config = cfg
        return cfg, ""


def _queue_alert_threshold(cfg=None):
    """حد تنبيه القائمة: 0 إطفاء صريح، وغير الصالح يعود للافتراضي 200.

    قيمة سالبة أو غير رقمية لا تطفئ التنبيه بصمت، وقيمة ضخمة تُقصّ
    إلى 100000 (حد التحقق في settings_validation).
    """
    cfg = cfg or config
    try:
        value = cfg.getint("SETTINGS", "QUEUE_ALERT_THRESHOLD", fallback=200)
    except Exception:
        return 200
    if value < 0:
        return 200
    return min(value, 100000)


def _duplicate_review_count():
    try:
        return sum(1 for item in load_failed_queue()
                   if item.get("last_error") == "duplicate_review_required")
    except Exception:
        return None


def _bridge_token_strong(token):
    """Rotated tokens must meet the same bar as at startup: >=24 chars,
    printable ASCII without spaces. Anything weaker is treated as
    revoked/denied, never accepted as a live credential."""
    text = str(token or "").strip()
    return (len(text) >= 24
            and all(0x21 <= ord(char) <= 0x7E for char in text))


def _bridge_token_provider():
    cfg, reload_error = _reload_config_fresh_checked()
    if reload_error:
        # Fail closed: a config that cannot be re-read may have revoked
        # or rotated the token; the stale in-memory copy must not
        # keep authenticating.
        return ""
    try:
        enabled = cfg.getboolean("BRIDGE", "ENABLED", fallback=False)
    except Exception:
        return ""
    if not enabled and not _bridge_force_enabled:
        return ""
    try:
        token = cfg.get("BRIDGE", "TOKEN", fallback="").strip()
    except Exception:
        return ""
    return token if _bridge_token_strong(token) else ""


def _bridge_status_payload(is_busy_cb=None):
    """حالة آمنة للقراءة: بلا أسرار ولا مسارات اعتماد ولا قيم إعدادات حساسة."""
    cfg = _reload_config_fresh()
    try:
        queue_size = len(load_failed_queue())
    except Exception:
        queue_size = None
    try:
        totals = load_stats()
    except Exception:
        totals = {}
    reports = bridge_module.load_cycle_reports(BRIDGE_REPORTS_FILE, 1)
    last_cycle = None
    if reports:
        latest = reports[0]
        last_cycle = {
            "finished_at": latest.get("finished_at", ""),
            "dry_run": latest.get("dry_run", False),
            "counts": latest.get("counts", {}),
        }
    progress = _cycle_progress_payload()
    busy = _bridge_dry_run_active or progress is not None
    if is_busy_cb is not None:
        try:
            busy = busy or bool(is_busy_cb())
        except Exception:
            pass
    try:
        dry_run_flag = cfg.getboolean("SETTINGS", "DRY_RUN", fallback=False)
    except (ValueError, configparser.Error):
        dry_run_flag = False
    try:
        review_flag = cfg.getboolean("STUDIO", "REVIEW_BEFORE_UPLOAD", fallback=True)
    except (ValueError, configparser.Error):
        review_flag = True
    return {
        "app": "facbock.yo",
        "version": __version__,
        "cycle_running": bool(busy),
        "queue_size": queue_size,
        "dry_run": bool(dry_run_flag),
        "rights_gate_mode": (
            cfg.get("STUDIO", "RIGHTS_GATE_MODE", fallback="strict").strip()[:32] or "strict"
        ).lower(),
        "config_reload_error": _config_reload_error,
        "duplicate_review_count": _duplicate_review_count(),
        "review_before_upload": bool(review_flag),
        "totals": {
            "uploaded": totals.get("total_uploaded", 0),
            "failed": totals.get("total_failed", 0),
            "cycles": totals.get("cycles", 0),
        },
        "last_cycle": last_cycle,
        "progress": progress,
        "queue_alert": bool(
            _queue_alert_threshold(cfg) > 0
            and queue_size is not None
            and queue_size > _queue_alert_threshold(cfg)
        ),
    }


def _bridge_preflight_payload():
    """فحص الجاهزية نفسه الذي يشغّله --preflight، بصيغة منظمة منقّحة."""
    settings = build_cli_settings(_reload_config_fresh())
    code, report, errors = _collect_cli_preflight(settings)
    return {
        "ok": code == 0,
        "code": code,
        "errors": [redact_sensitive_text(error)[:500] for error in errors],
        "report": redact_sensitive_text(report)[:4000],
    }


def _make_console_logger(cli_logger):
    """سجلّ دورة يكتب في automation.log دائماً ويطبع إن أمكن.

    عملية خلفية بلا stdout صالح (خدمة/مهمة مجدولة/جسر) تجعل print
    يرفع OSError؛ يجب ألا يقتل ذلك عامل الدورة بصمت (حدث فعلياً في
    محاكاة الجسر 2026-12-20). الكتابة في الملف هي الأساس.
    """
    def log(msg, replace_last=False):
        msg = redact_sensitive_text(msg)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            print(f"[{stamp}] {msg}", flush=True)
        except (OSError, ValueError):
            pass
        cli_logger.info("%s", msg)
    return log


def _bridge_dry_run_action(is_busy_cb=None):
    """يبدأ دورة محاكاة واحدة قسرية؛ يعيد (حالة HTTP، حمولة).

    DRY_RUN يُفرض هنا في الخادم بعد بناء الإعدادات من config.ini؛ جسم
    الطلب لا يصل إلى هنا أصلاً، فلا يستطيع تعطيل المحاكاة أو تغيير
    بوابة الحقوق أو أي إعداد. بوابة الحقوق تبقى كما هي في الإعدادات.
    """
    global _bridge_dry_run_active
    with _bridge_state_lock:
        if _bridge_dry_run_active:
            return 409, {"error": "cycle_already_running"}
        if is_busy_cb is not None:
            try:
                if is_busy_cb():
                    return 409, {"error": "cycle_already_running"}
            except Exception:
                pass
        try:
            probe = AutomationRunLock(
                os.path.join(APP_DIRECTORY, ".automation.lock")).acquire()
        except AutomationAlreadyRunning:
            return 409, {"error": "cycle_already_running"}
        except Exception:
            logging.exception("تعذر فحص قفل التشغيل قبل محاكاة الجسر")
            return 500, {"error": "internal"}
        probe.release()
        _bridge_dry_run_active = True

    def worker():
        global _bridge_dry_run_active
        try:
            # build_cli_settings clamps numeric settings to safe ranges,
            # so a hand-edited extreme value cannot hang the dry-run.
            settings = build_cli_settings(_reload_config_fresh())
            settings["dry_run"] = True
            settings["dry_run_limit"] = dry_run_limit_from_settings(
                settings, bridge=True)
            settings["review_before_upload"] = False
            settings["cli_mode"] = True
            pages = [p for p in load_pages() if p.get("enabled", True)]
            if not pages:
                logging.warning("محاكاة الجسر: لا توجد صفحات مفعّلة في pages.json")
                return
            shim = object.__new__(App)
            shim._stop = threading.Event()
            shim._uiq = _CLIEventSink()
            shim._logq = queue.Queue()
            shim.stats = load_stats()
            shim._last_rights_form = None
            shim._run_review_count = 0
            cli_logger = _configure_cli_logger()

            shim._log = _make_console_logger(cli_logger)
            App._worker(shim, pages, settings, watch_mode=False)
        except Exception:
            logging.exception("فشلت دورة محاكاة الجسر")
        finally:
            with _bridge_state_lock:
                _bridge_dry_run_active = False

    threading.Thread(target=worker, daemon=True, name="facbock-bridge-dry-run").start()
    return 202, {"accepted": True, "dry_run": True,
                 "detail": "بدأت دورة محاكاة واحدة؛ النتيجة في /reports/latest عند اكتمالها."}


def sync_bridge_server(is_busy_cb=None, log_cb=None, force_enable=False):
    """يبدأ/يوقف/يعيد تشغيل الجسر ليطابق الإعدادات؛ يعيد (الخادم، الخطأ).

    معطّل افتراضياً، ويرفض البدء برمز قصير. إعادة النداء بالإعدادات نفسها
    لا تفعل شيئاً؛ أي تغيير في التفعيل/المنفذ/الرمز يعيد التشغيل.
    """
    global _bridge_server, _bridge_server_key, _bridge_force_enabled
    settings = bridge_settings_from_config()
    enabled = bool(settings["enabled"] or force_enable)
    # Token rotation/disable revokes via token_provider on every
    # request, so the key no longer needs the token (no restart, and
    # the separate autostart process revokes too).
    key = (enabled, settings["port"], bool(force_enable))
    with _bridge_state_lock:
        _bridge_force_enabled = bool(force_enable and enabled)
        if _bridge_server is not None and _bridge_server.running and key == _bridge_server_key:
            return _bridge_server, None
        if _bridge_server is not None:
            _bridge_server.stop()
            _bridge_server = None
            _bridge_server_key = None
        if not enabled:
            _bridge_force_enabled = False
            return None, None
        errors = bridge_module.bridge_config_errors(True, settings["port"], settings["token"])
        if errors:
            return None, "؛ ".join(errors)
        server = bridge_module.BridgeServer(
            token=settings["token"],
            port=settings["port"],
            status_provider=lambda: _bridge_status_payload(is_busy_cb),
            preflight_runner=_bridge_preflight_payload,
            dry_run_runner=lambda: _bridge_dry_run_action(is_busy_cb),
            reports_path=BRIDGE_REPORTS_FILE,
            log_cb=log_cb,
            token_provider=_bridge_token_provider,
        )
        try:
            server.start()
        except OSError as error:
            return None, f"تعذر بدء جسر التقارير على المنفذ {settings['port']}: {error}"
        _bridge_server = server
        _bridge_server_key = key
        return server, None


def stop_bridge_server():
    global _bridge_server, _bridge_server_key, _bridge_force_enabled
    with _bridge_state_lock:
        _bridge_force_enabled = False
        if _bridge_server is not None:
            _bridge_server.stop()
            _bridge_server = None
            _bridge_server_key = None

# ════════════════════════════════════════════════════
# HELPERS — CORE LOGIC
# ════════════════════════════════════════════════════
# (منطق الروابط معزول في fburls.py، وتصنيف أخطاء الرفع في uploaderrors.py)
from fburls import (FACEBOOK_HOSTS, _safe_normalize_channel_url,
                    normalize_channel_url, order_reels, reel_id_from_url_any)
from uploaderrors import (CHANNEL_LIMIT_REASONS, NON_RETRYABLE_STATUSES,
                          QUOTA_REASONS, RETRYABLE_REASONS, _http_reason,
                          _http_status, classify_upload_error)

def sanitize_account_name(name):
    """يمنع تسرب اسم الحساب إلى مسار ملف غير آمن."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", (name or "").strip()).strip("._")
    return safe or "account1"


def _youtube_token_paths(account_name):
    """يعطي كل اسم حساب مسار token مستقلاً مع إبقاء مسار التوافق القديم."""
    identity = str(account_name or "").strip()
    if not identity:
        raise ValueError("يجب تحديد اسم حساب YouTube قبل تحميل OAuth.")
    slug = sanitize_account_name(identity)
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    current_slug = slug[:48].strip("._") or "account1"
    return (
        _app_path(f"{current_slug}_{digest}_token.json"),
        _app_path(f"{slug}_token.json"),
        slug,
    )


def _selenium_proxy_server(proxy_url):
    try:
        proxy = urlparse(str(proxy_url or "").strip())
        scheme = proxy.scheme.lower()
        host = proxy.hostname or ""
        port = proxy.port
    except ValueError as error:
        raise ValueError("صيغة وكيل المتصفح غير صالحة؛ استخدم عنواناً بلا بيانات دخول.") from error
    if scheme not in {"http", "https", "socks4", "socks5", "socks5h"} or not host:
        raise ValueError("صيغة وكيل المتصفح غير صالحة؛ استخدم http أو https أو socks4 أو socks5.")
    if proxy.username or proxy.password:
        raise ValueError("وكيل المتصفح لا يقبل بيانات دخول داخل الرابط؛ استخدم وكيلاً محلياً موثوقاً بلا مصادقة.")
    if proxy.path not in {"", "/"} or proxy.query or proxy.fragment:
        raise ValueError("عنوان وكيل المتصفح يجب أن يقتصر على المخطط والمضيف والمنفذ.")
    if not port:
        port = 443 if scheme == "https" else 1080 if scheme.startswith("socks") else 80
    display_host = f"[{host}]" if ":" in host else host
    display_scheme = "socks5" if scheme == "socks5h" else scheme
    return f"{display_scheme}://{display_host}:{port}"


def init_driver(headless=True, log_cb=None):
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_argument("--lang=ar")
    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
    proxy_url = config.get("WATCH", "PROXY", fallback="").strip()
    if proxy_url:
        try:
            options.add_argument(f"--proxy-server={_selenium_proxy_server(proxy_url)}")
        except ValueError as error:
            logging.warning("Browser proxy configuration was rejected: %s", error)
            if log_cb:
                log_cb(str(error))
            return None
    try:
        return webdriver.Chrome(options=options)
    except Exception as e:
        logging.error("Driver init error: %s", e)
        if log_cb:
            detail = str(e)
            if isinstance(e, ModuleNotFoundError) and getattr(e, "name", "") == (
                "selenium.webdriver.chrome.webdriver"
            ):
                detail = (
                    "وحدة Chrome في Selenium غير موجودة أو لم تُضمّن في الحزمة؛ "
                    "أعد تثبيت أحدث إصدار، أو ثبّت الاعتماديات من requirements-lock.txt."
                )
            log_cb(f"فشل تشغيل المتصفح: {detail}")
        return None

def _extract_article_hint(driver, el):
    """يصعد من رابط المقطع إلى حاوية المنشور (role=article) ويختار أطول سطر
    معنوى فيها — التسمية التوضيحية الحقيقية. يعيد "" إن لم يجد شيئاً."""
    try:
        article = el.find_element(By.XPATH, "ancestor::div[@role='article'][1]")
        if article is None:
            return ""
        return pick_caption_line(article.text or "")
    except Exception:
        return ""


def get_reels(driver, fb_page, scroll_times, video_limit, log_cb=None):
    """السحب عبر المتصفح، مع إنهاء التنقل المتعذر بدلاً من تعليق الدورة."""
    fb_page = safe_facebook_page_url(fb_page)
    if not fb_page:
        if log_cb:
            log_cb("رابط صفحة Facebook غير صالح؛ لم يُفتح في المتصفح.")
        return None
    page_timeout = _facebook_page_load_timeout()
    try:
        driver.set_page_load_timeout(page_timeout)
    except Exception:
        pass
    network_degraded = False
    try:
        driver.get(fb_page)
    except TimeoutException:
        network_degraded = True
        try:
            driver.execute_script("window.stop();")
        except Exception:
            pass
        if log_cb:
            log_cb(f"انتهت مهلة تحميل صفحة فيسبوك بعد {page_timeout} ثانية؛ سأفحص المحتوى الذي وصل.")
    except WebDriverException as error:
        if is_transient_facebook_error(error):
            if log_cb:
                log_cb("تعذر الاتصال بفيسبوك؛ تخطّيت الصفحة لهذه الدورة. افحص الإنترنت أو الوكيل.")
            raise FacebookNetworkUnavailable(str(error)) from error
        raise
    try:
        current_url = getattr(driver, "current_url", "")
        page_source = getattr(driver, "page_source", "")
    except Exception:
        current_url, page_source = "", ""
    auth_issue = facebook_auth_block_reason(current_url, page_source)
    if auth_issue:
        messages = {
            "checkpoint": "فيسبوك طلب تحققاً أمنياً للحساب. أكمِل التحقق يدوياً ثم صدّر cookies.txt جديدة؛ لا يتجاوز التطبيق هذا الفحص.",
            "recovery": "فيسبوك يطلب استرداد الحساب. أكمِل الخطوة يدوياً ثم حدّث cookies.txt؛ لا يتجاوز التطبيق هذا الفحص.",
            "login": "فيسبوك أعاد التوجيه إلى تسجيل الدخول. فعّل cookies من الإعدادات، سجّل الدخول وصدّر cookies.txt جديدة.",
        }
        if log_cb:
            log_cb(messages.get(auth_issue, "جلسة Facebook غير صالحة؛ أعد تسجيل الدخول وصدّر cookies.txt جديدة."))
        raise FacebookLoginRequired(auth_issue)
    try:
        readiness_timeout = 2 if network_degraded else min(page_timeout, 15)
        WebDriverWait(driver, readiness_timeout).until(EC.presence_of_element_located((By.TAG_NAME, "a")))
    except Exception:
        pass
    time.sleep(1 if network_degraded else 4)

    links, seen_links, last_count, stall_count = [], set(), 0, 0
    scroll_limit = min(scroll_times, 1) if network_degraded else scroll_times
    scroll_delay = 1 if network_degraded else 3
    for i in range(scroll_limit):
        try:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(scroll_delay)
            elements = driver.find_elements(By.TAG_NAME, "a")
        except WebDriverException as error:
            if is_transient_facebook_error(error):
                network_degraded = True
                if log_cb:
                    log_cb("انقطع المتصفح أثناء سحب الروابط؛ أوقفت هذه الصفحة دون إيقاف بقية الدورة.")
                break
            raise
        for el in elements:
            try:
                href = el.get_attribute("href")
                canonical_url = canonicalize_facebook_video_url(href or "")
                if canonical_url and canonical_url not in seen_links:
                    seen_links.add(canonical_url)
                    hint = ""
                    for attr in (el.get_attribute("aria-label"), el.text):
                        candidate = sanitize_public_text(str(attr or ""), keep_newlines=False)
                        if candidate and not is_generic_title(candidate):
                            hint = candidate.strip()
                            break
                    if not hint:
                        hint = _extract_article_hint(driver, el)
                    links.append({"url": canonical_url, "title_hint": hint})
            except Exception:
                continue
        if log_cb:
            log_cb(f"تمرير {i+1}/{scroll_times} — {len(links)} رابط")
        if len(links) == last_count:
            stall_count += 1
            if stall_count >= 3:
                break
        else:
            stall_count = 0
        last_count = len(links)
        if len(links) >= video_limit:
            break
    if network_degraded and not links:
        raise FacebookNetworkUnavailable("Facebook page load timed out before any reel link was captured.")
    return links[:video_limit]


def _facebook_page_load_timeout():
    try:
        return max(5, min(config.getint("WATCH", "PAGE_LOAD_TIMEOUT", fallback=25), 30))
    except (ValueError, configparser.Error):
        return 25

def _facebook_network_preflight_timeout():
    try:
        timeout = config.getint(
            "WATCH", "NETWORK_PREFLIGHT_TIMEOUT", fallback=DEFAULT_NETWORK_PREFLIGHT_TIMEOUT
        )
    except (ValueError, configparser.Error):
        timeout = DEFAULT_NETWORK_PREFLIGHT_TIMEOUT
    return max(10, min(timeout, 30))


def _facebook_network_preflight(log_cb=None, proxy_override=None):
    global _FACEBOOK_NETWORK_ROUTE
    try:
        proxy = (
            str(proxy_override or "").strip()
            if proxy_override is not None
            else config.get("WATCH", "PROXY", fallback="").strip()
        )
        force_ipv4 = config.getboolean("WATCH", "FORCE_IPV4", fallback=True)
    except (ValueError, configparser.Error):
        proxy, force_ipv4 = "", True
    timeout = _facebook_network_preflight_timeout()
    _FACEBOOK_NETWORK_ROUTE, failure = facebook_network_route_detailed(proxy, force_ipv4, timeout=timeout)
    if _FACEBOOK_NETWORK_ROUTE == "ipv6" and force_ipv4 and not proxy and log_cb:
        log_cb("اتصال IPv4 غير متاح؛ تم التحول تلقائياً إلى IPv6، وستستمر دورة السحب.")
    if _FACEBOOK_NETWORK_ROUTE is None:
        logging.warning("Facebook network preflight failed; skipping source scraping this cycle.")
        if log_cb:
            route = "الوكيل" if proxy else "IPv4 وIPv6"
            detail = ""
            if failure.get("dns"):
                detail += f"تعذّر حلّ اسم Facebook عبر DNS ({'، '.join(failure['dns'])})؛ "
            if failure.get("connect"):
                detail += f"فشل اتصال TCP ({'، '.join(failure['connect'])})؛ "
            log_cb(
                f"تعذر الوصول إلى Facebook عبر {route}؛ مُنحت كل عائلة شبكة مهلة {timeout} ثوانٍ. "
                + detail
                + "إن كان متصفحك يفتح facebook.com فعيّن PROXY في [WATCH]، أو ارفع NETWORK_PREFLIGHT_TIMEOUT حتى 30. "
                "لم يبدأ السحب أو الرفع؛ تبقى العناصر في قائمة الانتظار."
            )
    return _FACEBOOK_NETWORK_ROUTE is not None


def _network_tweaks(cookies_file=None, socket_timeout=30, retries=3,
                    timeout_key="SOCKET_TIMEOUT", retries_key="RETRIES",
                    legacy_timeout_key=None, legacy_retries_key=None):
    def configured_int(key, default, minimum, maximum, legacy_key=None):
        try:
            if legacy_key and not config.has_option("WATCH", key) and config.has_option("WATCH", legacy_key):
                value = config.getint("WATCH", legacy_key)
            else:
                value = config.getint("WATCH", key, fallback=default)
        except (ValueError, configparser.Error):
            value = default
        return max(minimum, min(value, maximum))

    timeout_ceiling = 20 if timeout_key == "SCRAPE_SOCKET_TIMEOUT" else 30
    opts = {
        "socket_timeout": configured_int(timeout_key, socket_timeout, 5, timeout_ceiling, legacy_timeout_key),
        "retries": configured_int(retries_key, retries, 1, 3, legacy_retries_key),
    }
    proxy = config.get("WATCH", "PROXY", fallback="").strip()
    if proxy:
        opts["proxy"] = proxy
    if config.getboolean("WATCH", "FORCE_IPV4", fallback=False) and _FACEBOOK_NETWORK_ROUTE != "ipv6":
        opts["source_address"] = "0.0.0.0"
    if cookies_file and os.path.isfile(cookies_file):
        opts["cookiefile"] = cookies_file
    return opts


class _YtDlpQuietLogger:
    def __init__(self):
        self.last_error = ""

    def debug(self, message):
        return None

    def warning(self, message):
        return None

    def error(self, message):
        self.last_error = str(message)


def scrape_links_fast(page_url, limit, log_cb=None, cookies_file=None):
    """سحب سريع عبر yt-dlp من دون متصفح. يعيد None عند الفشل ليُستخدم المتصفح."""
    page_url = safe_facebook_page_url(page_url)
    if not page_url:
        if log_cb:
            log_cb("رابط صفحة Facebook غير صالح؛ لم يُمرر إلى yt-dlp.")
        return None
    # yt-dlp لا يدعم صفحات القوائم (/reels، /videos) — يدعم روابط المقطعات فقط.
    # التحويل المبكر للمتصفح يوفّر 45 ثانية مهلة لكل صفحة بدل فشل مضمون.
    lowered = page_url.lower()
    if re.search(r"facebook\.com/[^/?]+/(reels?|videos)/?(\?|$)", lowered) and "/reel/" not in lowered and "/watch" not in lowered:
        if log_cb:
            log_cb(f"السحب السريع لا يدعم صفحات القوائم — متصفح مباشرة: {page_url}")
        return None
    logger = _YtDlpQuietLogger()
    opts = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
        "logger": logger,
        **_network_tweaks(
            cookies_file,
            socket_timeout=15,
            retries=2,
            timeout_key="SCRAPE_SOCKET_TIMEOUT",
            retries_key="SCRAPE_RETRIES",
        ),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(page_url, download=False)
    except Exception as error:
        message = str(error).strip() or logger.last_error
        transient = is_transient_facebook_error(error) or is_transient_facebook_error(
            RuntimeError(logger.last_error)
        )
        if transient:
            if log_cb:
                log_cb("انقطع اتصال Facebook أثناء السحب السريع؛ تخطّيت فتح المتصفح لهذه الصفحة وسأعيد الفحص في الدورة التالية.")
            raise FacebookNetworkUnavailable("Transient Facebook network error during fast scraping.") from error
        if "unsupported url" in message.lower():
            detail = "yt-dlp لا يدعم هذا الرابط؛ سأجرب المتصفح بدلاً منه."
        else:
            detail = f"تعذر السحب السريع ({message[:180]})؛ سأجرب المتصفح."
        if log_cb:
            log_cb(detail)
        return None
    if not isinstance(info, dict):
        message = logger.last_error
        if message and is_transient_facebook_error(RuntimeError(message)):
            if log_cb:
                log_cb("انقطع اتصال Facebook أثناء السحب السريع؛ تخطّيت فتح المتصفح لهذه الصفحة وسأعيد الفحص في الدورة التالية.")
            raise FacebookNetworkUnavailable("Transient Facebook network error during fast scraping.")
        if log_cb:
            if message and "unsupported url" in message.lower():
                log_cb("yt-dlp لا يدعم هذا الرابط؛ سأجرب المتصفح بدلاً منه.")
            else:
                log_cb("لم يستخرج yt-dlp قائمة روابط؛ سأجرب المتصفح.")
        return None
    if logger.last_error and is_transient_facebook_error(RuntimeError(logger.last_error)):
        if log_cb:
            log_cb("انقطع اتصال Facebook أثناء السحب السريع؛ تخطّيت فتح المتصفح لهذه الصفحة وسأعيد الفحص في الدورة التالية.")
        raise FacebookNetworkUnavailable("Transient Facebook network error during fast scraping.")
    links = []
    entries = info.get("entries")
    if entries is None:
        if log_cb:
            log_cb("لم يُرجع مستخرج Facebook قائمة فيديوهات؛ سأجرب المتصفح.")
        return None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        source_url = entry.get("webpage_url") or entry.get("url") or ""
        canonical_url = canonicalize_facebook_video_url(source_url)
        if not canonical_url and str(entry.get("id") or "").isdigit():
            canonical_url = canonicalize_facebook_video_url(
                f"https://www.facebook.com/reel/{entry['id']}"
            )
        if canonical_url:
            hint = str(entry.get("title") or entry.get("description") or "").strip()
            links.append({"url": canonical_url, "title_hint": hint[:300]})
    if not links:
        if log_cb:
            log_cb("لم يُرجع السحب السريع روابط؛ سأتحقق عبر المتصفح قبل اعتبار الصفحة فارغة.")
        return None
    ordered = order_reels([item["url"] for item in links], newest_first=False)[:limit]
    by_url = {item["url"]: item for item in links}
    return [by_url[url] for url in ordered if url in by_url]

def get_youtube(account_name, secrets_file=None, allow_interactive=True):
    sf = _app_path(secrets_file or CLIENT_SECRETS_FILE)
    try:
        token_file, legacy_token_file, account_slug = _youtube_token_paths(account_name)
    except ValueError as error:
        return None, str(error)
    if any(os.path.islink(path) for path in (sf, token_file, legacy_token_file)):
        return None, "مسار OAuth أو ملف token رابط رمزي؛ اختر ملفاً محلياً عادياً في الإعدادات المتقدمة."
    if not os.path.exists(token_file) and os.path.isfile(legacy_token_file):
        try:
            configured = load_accounts()
        except Exception as error:
            logging.warning("تعذر تحديد ملكية ملف OAuth القديم: %s", redact_sensitive_text(error))
            return None, "تعذر التحقق بأمان من ملكية ملف OAuth القديم؛ أصلح accounts.json قبل تسجيل الدخول."
        matches = [name for name in configured if sanitize_account_name(name) == account_slug]
        identity = str(account_name or "").strip()
        ambiguous_legacy = bool(
            matches and (len(matches) != 1 or str(matches[0]).strip() != identity)
        )
        if ambiguous_legacy:
            message = (
                "يوجد ملف OAuth قديم باسم يتطابق مع أكثر من حساب؛ لم أستخدمه لمنع الدخول إلى قناة خاطئة. "
                "أعد تفويض كل حساب من الواجهة للتحويل إلى ملفات منفصلة."
            )
            logging.warning("%s", message)
            if not allow_interactive:
                return None, message
        else:
            try:
                os.replace(legacy_token_file, token_file)
                _harden_secret_file(token_file)
            except OSError as error:
                logging.warning("تعذر نقل ملف OAuth القديم بأمان: %s", redact_sensitive_text(error))
                return None, "تعذر نقل ملف OAuth القديم إلى مساره المنفصل؛ تحقق من أذونات مجلد التطبيق."
    if os.path.isfile(sf):
        _harden_secret_file(sf)
    creds = None
    if os.path.exists(token_file):
        try:
            with open(token_file, "r", encoding="utf-8") as token_source:
                token_data = json.load(token_source)
            stored_scopes = set(token_data.get("scopes") or []) if isinstance(token_data, dict) else set()
            if set(SCOPES).issubset(stored_scopes):
                creds = Credentials.from_authorized_user_file(token_file, SCOPES)
            else:
                logging.info("أذونات YouTube تغيّرت؛ سيُطلب تسجيل موافقة جديد للقراءة والرفع.")
        except Exception as error:
            logging.warning("ملف تفويض YouTube غير صالح أو غير قابل للقراءة: %s", redact_sensitive_text(error))
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as error:
                logging.warning("تعذر تحديث تفويض YouTube: %s", redact_sensitive_text(error))
                creds = None
        elif creds and creds.expired:
            creds = None
        if creds is not None and not creds.valid:
            creds = None
        if not creds:
            if not os.path.isfile(sf):
                return None, f"ملف OAuth المحلي {os.path.basename(sf)} مفقود؛ اختره في الإعدادات المتقدمة."
            if not allow_interactive:
                return None, "لا يوجد تفويض YouTube صالح للتشغيل الآلي. افتح الواجهة وسجّل الدخول أولاً."
            try:
                flow = InstalledAppFlow.from_client_secrets_file(sf, SCOPES)
                creds = flow.run_local_server(port=0)
            except Exception as error:
                detail = redact_sensitive_text(error)[:240]
                return None, f"فشل تفويض YouTube. تحقق من ملف OAuth واتصال المتصفح ثم أعد المحاولة. {detail}"
        if not creds or not creds.valid:
            return None, "لم يُرجع OAuth تفويضاً صالحاً؛ لم يبدأ أي طلب رفع. أعد الموافقة ثم تحقق من الحساب."
        try:
            token_data = json.loads(creds.to_json())
            if not isinstance(token_data, dict) or not token_data.get("token"):
                raise ValueError("OAuth returned incomplete token data")
            _write_json(token_file, token_data)
        except Exception as error:
            logging.error("تعذر حفظ تفويض YouTube محلياً بأمان: %s", redact_sensitive_text(error))
            return None, "تمت الموافقة لكن تعذر حفظ token محلياً بأمان؛ تحقق من صلاحيات مجلد التطبيق."
    try:
        _harden_secret_file(token_file)
        service = build("youtube", "v3", credentials=creds)
    except Exception as error:
        detail = redact_sensitive_text(error)[:240]
        return None, f"تعذر إنشاء اتصال YouTube بعد المصادقة. تحقق من الشبكة والصلاحيات. {detail}"
    return service, None

def _resolve_downloaded_file(info, ydl):
    """يعثر على ملف الفيديو الفعلي بعد الدمج، لا على الاسم المتوقع فقط."""
    candidates = []
    for item in info.get("requested_downloads") or []:
        if isinstance(item, dict):
            candidates.extend([item.get("filepath"), item.get("_filename")])
    candidates.extend([info.get("filepath"), info.get("_filename")])
    try:
        candidates.append(ydl.prepare_filename(info))
    except Exception:
        pass
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
        if candidate:
            merged = os.path.splitext(candidate)[0] + ".mp4"
            if os.path.isfile(merged):
                return merged
    return None

class StopRequested(Exception):
    """يُرفع من داخل خيط العمل عندما يطلب المستخدم الإيقاف."""


def _safe_download_slug(source_id):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(source_id or "video"))[:80] or "video"


def cleanup_stale_attempt_dirs(output_dir, max_age_hours=24):
    """يحذف مجلدات محاولات التنزيل المتبقية من تشغيل انهار قبل تنظيفها.

    تُتجاهل المجلدات الأحدث من max_age_hours تفاديًا لمجلدات محاولة نشطة
    من نسخة أخرى تعمل بالتوازي. يعيد عدد المجلدات المحذوفة.
    """
    if not output_dir or not os.path.isdir(output_dir):
        return 0
    root = os.path.realpath(output_dir)
    threshold = time.time() - max(max_age_hours, 1) * 3600
    removed = 0
    try:
        entries = os.listdir(root)
    except OSError:
        return 0
    for entry in entries:
        if not entry.startswith(".fb2yt-"):
            continue
        candidate = os.path.join(root, entry)
        if os.path.islink(candidate) or not os.path.isdir(candidate):
            continue
        try:
            if os.path.getmtime(candidate) > threshold:
                continue
            shutil.rmtree(candidate)
            removed += 1
        except OSError as error:
            logging.warning(
                "تعذر حذف مجلد محاولة تنزيل قديم: %s",
                redact_sensitive_text(str(error)),
            )
    return removed


def _cleanup_download_attempt(attempt_dir, output_dir):
    if not attempt_dir or os.path.islink(attempt_dir):
        return
    root = os.path.realpath(output_dir)
    candidate = os.path.abspath(attempt_dir)
    if os.path.realpath(os.path.dirname(candidate)) != root:
        return
    if not os.path.basename(candidate).startswith(".fb2yt-"):
        return
    try:
        shutil.rmtree(candidate)
    except OSError as error:
        logging.warning("تعذر تنظيف مجلد محاولة التنزيل المؤقت: %s", redact_sensitive_text(error))


def _promote_downloaded_file(file_path, attempt_dir, output_dir, source_id):
    if not file_path or os.path.islink(file_path) or not os.path.isfile(file_path):
        raise FileNotFoundError("لم يُعثر على ملف تنزيل عادي صالح.")
    root = os.path.realpath(attempt_dir)
    source = os.path.realpath(file_path)
    if os.path.commonpath((root, source)) != root:
        raise OSError("رفض نقل ملف تنزيل خارج مجلد المحاولة المؤقت.")
    extension = os.path.splitext(source)[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", extension):
        raise OSError("تعذر تحديد امتداد ملف الفيديو الناتج.")
    attempt_name = os.path.basename(attempt_dir).removeprefix(".fb2yt-")
    base = f"fb2yt-{_safe_download_slug(source_id)}-{attempt_name}"
    destination = os.path.join(output_dir, base + extension)
    while os.path.lexists(destination):
        destination = os.path.join(output_dir, f"{base}-{os.urandom(6).hex()}{extension}")
    try:
        os.link(source, destination)
    except OSError:
        if os.path.lexists(destination):
            raise
        os.rename(source, destination)
    else:
        try:
            os.unlink(source)
        except OSError as error:
            # النسخة الثانية ما زالت في مجلد المحاولة وسيحذفها تنظيفه؛ لا
            # نُسقط تنزيلاً مكتملاً بسبب قفل مؤقت من مضاد الفيروسات.
            logging.warning(
                "تعذر حذف نسخة المحاولة بعد ترقية التنزيل؛ سيتولى تنظيف المجلد حذفها: %s",
                redact_sensitive_text(str(error)),
            )
    if os.name == "posix" and not restrict_file_permissions(destination):
        # أنظمة مثل SMB وexFAT ترفض chmod؛ كان الفشل يحذف ملفاً مكتملاً
        # ويجعل كل تنزيل إلى ذلك المجلد يفشل دائماً.
        logging.warning(
            "تعذر تقييد أذونات ملف الفيديو المحلي %s؛ يُتجاهل على أنظمة الملفات التي لا تدعم chmod.",
            os.path.basename(destination),
        )
    return destination


def _cleanup_promoted_download(path, output_dir):
    if not path or os.path.islink(path):
        return
    candidate = os.path.abspath(path)
    root = os.path.realpath(output_dir)
    if not os.path.basename(candidate).startswith("fb2yt-"):
        return
    try:
        if os.path.commonpath((root, os.path.realpath(candidate))) != root:
            return
        os.unlink(candidate)
    except (OSError, ValueError) as error:
        logging.warning("تعذر تنظيف تنزيل مرحلي غير مكتمل: %s", redact_sensitive_text(error))


def _facebook_watch_og_title(url, timeout=20, ydl_opts=None):
    """يجلب og:title من صفحة مشاهدة فيسبوك دون تسجيل.
    صفحات Watch/Reel تقدّم العنوان الحقيقي لزوّار externalhit حتى عندما يعيد
    yt-dlp عنواناً عاماً؛ هذه أضمن مصدر للعنوان الأصلي. يعيد نصاً أو فراغاً."""
    target = (url or "").strip()
    if not target:
        return ""
    # دفاع في العمق: المتصل الوحيد اليوم يمرّر رابطاً مُطبَّعاً، لكن هذه
    # الدالة تجلب صفحة عبر الشبكة، فلا يجوز أن تقبل أي رابط يُمرَّر لها
    # مستقبلاً (رابط خارجي أو عنوان داخلي/بيانات اعتماد في الرابط). يُرفض
    # كل ما ليس فيديو Facebook صالحاً قبل أي طلب.
    if canonicalize_facebook_video_url(target) is None:
        logging.info("رفض جلب og:title من رابط ليس فيديو Facebook صالحاً؛ لن يُرسل طلب مباشر.")
        return ""
    try:
        request = urllib.request.Request(
            target,
            headers={"User-Agent": "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)"},
        )
        options = ydl_opts if isinstance(ydl_opts, dict) else {}
        handlers = []
        proxy = str(options.get("proxy") or "").strip()
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        cookie_path = str(options.get("cookiefile") or "").strip()
        if cookie_path:
            if os.path.islink(cookie_path) or not os.path.isfile(cookie_path):
                logging.info("ملف cookies غير متاح لاستعادة عنوان Facebook؛ لن يُرسل طلب مباشر بديل.")
                return ""
            cookie_jar = http.cookiejar.MozillaCookieJar()
            try:
                cookie_jar.load(cookie_path, ignore_discard=True, ignore_expires=False)
            except (OSError, ValueError, http.cookiejar.LoadError) as error:
                logging.info("تعذر تحميل cookies لاستعادة عنوان Facebook: %s", redact_sensitive_text(error))
                return ""
            handlers.append(urllib.request.HTTPCookieProcessor(cookie_jar))
        opener = urllib.request.build_opener(*handlers) if handlers else None
        response_context = (
            opener.open(request, timeout=timeout)
            if opener is not None
            else urllib.request.urlopen(request, timeout=timeout)
        )
        with response_context as response:
            page = response.read(524288).decode("utf-8", "replace")
    except (OSError, ValueError, urllib.error.URLError) as error:
        logging.info("تعذر جلب og:title من صفحة Facebook: %s", redact_sensitive_text(error))
        return ""
    for pattern in (
        r'<meta[^>]+property=["\']og:title["\'][^>]*content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*property=["\']og:title["\']',
    ):
        match = re.search(pattern, page, re.IGNORECASE)
        if match:
            return html_module.unescape(match.group(1)).strip()
    return ""


def _prepare_facebook_title(title, source_names=(), remove_tags=False,
                            omit_source_page_name=True, preserve_facebook_title=False):
    if preserve_facebook_title:
        # 4.49.40: الحفظ لا يعني نقل إشارات المصدر حرفياً؛ يُجرَّد العنوان
        # المحفوظ من «فيسبوك» وعبارات النقل واسم الصفحة بجوار إشارة مصدر،
        # وتبقى صياغته وكلماته وهاشتاجاته كما هي.
        return ai_client.strip_source_mentions(
            preserve_source_title(title), source_names)
    return prepare_public_title(
        title,
        source_names,
        remove_hashtags=remove_tags,
        omit_source_page_name=omit_source_page_name,
    )


def _refetch_facebook_title(download_url, source_names, remove_tags, omit_source_page_name,
                            ydl_opts, log_cb=None, preserve_facebook_title=False):
    """عندما يعيد فيسبوك عنواناً عاماً («Video» أو «Facebook Live») نعيد جلب البيانات فقط
    مرة واحدة بحد مهلة أطول؛ وإن بقي العنوان عاماً بنينا عنواناً وصفياً من اسم الصفحة
    والوقت بدل رفع «Video» حرفياً إلى يوتيوب. يعيد (العنوان، هل هو عنوان بديل)."""
    if isinstance(ydl_opts, dict) and (ydl_opts.get("proxy") or ydl_opts.get("cookiefile")):
        og_candidate = _facebook_watch_og_title(download_url, ydl_opts=ydl_opts)
    else:
        og_candidate = _facebook_watch_og_title(download_url)
    if og_candidate:
        candidate = _prepare_facebook_title(
            og_candidate, source_names, remove_tags,
            omit_source_page_name, preserve_facebook_title,
        )
        if not is_generic_title(candidate):
            if log_cb:
                log_cb(f"جُلب العنوان الأصلي من بيانات صفحة Facebook: {candidate[:50]}")
            return candidate, False
    try:
        meta_options = dict(ydl_opts)
        meta_options["skip_download"] = True
        meta_options.pop("progress_hooks", None)
        try:
            meta_options["socket_timeout"] = max(int(meta_options.get("socket_timeout") or 0), 60)
        except (TypeError, ValueError):
            meta_options["socket_timeout"] = 60
        with yt_dlp.YoutubeDL(meta_options) as ydl:
            meta = ydl.extract_info(download_url, download=False)
        candidate = _prepare_facebook_title(
            (meta or {}).get("title", ""), source_names, remove_tags,
            omit_source_page_name, preserve_facebook_title,
        )
        if not is_generic_title(candidate):
            if log_cb:
                log_cb(f"عُدّل العنوان العام بعد إعادة جلب بيانات الصفحة: {candidate[:40]}")
            return candidate, False
    except Exception as error:
        logging.warning("تعذر إعادة جلب بيانات العنوان: %s", error)
    page_label = next((str(name).strip() for name in source_names if str(name or "").strip()), "")
    stamp = pt_now().strftime("%Y-%m-%d %H:%M")
    fallback = f"مقطع {page_label} — {stamp}" if page_label else f"مقطع — {stamp}"
    if log_cb:
        log_cb("لم يوفر فيسبوك عنواناً حقيقياً؛ استُخدم عنوان وصفي باسم الصفحة والوقت. فعّل الذكاء الاصطناعي لتحسينه.")
    return fallback, True


def download_video(url, page_name="", log_cb=None, retries=MAX_RETRIES, remove_tags=False,
                   cookies_file=None, stop_event=None, omit_source_page_name=True, output_dir=None,
                   title_hint="", page_title_fetcher=None, preserve_facebook_title=False):
    """ينزّل المقطع إلى مجلد محاولة خاص، ثم ينقله إلى اسم فريد بعد اكتمال التنزيل."""
    original_url = (url or "").strip()
    download_url = canonicalize_facebook_video_url(original_url)
    if not download_url:
        raise PipelineFailure(
            "رابط Facebook", "unsupported_facebook_url",
            "الرابط ليس رابط فيديو Facebook صالحاً أو مدعوماً.",
            "تحقق من رابط Reel أو Watch أو Share، ثم أعد إضافته.",
        )
    output_dir = os.path.abspath(os.fspath(output_dir or VIDEO_DIRECTORY))
    try:
        os.makedirs(output_dir, exist_ok=True)
        if not os.path.isdir(output_dir):
            raise OSError("output path is not a directory")
    except OSError as error:
        raise PipelineFailure(
            "تهيئة مجلد الفيديو", "output_directory_unavailable",
            redact_sensitive_text(error),
            "اختر مجلداً محلياً قابلاً للكتابة في الإعدادات المتقدمة.",
        ) from error
    logger = _YtDlpQuietLogger()
    ffmpeg_available = bool(shutil.which("ffmpeg"))
    format_selector = (
        "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best"
        if ffmpeg_available else "best[ext=mp4]/best"
    )
    if not ffmpeg_available and log_cb:
        log_cb("FFmpeg غير متاح؛ أستخدم صيغة فيديو مدمجة مسبقاً لتفادي فشل دمج الصوت والصورة.")
    ydl_opts = {
        "format": format_selector,
        "outtmpl": os.path.join(output_dir, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": logger,
        **_network_tweaks(
            cookies_file,
            socket_timeout=30,
            retries=3,
            timeout_key="DOWNLOAD_SOCKET_TIMEOUT",
            retries_key="DOWNLOAD_RETRIES",
            legacy_timeout_key="SOCKET_TIMEOUT",
            legacy_retries_key="RETRIES",
        ),
    }
    if ffmpeg_available:
        ydl_opts["merge_output_format"] = "mp4"

    def stop_hook(status):
        if stop_event is not None and stop_event.is_set():
            raise StopRequested()
        if not log_cb or str(status.get("status")) != "downloading":
            return
        now = time.monotonic()
        if now - stop_hook._last_beat < 30:
            return
        stop_hook._last_beat = now
        try:
            done = float(status.get("downloaded_bytes") or 0)
            total = float(status.get("total_bytes") or status.get("total_bytes_estimate") or 0)
        except (TypeError, ValueError):
            done, total = 0.0, 0.0
        if total > 0 and done > 0:
            log_cb(f"جاري التنزيل: {min(99, int(done / total * 100))}% ({done / (1024 ** 2):.0f} MB من {total / (1024 ** 2):.0f} MB)")
        elif done > 0:
            log_cb(f"جاري التنزيل: {done / (1024 ** 2):.0f} MB حتى الآن…")

    stop_hook._last_beat = 0.0

    ydl_opts["progress_hooks"] = [stop_hook]

    try:
        attempts = max(1, min(int(retries), 10))
    except (TypeError, ValueError):
        raise PipelineFailure(
            "إعداد التنزيل", "invalid_retry_count",
            "عدد المحاولات غير صالح.",
            "أدخل عدداً صحيحاً بين 1 و10 في الإعدادات.",
        ) from None
    source_id = facebook_media_id(download_url) or hashlib.sha256(download_url.encode("utf-8")).hexdigest()[:16]
    for attempt in range(1, attempts + 1):
        attempt_dir = None
        file_path = None
        logger.last_error = ""
        promoted_path = None
        try:
            attempt_dir = tempfile.mkdtemp(
                prefix=f".fb2yt-{_safe_download_slug(source_id)}-", dir=output_dir
            )
            attempt_options = dict(ydl_opts)
            attempt_options["outtmpl"] = os.path.join(attempt_dir, "%(id)s.%(ext)s")
            with yt_dlp.YoutubeDL(attempt_options) as ydl:
                info = ydl.extract_info(download_url, download=True)
                if not isinstance(info, dict):
                    raise ValueError("لم يُرجع المستخرج بيانات فيديو قابلة للتحقق.")
                file_path = _resolve_downloaded_file(info, ydl)
                if not file_path:
                    raise FileNotFoundError("اكتمل الاستخراج لكن لم يُعثر على ملف الفيديو الناتج.")
                file_path = _promote_downloaded_file(file_path, attempt_dir, output_dir, source_id)
                promoted_path = file_path
            _cleanup_download_attempt(attempt_dir, output_dir)
            size_bytes = os.path.getsize(file_path)
            if size_bytes <= 0:
                raise ValueError("ملف التنزيل الناتج فارغ.")
            source_names = [page_name]
            for extra_name in (info.get("uploader"), info.get("channel"), info.get("uploader_id")):
                if extra_name:
                    source_names.append(extra_name)
            title = _prepare_facebook_title(
                info.get("title", ""), source_names, remove_tags,
                omit_source_page_name, preserve_facebook_title,
            )
            title_generic = is_generic_title(title)
            hint_caption = pick_caption_line(title_hint)
            hint_title = _prepare_facebook_title(
                hint_caption or title_hint, source_names, remove_tags,
                omit_source_page_name, preserve_facebook_title,
            )
            hint_is_confident = (
                bool(hint_caption) and len(hint_title) >= 15
                and not is_generic_title(hint_title)
            )
            if not is_generic_title(hint_title):
                if title_generic or (hint_is_confident and hint_title != title):
                    title, title_generic = hint_title, False
                    if log_cb:
                        log_cb(f"اعتُمد عنوان المنشور الملتقط من Facebook: {title[:40]}")
            description = sanitize_public_text(info.get("description") or "", keep_newlines=True)
            # الوصف الاحتياطي (يُستخدم كما هو عند تعطيل AI أو فشله) يُجرَّد
            # من إشارات المصدر بالمساعد نفسه قبل إسناد المصدر: تذييل
            # ensure_source_attribution أدناه إسناد حقوق مقصود ومختبَر
            # («المصدر الأصلي:») فيُضاف بعد التجريد لا قبله.
            description = ai_client.strip_source_mentions(description, page_names=page_name)
            if title_generic and description:
                caption_title = _prepare_facebook_title(
                    pick_caption_line(description), source_names, remove_tags,
                    omit_source_page_name, preserve_facebook_title,
                )
                if not is_generic_title(caption_title):
                    title, title_generic = caption_title, False
                    if log_cb:
                        log_cb(f"استُخدِم عنوان من التسمية التوضيحية للمنشور: {title[:40]}")
            if title_generic:
                title, title_generic = _refetch_facebook_title(
                    download_url, source_names, remove_tags, omit_source_page_name,
                    ydl_opts, log_cb, preserve_facebook_title)
            if title_generic and page_title_fetcher:
                rescue_raw = str(page_title_fetcher(download_url) or "")
                rescue_title = _prepare_facebook_title(
                    rescue_raw, source_names, remove_tags,
                    omit_source_page_name, preserve_facebook_title,
                )
                if not is_generic_title(rescue_title):
                    title, title_generic = rescue_title, False
                    if log_cb:
                        log_cb(f"استُخدِم عنوان صفحة Facebook عبر الجلسة المسجلة: {title[:40]}")
            source_label = next((str(name).strip() for name in source_names
                                 if str(name or "").strip()), "")
            description = ensure_source_attribution(description, source_label, download_url, log_cb)
            try:
                duration = float(info.get("duration") or 0)
            except (TypeError, ValueError):
                duration = 0.0
            size_mb = round(size_bytes / (1024 ** 2), 1)
            if log_cb:
                log_cb(f"اكتمل تنزيل الملف والتحقق من وجوده: {title[:40]}... ({size_mb} MB)")
            logging.info("اكتمل تنزيل ملف فيديو مرحلي إلى المجلد المحلي.")
            promoted_path = None
            return {
                "file": file_path,
                "title": title,
                "title_generic": bool(title_generic),
                "preserve_facebook_title": bool(preserve_facebook_title),
                "desc": description,
                "source_names": source_names,
                "source_page": source_label,
                "source_url": download_url,
                "size_mb": size_mb,
                "duration": duration,
            }
        except StopRequested:
            _cleanup_promoted_download(promoted_path, output_dir)
            _cleanup_download_attempt(attempt_dir, output_dir)
            raise
        except PipelineFailure:
            _cleanup_promoted_download(promoted_path, output_dir)
            _cleanup_download_attempt(attempt_dir, output_dir)
            raise
        except Exception as error:
            error_text = " ".join(part for part in (str(error), logger.last_error) if part).strip()
            _cleanup_promoted_download(promoted_path, output_dir)
            _cleanup_download_attempt(attempt_dir, output_dir)
            normalized_error = error_text.lower()
            safe_cause = redact_sensitive_text(error_text or type(error).__name__)[:300]
            if "unsupported url" in normalized_error:
                raise PipelineFailure(
                    "استخراج Facebook", "unsupported_facebook_url",
                    "yt-dlp لا يدعم صيغة هذا الرابط.",
                    "استخدم رابط Reel أو Watch أو Share مباشر، ولا تتجاوز قيود المنصة.",
                ) from error
            if any(marker in normalized_error for marker in (
                "checkpoint", "captcha", "verify you are", "security check",
                "login required", "not logged in", "sign in to confirm",
            )):
                raise PipelineFailure(
                    "جلسة Facebook", "facebook_auth_required",
                    "طلب Facebook تسجيل الدخول أو تحققاً أمنياً.",
                    "أكمل التحقق يدوياً في Facebook وحدّث ملف الجلسة بنفسك؛ لن يتجاوز التطبيق الحماية.",
                ) from error
            transient = is_transient_facebook_error(error) or is_transient_facebook_error(
                RuntimeError(logger.last_error)
            )
            if transient and attempt < attempts:
                delay = _backoff_seconds(attempt)
                if log_cb:
                    log_cb(f"انقطع الاتصال أثناء الاستخراج؛ المحاولة {attempt}/{attempts} بعد {int(delay)} ثانية.")
                if stop_event is not None:
                    if stop_event.wait(delay):
                        raise StopRequested()
                else:
                    time.sleep(delay)
                continue
            if transient:
                failure = PipelineFailure(
                    "استخراج Facebook", "facebook_network_unavailable",
                    safe_cause or "تعذر الوصول إلى Facebook بعد المحاولات المحددة.",
                    "تحقق من الإنترنت وDNS والوكيل، ثم أعد المحاولة؛ بقي العنصر في قائمة الانتظار.",
                    retryable=True,
                )
            else:
                failure = PipelineFailure(
                    "استخراج Facebook", "download_failed",
                    safe_cause or "فشل استخراج الملف أو التحقق منه.",
                    "تحقق من صلاحية الرابط والجلسة وتوفر FFmpeg وffprobe، ثم أعد المحاولة.",
                )
            raise failure from error
    raise PipelineFailure(
        "استخراج Facebook", "download_failed",
        "انتهت المحاولات دون الحصول على ملف موثوق.",
        "افحص السجل المحلي وأصلح سبب التنزيل قبل تحرير العنصر.",
    )

def resolve_playlist_id(item, pages, settings):
    """قائمة تشغيل الصفحة إن وُجدت، وإلا الافتراضية العامة، وإلا None."""
    name = (item.get("page") or "")
    page_cfg = next((p for p in pages or []
                     if (p.get("name") or "") == name), None) or {}
    return (page_cfg.get("playlist") or settings.get("playlist_id") or "").strip() or None


def top_performing_titles(limit=3, min_views=0):
    """أفضل العناوين حسب المشاهدات — تغذية راجعة لتوليد العناوين."""
    history = {h.get("youtube_id"): h.get("title", "")
               for h in _read_history() if h.get("youtube_id")}
    stats = load_state().get("video_stats") or {}
    scored = []
    for vid, title in history.items():
        if not title:
            continue
        views = (stats.get(vid) or {}).get("views", 0)
        if views >= min_views:
            scored.append((views, title))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [f"{title} ({views} مشاهدة)" for views, title in scored[:limit]]


def collect_video_stats(youtube, log_cb=None, limit=50):
    """يقرأ إحصاءات آخر الفيديوهات المرفوعة ويحفظها في state.json (تكلفة 1 وحدة/نداء)."""
    history = [h for h in _read_history()
               if h.get("status") == "uploaded" and h.get("youtube_id")]
    ids = list(dict.fromkeys(h["youtube_id"] for h in history))[-limit:]
    if not ids:
        return {}
    state = load_state()
    stats = dict(state.get("video_stats") or {})
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        try:
            resp = youtube.videos().list(part="statistics", id=",".join(chunk)).execute()
        except Exception as error:
            logging.warning("تعذر قراءة إحصاءات يوتيوب: %s", error)
            continue
        for item in resp.get("items") or []:
            st = item.get("statistics") or {}
            try:
                stats[item["id"]] = {
                    "views": int(st.get("viewCount") or 0),
                    "likes": int(st.get("likeCount") or 0),
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                }
            except (KeyError, ValueError, TypeError):
                continue
    state["video_stats"] = stats
    save_state(state)
    if log_cb:
        log_cb(f"حدّثنا إحصاءات {len(stats)} فيديو")
    return stats


def _read_history():
    """يقرأ سجل الرفع jsonl بسطور سليمة فقط."""
    if not os.path.exists(HISTORY_FILE):
        return []
    out = []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except (ValueError, RecursionError):
                    continue
    except OSError:
        pass
    return out


# ════════════════════════════════════════════════════
# UI COMPONENTS
# ════════════════════════════════════════════════════
class Btn(tk.Button):
    def __init__(self, master, text, command, color=ACCENT, **kwargs):
        super().__init__(master, text=text, command=command, bg=color, fg="white",
                         font=FB, relief="flat", padx=15, pady=6, activebackground=color,
                         activeforeground="white", cursor="hand2", **kwargs)
        self.default_bg = color
        self.bind("<Enter>", lambda e: self.config(bg=self._lighten(color)))
        self.bind("<Leave>", lambda e: self.config(bg=color))

    def set_color(self, color):
        self.default_bg = color
        self.config(bg=color)

    def _lighten(self, hex_color):
        h = hex_color.lstrip('#')
        rgb = tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
        return '#%02x%02x%02x' % tuple(min(255, c + 30) for c in rgb)

class PEntry(tk.Entry):
    def __init__(self, master, ph="", **kwargs):
        super().__init__(master, bg=INP, fg=TXT, insertbackground=ACCENT, relief="flat",
                         font=FB, highlightthickness=1, highlightbackground=BORDER, **kwargs)
        self.ph = ph
        self._on = False
        if ph:
            self._put()
            self.bind("<FocusIn>", self._clear)
            self.bind("<FocusOut>", self._put)

    def _put(self, _=None):
        if not self.get():
            self.insert(0, self.ph)
            self.config(fg=TXT2)
            self._on = True

    def _clear(self, _=None):
        if self._on:
            self.delete(0, "end")
            self.config(fg=TXT)
            self._on = False

    def val(self):
        return "" if self._on else self.get()

def sec(master, text, icon=""):
    f = tk.Frame(master, bg=master["bg"])
    f.pack(fill="x", pady=(12, 6))
    tk.Label(f, text=text, bg=master["bg"], fg=ACCENT, font=FS).pack(side="left")
    tk.Frame(f, bg=BORDER, height=1).pack(side="left", fill="x", expand=True, padx=(10, 0))

def mk_card(master):
    return tk.Frame(master, bg=CARD, highlightthickness=1, highlightbackground=BORDER)

class StatsCard:
    def __init__(self, master):
        self.f = tk.Frame(master, bg=BG)
        self.f.pack(fill="x", pady=10)
        self.vars = {
            "total_uploaded":   tk.StringVar(value="0"),
            "total_failed":     tk.StringVar(value="0"),
            "today_uploaded":   tk.StringVar(value="0"),
            "disk_free":        tk.StringVar(value="0 GB"),
        }
        cols = [("مرفوع الإجمالي", "total_uploaded", SUCCESS),
                ("مرفوع اليوم", "today_uploaded", ACCENT),
                ("فشل الإجمالي", "total_failed", ERR),
                ("مساحة القرص", "disk_free", WARN)]
        for t, v, c in cols:
            cf = mk_card(self.f)
            cf.pack(side="left", fill="both", expand=True, padx=5)
            tk.Label(cf, text=t, bg=CARD, fg=TXT2, font=FSM).pack(pady=(10, 2))
            tk.Label(cf, textvariable=self.vars[v], bg=CARD, fg=c,
                     font=("Segoe UI Semibold", 16)).pack(pady=(0, 10))
        self.refresh()

    def refresh(self, s=None):
        if s is None:
            s = load_stats()
        daily = s.get("daily", {})
        today = daily.get("uploaded", 0) if daily.get("date") == pt_now().date().isoformat() else 0
        self.vars["total_uploaded"].set(str(s.get("total_uploaded", 0)))
        self.vars["total_failed"].set(str(s.get("total_failed", 0)))
        self.vars["today_uploaded"].set(str(today))
        self.vars["disk_free"].set(f"{disk_free_gb()} GB")

def _shortcut_typing_focus(focused):
    """صحيح عندما يكون التركيز في حقل نصي، فتمنع الاختصارات أحادية الحرف.

    تُستخدم في نافذة المراجعة ونافذة المراجعة السريعة: حرف مثل A أو R أثناء
    الكتابة في العنوان أو البحث يجب أن يُكتب، لا أن ينفّذ أمراً.
    """
    if focused is None:
        return False
    try:
        return focused.winfo_class() in {"Entry", "Text", "TCombobox", "Spinbox"}
    except Exception:
        return False


def initial_rights_form(payload_rights, remembered):
    """قيم نموذج الحقوق الأولية في حوار المراجعة.

    النموذج المُتذكَّر من فيديو سابق في الدورة نفسها يغلب على سجل الفيديو
    الحالي لتوفير إعادة الكتابة؛ الإقرار دائماً False — كل فيديو يحتاج
    تأكيداً صريحاً جديداً، ولا يُورَّث أبداً.
    """
    remembered = remembered or {}
    payload_rights = payload_rights or {}
    return {
        "rights_basis": remembered.get("rights_basis") or payload_rights.get("rights_basis", ""),
        "evidence_reference": remembered.get("evidence_reference") or payload_rights.get("evidence_reference", ""),
        "original_contribution": remembered.get("original_contribution") or payload_rights.get("original_contribution", ""),
        "attested": False,
    }


def wait_for_review_decision(ui_queue, stop_event, payload, poll_interval=0.2):
    request = {"payload": payload, "decision": {}, "ready": threading.Event()}
    ui_queue.put(("review_request", request))
    while not request["ready"].wait(poll_interval):
        if stop_event.is_set():
            request["decision"].update({"action": "cancel"})
            request["ready"].set()
            break
    return request["decision"]


def automatic_rights_preflight_errors(settings):
    return validate_automatic_rights_settings(settings)


def cli_rights_preflight_errors(settings):
    """Explain that headless CLI cannot perform the GUI's per-video review."""
    if not isinstance(settings, dict):
        return ["إعدادات بوابة الحقوق غير صالحة."]
    if settings.get("dry_run"):
        return []
    if str(settings.get("rights_gate_mode") or "strict").strip().lower() == "strict":
        return [
            "وضع --cli لا يعرض نافذة مراجعة لكل فيديو؛ RIGHTS_GATE_MODE=strict يمنع الرفع الآلي. "
            "استخدم الواجهة الرسومية للموافقة اليدوية، أو operator_confirmed بإقرار صادق ومكتمل فقط."
        ]
    return automatic_rights_preflight_errors(settings)


def release_rights_holds_for_auto_mode(items, settings):
    if not isinstance(settings, dict):
        return list(items or []), 0
    if settings.get("dry_run") or settings.get("review_before_upload"):
        return list(items or []), 0
    if automatic_rights_preflight_errors(settings):
        return list(items or []), 0
    return release_rights_holds(items)


# ════════════════════════════════════════════════════
# MAIN APP (V4.0 PRO — WATCH MODE)
# ════════════════════════════════════════════════════
def _is_auth_failure(error):
    """True for credential/auth failures that must circuit-break a cycle.

    Covers HttpError 401/403, google-auth RefreshError (by class name,
    avoiding a hard import cycle in tests), and invalid_grant-style
    messages. Facebook session errors are handled separately.
    """
    if error is None:
        return False
    if isinstance(error, PipelineFailure):
        # A pipeline failure already carries its classified code; its
        # cause text must not be re-scanned. A Facebook download 401
        # ("HTTP Error 401: Unauthorized" from yt-dlp) is a download
        # failure, not dead YouTube credentials.
        return str(error.code) in (AUTH_ERROR, "youtube_auth_required")
    status = _http_status(error)
    if status in (401, 403):
        return True
    if type(error).__name__ in ("RefreshError", "TransportError") and \
            "auth" in type(error).__module__:
        return True
    text = f"{type(error).__name__}: {error}".lower()
    return any(marker in text for marker in (
        "invalid_grant", "unauthorized", "authentication failed",
        "auth_error", "credentials have been revoked",
        "token has been expired or revoked"))


def _is_definitive_youtube_auth_failure(error):
    """Auth failure that must trip the breaker, excluding quota/rate 403s.

    A bare 403 can be quotaExceeded or rateLimitExceeded, which are
    not dead credentials; classify_upload_error separates those reasons
    before its generic 403-is-auth rule.
    """
    status = _http_status(error)
    if status == 401:
        return True
    if status == 403:
        return classify_upload_error(error) == "auth"
    return _is_auth_failure(error)


class App:
    # دالة الإنهاء الجبري عند الإغلاق أثناء عمل عامل؛ قابلة للاستبدال في الاختبارات.
    _exit_fn = staticmethod(os._exit)
    def __init__(self, root):
        self.root = root
        self.root.title(f"FB → YouTube Uploader Pro — v{__version__}")
        self.root.configure(bg=BG)
        self._setup_window()

        self._stop   = threading.Event()
        self._pause  = threading.Event(); self._pause.set()
        self._thread = None
        self._logq   = queue.Queue()
        self._uiq    = queue.Queue()
        self._last_log_replace = False
        self._watching = False
        self._pending_review = None
        # المراجعة السريعة: نموذج الحقوق الأخير (أساس/مرجع/إضافة) يُعبَّأ منه
        # الحوار التالي في الدورة نفسها لتوفير إعادة الكتابة، أما الإقرار
        # فيُصفَّر دائماً فيعيد المستخدم تأكيده لكل فيديو على حدة.
        self._last_rights_form = None
        self._run_review_count = 0
        self._bulk_review_window = None
        self._closing = False

        self._preflight_running = False
        self._facebook_probe_running = False
        self._facebook_probe_thread = None
        self._facebook_network_test_running = False
        self._diagnostic_report_running = False
        self.accounts = load_accounts()
        self.stats    = load_stats()
        self.pages    = load_pages()
        self.page_status = load_page_status()
        self.source_health_history = load_source_health_history()

        # تخطيط grid (صف 0 رأس، صف 1 نوتبوك يتمدد، صف 2-3 قضيب الأزرار):
        # grid يضمن ظهور قضيب الأزرار مهما كان ترتيب البناء،
        # والترتيب (نوتبوك قبل القضيب) يمنع انهياراً متقطعاً في Tcl لإنشاء ttk.Treeview.
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)
        self._apply_styles()
        self._build_header()
        self._build_nb()
        self._build_footer()
        self._load_ui_settings()
        self._sync_bridge_from_ui()
        self._sweep_stale_downloads()
        self._poll()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._update_dialog = None
        self._update_check_running = False
        self.root.after(5000, self._maybe_check_for_updates)
        if self.autostart_var.get():
            self.root.after(1500, self._autostart_watch)

    def _setup_window(self):
        """يضبط حجم النافذة لتناسب الشاشة فعلياً.

        كان الحجم مثبّتاً 1100x880، فيختفي شريط البدء/الإيقاف على أي شاشة أقصر من 880px
        (لابتوبات 768px) rغم أن التخطيط grid — لأن الطلب أكبر من الشاشة نفسها.
        """
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(1100, max(880, screen_w - 60))
        height = min(880, max(560, screen_h - 90))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(840, 540)
        self.root.resizable(True, True)
        logging.info("نافذة %sx%s على شاشة %sx%s", width, height, screen_w, screen_h)

    def _autostart_watch(self):
        if self._closing or self._watching or (self._thread and self._thread.is_alive()):
            return
        self._log("بدء تلقائي للمراقبة (مفعّل في الإعدادات)…")
        self._do_start(True)

    # ─────────── التحديث التلقائي ───────────
    def _maybe_check_for_updates(self):
        """فحص تلقائي بعد البدء: مرة في اليوم كحد أقصى، ولا شيء عند إغلاقه في الإعدادات."""
        if self._closing:
            return
        try:
            if not self.update_check_var.get():
                return
        except Exception:
            return
        try:
            state = load_state()
        except Exception:
            state = {}
        if not updater.should_check_now(state.get("last_update_check")):
            return
        threading.Thread(target=self._update_check_worker, args=(False,), daemon=True).start()

    def _check_for_updates_manual(self):
        """فحص يدوي من زر التحديثات في الرأس: يتجاوز حد مرة في اليوم."""
        if getattr(self, "_update_check_running", False):
            return
        self._update_check_running = True
        self.status_lbl.config(text="جارٍ التحقق من التحديثات…", fg=TXT2)
        threading.Thread(target=self._update_check_worker, args=(True,), daemon=True).start()

    def _update_check_worker(self, manual):
        """خيط الفحص: الشبكة هنا فقط؛ كل لمس للواجهة يمر عبر _uiq."""
        error = []
        try:
            info = updater.check_for_update(
                __version__, on_error=lambda e: error.append(type(e).__name__)
            )
        except Exception:
            info, error = None, ["unexpected"]
        try:
            state = load_state()
            state["last_update_check"] = datetime.now(timezone.utc).isoformat()
            save_state(state)
        except Exception:
            logging.exception("تعذر حفظ وقت آخر فحص للتحديثات")
        if self._closing:
            return
        if info is not None:
            self._uiq.put(("update_available", info))
        else:
            self._uiq.put(("update_check_finished", {"manual": manual, "error": error[0] if error else None}))

    def _show_update_dialog(self, info):
        """نافذة إصدار جديد: تحميل وتثبيت (مجمّد Windows) أو فتح صفحة الإصدار."""
        existing = self._update_dialog
        if existing is not None:
            try:
                if existing["window"].winfo_exists():
                    existing["window"].lift()
                    return
            except tk.TclError:
                pass
        window = tk.Toplevel(self.root)
        window.title(f"تحديث متوفر — v{info.version}")
        window.transient(self.root)
        window.geometry("640x480")
        window.minsize(560, 420)
        tk.Label(
            window,
            text=f"إصدار جديد متوفر: v{info.version}  (الحالي v{__version__})",
            font=("Segoe UI Semibold", 13),
        ).pack(padx=20, pady=(16, 8), anchor="w")
        notes = tk.Text(window, wrap="word", height=14)
        notes.pack(padx=20, fill="both", expand=True)
        notes.insert("1.0", (info.body or "لا توجد ملاحظات إصدار.").strip()[:1500])
        notes.configure(state="disabled")
        status_var = tk.StringVar(value="جاهز للتحميل.")
        tk.Label(window, textvariable=status_var, fg=TXT2).pack(padx=20, pady=8, anchor="w")
        buttons = tk.Frame(window)
        buttons.pack(padx=20, pady=(0, 16), fill="x")
        can_install = updater.is_frozen() and sys.platform.startswith("win")
        if can_install:
            action_btn = Btn(buttons, "تحميل وتثبيت", lambda: self._start_installer_download(info), ACCENT)
        else:
            action_btn = Btn(
                buttons, "فتح صفحة الإصدار",
                lambda: (webbrowser.open(info.html_url), window.destroy()), ACCENT,
            )
        action_btn.pack(side="right")
        Btn(buttons, "لاحقاً", window.destroy, color="#303050").pack(side="right", padx=10)

        def _on_dialog_close():
            self._update_dialog = None
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", _on_dialog_close)
        self._update_dialog = {
            "window": window,
            "status_var": status_var,
            "action_btn": action_btn,
            "downloading": False,
        }

    def _start_installer_download(self, info):
        dlg = self._update_dialog
        if dlg is None or dlg.get("downloading"):
            return
        dlg["downloading"] = True
        dlg["status_var"].set("جارٍ تنزيل المثبّت…")
        dlg["action_btn"].config(state="disabled")

        def _progress(downloaded, total):
            self._uiq.put(("update_download_progress", (downloaded, total)))

        threading.Thread(
            target=self._installer_download_worker, args=(info, _progress), daemon=True
        ).start()

    def _installer_download_worker(self, info, progress_cb):
        try:
            path = updater.download_installer(info, progress_cb=progress_cb)
        except Exception as error:
            self._uiq.put(("update_download_finished", {"error": str(error)}))
            return
        self._uiq.put(("update_download_finished", {"path": str(path)}))

    # ─────────── حفظ واسترجاع إعدادات الواجهة ───────────
    def _collect_ui_values(self):
        """يجمع كل قيم الواجهة الحالية في قاموس (القسم، المفتاح) → قيمة."""
        b = lambda var: "true" if var.get() else "false"
        # PEntry.val() تُرجع "" حين النص الظاهر مجرد placeholder
        # (مثل CREDIT_LINE «مثال: تابعونا…»)؛ get() كانت تحفظ المثال
        # نفسه قيمةً حقيقية في config.ini.
        g = lambda w: w.val() if hasattr(w, "val") else w.get()
        return {
            ("SETTINGS", "VIDEO_DIRECTORY"): self.video_directory_e.get().strip(),
            ("SETTINGS", "CLIENT_SECRETS_FILE"): self.client_secrets_e.get().strip(),
            ("SETTINGS", "ACCOUNT"): self.acc_var.get(),
            ("SETTINGS", "PRIVACY"): self.priv_var.get(),
            ("SETTINGS", "HEADLESS"): b(self.headless_var),
            ("SETTINGS", "DELETE_AFTER_UPLOAD"): b(self.del_after_var),
            ("SETTINGS", "REMOVE_TAGS"): b(self.remove_tags_var),
            ("SETTINGS", "BETWEEN_VIDEOS"): g(self.delay_e),
            ("SETTINGS", "DAILY_UPLOAD_LIMIT"): g(self.quota_e),
            ("SETTINGS", "MAX_ATTEMPTS"): g(self.max_att_e),
            ("SETTINGS", "MIN_DISK_GB"): g(self.disk_e),
            ("SETTINGS", "DRY_RUN"): b(self.dry_run_var),
            ("SETTINGS", "CHECK_FOR_UPDATES"): b(self.update_check_var),
            ("WATCH", "INTERVAL_MINUTES"): g(self.interval_e),
            ("WATCH", "FAST_SCRAPE"): b(self.fast_scrape_var),
            ("WATCH", "AUTO_START"): b(self.autostart_var),
            ("STUDIO", "TITLE_PREFIX"): g(self.title_prefix_e),
            ("STUDIO", "TITLE_SUFFIX"): g(self.title_suffix_e),
            ("STUDIO", "CATEGORY"): YT_CATEGORIES.get(
                self.cat_var.get(), str(self.cat_var.get() or "25")),
            ("STUDIO", "TITLE_OPTIMIZE"): b(self.title_opt_var),
            ("STUDIO", "PRESERVE_FACEBOOK_TITLE"): b(self.preserve_facebook_title_var),
            ("STUDIO", "OMIT_SOURCE_PAGE_NAME_FROM_TITLE"): b(self.omit_source_page_name_var),
            ("STUDIO", "AUTO_SHORTS"): b(self.auto_shorts_var),
            ("STUDIO", "AUTO_HASHTAGS"): b(self.auto_tags_var),
            ("STUDIO", "DEDUPE_CONTENT"): b(self.dedupe_var),
            ("STUDIO", "CREDIT_LINE"): g(self.credit_e),
            ("STUDIO", "EXTRA_DESCRIPTION"): self.desc_e.get("1.0", "end").strip(),
            ("STUDIO", "TAGS"): g(self.tags_e),
            ("STUDIO", "LOGO_ENABLED"): b(self.logo_enabled_var),
            ("STUDIO", "LOGO_PATH"): self.logo_path_var.get(),
            ("STUDIO", "LOGO_POSITION"): self.logo_pos_var.get(),
            ("STUDIO", "LOGO_SCALE"): g(self.logo_scale_e),
            ("STUDIO", "LOGO_OPACITY"): g(self.logo_op_e),
            ("STUDIO", "LOGO_COVER_WIDTH"): g(self.logo_cover_width_e),
            ("STUDIO", "LOGO_COVER_OLD"): b(self.cover_old_var),
            ("STUDIO", "LOGO_PLATE"): b(self.plate_var),
            ("STUDIO", "LOGO_SECONDARY"): b(self.secondary_var),
            ("STUDIO", "LOGO_SECONDARY_COVER_OLD"): b(self.secondary_cover_var),
            ("STUDIO", "PLAYLIST_ID"): g(self.playlist_e),
            ("STUDIO", "REVIEW_BEFORE_UPLOAD"): b(self.review_before_upload_var),
            ("STUDIO", "RIGHTS_AUTO_DRAFT"): b(self.rights_auto_draft_var),
            ("STUDIO", "RIGHTS_GATE_MODE"): self.rights_gate_var.get(),
            ("STUDIO", "RIGHTS_OPERATOR_BASIS"): self.rights_basis_var.get(),
            ("STUDIO", "RIGHTS_OPERATOR_STATEMENT"): self.rights_statement_e.get().strip(),
            ("STUDIO", "RIGHTS_OPERATOR_EVIDENCE"): self.rights_evidence_e.get().strip(),
            ("STUDIO", "THUMBNAIL_ENABLED"): b(self.thumbnail_var),
            ("STUDIO", "SHORTS_CUT"): b(self.shorts_cut_var),
            ("STUDIO", "MIN_DURATION"): g(self.min_dur_e),
            ("STUDIO", "MAX_DURATION"): g(self.max_dur_e),
            ("STUDIO", "SCHEDULE"): b(self.sched_var),
            ("STUDIO", "SCHEDULE_MIN"): g(self.min_d),
            ("STUDIO", "SCHEDULE_MAX"): g(self.max_d),
            ("STUDIO", "COOKIES_FILE"): self.cookies_path_var.get(),
            ("STUDIO", "COOKIES_ENABLED"): b(self.cookies_enabled_var),
            ("STUDIO", "TELEGRAM_TOKEN"): g(self.tg_token_e),
            ("STUDIO", "TELEGRAM_CHAT_ID"): g(self.tg_chat_e),
            ("STUDIO", "TELEGRAM_ERRORS"): b(self.tg_errors_var),
            ("BRIDGE", "ENABLED"): b(self.bridge_enabled_var),
            ("BRIDGE", "PORT"): g(self.bridge_port_e),
            ("BRIDGE", "TOKEN"): g(self.bridge_token_e),
            ("BRIDGE", "AUTOSTART"): b(self.bridge_autostart_var),
            ("STUDIO", "PG_SCROLL"): g(self.pg_scroll),
            ("STUDIO", "PG_LIMIT"): g(self.pg_limit),
            ("AI", "ENABLED"): b(self.ai_enabled_var),
            ("AI", "MODEL"): self.ai_model_var.get(),
            ("AI", "STYLE"): self.ai_style_var.get(),
            ("AI", "TRANSCRIBE_LOCAL"): b(self.local_transcription_var),
            ("AI", "TRANSCRIPTION_MODEL"): self.transcription_model_var.get(),
            ("AI", "TRANSCRIPTION_DEVICE"): self.transcription_device_var.get(),
            ("SAFETY", "ENABLED"): b(self.content_review_enabled_var),
            ("SAFETY", "ALLOW_PUBLIC_AUTOMATION"): b(self.allow_public_automation_var),
            ("SAFETY", "CUTTER_ROOT"): self.cutter_root_var.get().strip(),
            ("SAFETY", "CUTTER_PYTHON"): self.cutter_python_var.get().strip(),
        }

    def _bridge_is_busy(self):
        return bool(self._watching or (self._thread is not None and self._thread.is_alive()))

    def _on_bridge_enabled_toggle(self):
        """إطفاء خانة تفعيل الجسر يطفئ خانة التشغيل التلقائي معها.

        التشغيل التلقائي بلا جسر مفعّل حالة يرفضها التحقق؛ إطفاؤها هنا
        يمنع حفظ إعداد متناقض أو بقاء تسجيل Run لجسر معطّل.
        """
        if not self.bridge_enabled_var.get():
            self.bridge_autostart_var.set(False)

    def _sync_bridge_from_ui(self):
        """يطابق خادم الجسر مع الإعدادات المحفوظة ويحدّث مؤشر الحالة."""
        if getattr(self, "_closing", False):
            return
        server, error = sync_bridge_server(
            is_busy_cb=self._bridge_is_busy, log_cb=self._log)
        sync_bridge_autostart(log_cb=self._log)
        label = getattr(self, "bridge_status_lbl", None)
        if label is None:
            return
        if error:
            label.config(text=f"الجسر متوقف: {error}", fg=ERR)
            self._log(f"تعذر بدء جسر التقارير: {error}")
        elif server is not None and server.running:
            label.config(
                text=f"الجسر يعمل على 127.0.0.1:{server.port} — اعرضه بـ tailscale serve.",
                fg=SUCCESS)
        else:
            label.config(text="الجسر متوقف.", fg=TXT2)

    def _generate_bridge_token(self):
        token = bridge_module.generate_token()
        self.bridge_token_e.delete(0, "end")
        if hasattr(self.bridge_token_e, "_on"):
            self.bridge_token_e._on = False
        self.bridge_token_e.config(fg=TXT)
        self.bridge_token_e.insert(0, token)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(token)
        except Exception:
            pass
        self._log("وُلّد رمز جسر جديد ونُسخ إلى الحافظة؛ احفظ الإعدادات لتفعيله.")
        messagebox.showinfo(
            "رمز الجسر",
            "وُلّد رمز جديد ونُسخ إلى الحافظة:\n\n"
            f"{token}\n\n"
            "احفظ الإعدادات، ثم أدخل الرمز في Muse عبر بطاقة الاعتماد "
            "الآمنة فقط — لا تلصقه في المحادثة أبداً. توليد رمز جديد "
            "يبطل القديم فور حفظه.",
            parent=self.root,
        )

    def _note_side_saved_values(self, values):
        """يحدّث خط الأساس بعد حفظ جانبي ناجح لمفاتيحه فقط.

        بلا هذا يبقى خط الأساس أقدم من القيمة المحفوظة جانبياً، فيبدو
        الحقل «معدّلاً» في الحفظ الرئيسي التالي ويدهس أي تعديل خارجي
        أحدث على القرص رغم أن المستخدم لم يمسّه منذ الحفظ الجانبي.
        مفاتيح خارج خط الأساس (PROXY مثلاً) لا تُضاف؛ تعديلات واجهة
        غير محفوظة في مفاتيح أخرى تبقى ظاهرة كتعديلات.
        """
        baseline = getattr(self, "_ui_values_baseline", None)
        if isinstance(baseline, dict) and baseline:
            for key, value in values.items():
                if key in baseline:
                    baseline[key] = value

    def _save_ui_settings(self):
        try:
            collected = self._collect_ui_values()
            baseline = getattr(self, "_ui_values_baseline", None)
            if isinstance(baseline, dict) and baseline:
                # Write only keys the user actually changed since load.
                # Writing every collected value clobbered newer external
                # edits (e.g. a rotated bridge token/enabled/autostart
                # changed on disk while the GUI was open).
                values = {
                    key: value for key, value in collected.items()
                    if not _ui_values_equal(baseline.get(key), value, key)
                }
            else:
                values = collected
            saved = save_ui_values(
                values, os.path.join(APP_DIRECTORY, "config.ini")
            )
            if saved:
                self._ui_values_baseline = dict(collected)
            if not saved:
                self._log("تعذر حفظ الإعدادات في config.ini؛ لم يبدأ التشغيل.")
                return False
            self._log("حُفظت الإعدادات المحلية.")
            self._sync_bridge_from_ui()
            return True
        except Exception as error:
            safe_error = redact_sensitive_text(error)
            self._log(f"تعذر حفظ الإعدادات: {safe_error}")
            if not getattr(self, "_closing", False):
                try:
                    messagebox.showerror("تعذر حفظ الإعدادات", safe_error, parent=self.root)
                except Exception:
                    pass
            return False

    def _save_facebook_cookie_settings(self):
        proxy_text = self.facebook_proxy_var.get().strip()
        try:
            proxy = _selenium_proxy_server(proxy_text) if proxy_text else ""
            timeout = int(self.facebook_network_timeout_var.get())
            if not 10 <= timeout <= 15:
                raise ValueError("اختر مهلة بين 10 و15 ثانية لكل مسار.")
        except (AttributeError, ValueError) as error:
            self._log(f"إعداد شبكة Facebook غير صالح: {error}")
            messagebox.showerror("إعداد شبكة غير صالح", str(error), parent=self.root)
            return
        values = {
            ("STUDIO", "COOKIES_ENABLED"): str(bool(self.cookies_enabled_var.get())).lower(),
            ("STUDIO", "COOKIES_FILE"): self.cookies_path_var.get().strip(),
            ("WATCH", "PROXY"): proxy,
            ("WATCH", "NETWORK_PREFLIGHT_TIMEOUT"): str(timeout),
        }
        try:
            saved = save_ui_values(values, os.path.join(APP_DIRECTORY, "config.ini"))
        except Exception as error:
            self._log(f"تعذر حفظ إعدادات Facebook: {error}")
            return
        if saved:
            if not config.has_section("WATCH"):
                config.add_section("WATCH")
            config.set("WATCH", "PROXY", proxy)
            config.set("WATCH", "NETWORK_PREFLIGHT_TIMEOUT", str(timeout))
            self.facebook_proxy_var.set(proxy)
            self._note_side_saved_values(values)
            self._log("حُفظت إعدادات Facebook والشبكة؛ سيستخدمها الاختبار والدورة التالية.")
        else:
            self._log("تعذر حفظ إعدادات Facebook في config.ini.")

    def _test_facebook_network(self):
        if self._facebook_network_test_running:
            return
        try:
            proxy_text = self.facebook_proxy_var.get().strip()
            proxy = _selenium_proxy_server(proxy_text) if proxy_text else ""
            timeout = int(self.facebook_network_timeout_var.get())
            if not 10 <= timeout <= 15:
                raise ValueError("اختر مهلة بين 10 و15 ثانية لكل مسار.")
            force_ipv4 = config.getboolean("WATCH", "FORCE_IPV4", fallback=True)
        except (ValueError, configparser.Error) as error:
            messagebox.showerror("إعداد شبكة غير صالح", str(error), parent=self.root)
            return
        self._facebook_network_test_running = True
        self.facebook_network_test_button.config(state="disabled")
        self.facebook_network_status_var.set("جارٍ اختبار اتصال TCP بفيسبوك…")

        def worker():
            try:
                route = facebook_network_route(proxy, force_ipv4, timeout=timeout)
            except Exception:
                logging.exception("Facebook network test failed unexpectedly")
                route = None
            self._uiq.put(("facebook_network_test_finished", {
                "route": route,
                "timeout": timeout,
                "proxy": bool(proxy),
            }))

        threading.Thread(target=worker, daemon=True, name="facebook-network-test").start()

    def _apply_ui_values(self, values):
        def text(w, v):
            try:
                w.delete(0, "end")
                if hasattr(w, "_on"):
                    w._on = False
                w.config(fg=TXT)
                w.insert(0, v)
            except Exception:
                pass

        def choice(var, v, options):
            # Unknown values are preserved as-is instead of being reset
            # to a default on the next save (account/category/model/
            # logo choices written by a newer version or by hand).
            var.set(v)

        def onoff(var, v):
            # Same semantics as configparser.getboolean.
            var.set(str(v).strip().lower() in ("1", "true", "yes", "on"))

        for (section, key), v in values.items():
            try:
                if (section, key) == ("SETTINGS", "ACCOUNT"):
                    self.acc_var.set(v)
                elif (section, key) == ("SETTINGS", "VIDEO_DIRECTORY"):
                    text(self.video_directory_e, v)
                elif (section, key) == ("SETTINGS", "CLIENT_SECRETS_FILE"):
                    text(self.client_secrets_e, v)
                elif (section, key) == ("SETTINGS", "PRIVACY"):
                    self.priv_var.set(v)
                elif (section, key) == ("SETTINGS", "HEADLESS"):
                    onoff(self.headless_var, v)
                elif (section, key) == ("SETTINGS", "DELETE_AFTER_UPLOAD"):
                    onoff(self.del_after_var, v)
                elif (section, key) == ("SETTINGS", "REMOVE_TAGS"):
                    onoff(self.remove_tags_var, v)
                elif (section, key) == ("SETTINGS", "BETWEEN_VIDEOS"):
                    text(self.delay_e, v)
                elif (section, key) == ("SETTINGS", "DAILY_UPLOAD_LIMIT"):
                    text(self.quota_e, v)
                elif (section, key) == ("SETTINGS", "MAX_ATTEMPTS"):
                    text(self.max_att_e, v)
                elif (section, key) == ("SETTINGS", "MIN_DISK_GB"):
                    text(self.disk_e, v)
                elif (section, key) == ("SETTINGS", "DRY_RUN"):
                    onoff(self.dry_run_var, v)
                elif (section, key) == ("SETTINGS", "CHECK_FOR_UPDATES"):
                    onoff(self.update_check_var, v)
                elif (section, key) == ("WATCH", "INTERVAL_MINUTES"):
                    text(self.interval_e, v)
                elif (section, key) == ("WATCH", "FAST_SCRAPE"):
                    onoff(self.fast_scrape_var, v)
                elif (section, key) == ("WATCH", "AUTO_START"):
                    onoff(self.autostart_var, v)
                elif (section, key) == ("STUDIO", "TITLE_PREFIX"):
                    text(self.title_prefix_e, v)
                elif (section, key) == ("STUDIO", "TITLE_SUFFIX"):
                    text(self.title_suffix_e, v)
                elif (section, key) == ("STUDIO", "CATEGORY"):
                    labels = list(YT_CATEGORIES.keys())
                    # Unknown category id/label is kept verbatim.
                    label = v if v in labels else next(
                        (k for k, i in YT_CATEGORIES.items() if i == v), v)
                    self.cat_var.set(label)
                elif (section, key) == ("STUDIO", "PRESERVE_FACEBOOK_TITLE"):
                    onoff(self.preserve_facebook_title_var, v)
                elif (section, key) == ("STUDIO", "TITLE_OPTIMIZE"):
                    onoff(self.title_opt_var, v)
                elif (section, key) == ("STUDIO", "OMIT_SOURCE_PAGE_NAME_FROM_TITLE"):
                    onoff(self.omit_source_page_name_var, v)
                elif (section, key) == ("STUDIO", "AUTO_SHORTS"):
                    onoff(self.auto_shorts_var, v)
                elif (section, key) == ("STUDIO", "AUTO_HASHTAGS"):
                    onoff(self.auto_tags_var, v)
                elif (section, key) == ("STUDIO", "DEDUPE_CONTENT"):
                    onoff(self.dedupe_var, v)
                elif (section, key) == ("STUDIO", "CREDIT_LINE"):
                    text(self.credit_e, v)
                elif (section, key) == ("STUDIO", "EXTRA_DESCRIPTION"):
                    self.desc_e.delete("1.0", "end")
                    self.desc_e.insert("1.0", v)
                elif (section, key) == ("STUDIO", "TAGS"):
                    text(self.tags_e, v)
                elif (section, key) == ("STUDIO", "LOGO_ENABLED"):
                    onoff(self.logo_enabled_var, v)
                elif (section, key) == ("STUDIO", "LOGO_PATH"):
                    self.logo_path_var.set(_app_path(v) if v.strip() else "")
                elif (section, key) == ("STUDIO", "LOGO_POSITION"):
                    choice(self.logo_pos_var, v, list(LOGO_POSITIONS.keys()))
                elif (section, key) == ("STUDIO", "LOGO_SCALE"):
                    text(self.logo_scale_e, v)
                elif (section, key) == ("STUDIO", "LOGO_OPACITY"):
                    text(self.logo_op_e, v)
                elif (section, key) == ("STUDIO", "LOGO_COVER_WIDTH"):
                    text(self.logo_cover_width_e, v)
                elif (section, key) == ("STUDIO", "LOGO_COVER_OLD"):
                    onoff(self.cover_old_var, v)
                elif (section, key) == ("STUDIO", "LOGO_PLATE"):
                    onoff(self.plate_var, v)
                elif (section, key) == ("STUDIO", "LOGO_SECONDARY"):
                    onoff(self.secondary_var, v)
                elif (section, key) == ("STUDIO", "LOGO_SECONDARY_COVER_OLD"):
                    onoff(self.secondary_cover_var, v)
                elif (section, key) == ("STUDIO", "PLAYLIST_ID"):
                    text(self.playlist_e, v)
                elif (section, key) == ("STUDIO", "REVIEW_BEFORE_UPLOAD"):
                    onoff(self.review_before_upload_var, v)
                elif (section, key) == ("STUDIO", "RIGHTS_AUTO_DRAFT"):
                    onoff(self.rights_auto_draft_var, v)
                elif (section, key) == ("STUDIO", "RIGHTS_GATE_MODE"):
                    self.rights_gate_var.set(v)
                elif (section, key) == ("STUDIO", "RIGHTS_OPERATOR_BASIS"):
                    self.rights_basis_var.set(v)
                elif (section, key) == ("STUDIO", "RIGHTS_OPERATOR_STATEMENT"):
                    text(self.rights_statement_e, v)
                elif (section, key) == ("STUDIO", "RIGHTS_OPERATOR_EVIDENCE"):
                    text(self.rights_evidence_e, v)
                elif (section, key) == ("STUDIO", "THUMBNAIL_ENABLED"):
                    onoff(self.thumbnail_var, v)
                elif (section, key) == ("STUDIO", "SHORTS_CUT"):
                    onoff(self.shorts_cut_var, v)
                elif (section, key) == ("STUDIO", "MIN_DURATION"):
                    text(self.min_dur_e, v)
                elif (section, key) == ("STUDIO", "MAX_DURATION"):
                    text(self.max_dur_e, v)
                elif (section, key) == ("STUDIO", "SCHEDULE"):
                    onoff(self.sched_var, v)
                elif (section, key) == ("STUDIO", "SCHEDULE_MIN"):
                    text(self.min_d, v)
                elif (section, key) == ("STUDIO", "SCHEDULE_MAX"):
                    text(self.max_d, v)
                elif (section, key) == ("STUDIO", "COOKIES_FILE"):
                    self.cookies_path_var.set(v)
                elif (section, key) == ("STUDIO", "COOKIES_ENABLED"):
                    onoff(self.cookies_enabled_var, v)
                elif (section, key) == ("STUDIO", "TELEGRAM_TOKEN"):
                    text(self.tg_token_e, v)
                elif (section, key) == ("STUDIO", "TELEGRAM_CHAT_ID"):
                    text(self.tg_chat_e, v)
                elif (section, key) == ("STUDIO", "TELEGRAM_ERRORS"):
                    onoff(self.tg_errors_var, v)
                elif (section, key) == ("BRIDGE", "ENABLED"):
                    onoff(self.bridge_enabled_var, v)
                elif (section, key) == ("BRIDGE", "PORT"):
                    text(self.bridge_port_e, v)
                elif (section, key) == ("BRIDGE", "TOKEN"):
                    text(self.bridge_token_e, v)
                elif (section, key) == ("BRIDGE", "AUTOSTART"):
                    onoff(self.bridge_autostart_var, v)
                elif (section, key) == ("STUDIO", "PG_SCROLL"):
                    text(self.pg_scroll, v)
                elif (section, key) == ("STUDIO", "PG_LIMIT"):
                    text(self.pg_limit, v)
                elif (section, key) == ("AI", "ENABLED"):
                    onoff(self.ai_enabled_var, v)
                elif (section, key) == ("AI", "MODEL"):
                    choice(self.ai_model_var, v, GEMINI_MODELS)
                elif (section, key) == ("AI", "STYLE"):
                    choice(self.ai_style_var, v, list(AI_STYLES.keys()))
                elif (section, key) == ("AI", "TRANSCRIBE_LOCAL"):
                    onoff(self.local_transcription_var, v)
                elif (section, key) == ("AI", "TRANSCRIPTION_MODEL"):
                    choice(self.transcription_model_var, v, TRANSCRIPTION_MODELS)
                elif (section, key) == ("AI", "TRANSCRIPTION_DEVICE"):
                    # config يقبل CUDA بأي حالة أحرف (التحقق وCLI يطبّعان)؛
                    # بلا تطبيع هنا كانت الواجهة تعيدها auto عند أول حفظ.
                    choice(self.transcription_device_var,
                           str(v).strip().lower(), TRANSCRIPTION_DEVICES)
                elif (section, key) == ("SAFETY", "ENABLED"):
                    safety_value = str(v).strip().lower()
                    if safety_value in ("1", "true", "yes", "on"):
                        self.content_review_enabled_var.set(True)
                    elif safety_value in ("0", "false", "no", "off"):
                        self.content_review_enabled_var.set(False)
                    else:
                        self.content_review_enabled_var.set(True)
                elif (section, key) == ("SAFETY", "ALLOW_PUBLIC_AUTOMATION"):
                    onoff(self.allow_public_automation_var, v)
                elif (section, key) == ("SAFETY", "CUTTER_ROOT"):
                    self.cutter_root_var.set(v)
                elif (section, key) == ("SAFETY", "CUTTER_PYTHON"):
                    self.cutter_python_var.set(v)
            except Exception:
                continue

    def _sweep_stale_downloads(self):
        """ينظف بقايا المحاولات في المجلد المضبوط فعلياً، لا الافتراضي فقط."""
        configured = _app_path(self.video_directory_e.get().strip() or VIDEO_DIRECTORY)
        target = configured if os.path.isdir(configured) else VIDEO_DIRECTORY
        try:
            removed = cleanup_stale_attempt_dirs(target)
        except OSError:
            logging.exception("تعذر تنظيف مجلدات التنزيل المؤقتة القديمة")
            return
        if removed:
            # كان يُوضع tuple خاطئ في طابور السجل فيظهر السطر كنص «log».
            self._log(f"حُذف {removed} مجلد تنزيل مؤقت متبقٍ من تشغيل سابق انهار.")

    def _load_ui_settings(self):
        """يعيد كل إعدادات الواجهة من config.ini — لا إعادة إدخال بعد إعادة الفتح."""
        try:
            values = load_ui_values()
            self._apply_ui_values(values)
            # خط الأساس من القيم كما تجمعها الواجهة بعد التطبيق، لا من
            # نص القرص الخام: التطبيق يحوّل LOGO_PATH لمسار مطلق،
            # وTRANSCRIPTION_DEVICE لحروف صغيرة، ويقصّ EXTRA_DESCRIPTION،
            # ويحوّل CATEGORY لمعرّفه — فمقارنة الخام بالمجموع كانت
            # تعدّها «معدّلة» وتدهس تعديلاً خارجياً عند أول حفظ.
            try:
                self._ui_values_baseline = dict(self._collect_ui_values())
            except Exception:
                self._ui_values_baseline = dict(values)
        except Exception as error:
            self._log(f"تعذر تحميل الإعدادات: {error}")

    def _cancel_pending_review(self):
        request = self._pending_review
        if not request:
            return
        if not request["ready"].is_set():
            request["decision"].update({"action": "cancel"})
            request["ready"].set()
        job = request.get("preview_job")
        window = request.get("window")
        if job is not None and job[0] is not None and window is not None:
            try:
                window.after_cancel(job[0])
            except tk.TclError:
                pass
            job[0] = None
        if window is not None:
            try:
                if window.winfo_exists():
                    window.destroy()
            except tk.TclError:
                pass
        self._pending_review = None

    def _cancel_poll(self):
        """يلغي نبضة الواجهة المجدولة قبل الإغلاق.

        destroy() لا يلغي after؛ النبضة المعلّقة تُنفَّذ بعد تدمير الجذر
        فتطبع «invalid command name …_poll» في الطرفية عند كل خروج.
        """
        job = getattr(self, "_poll_after_id", None)
        self._poll_after_id = None
        if job is None:
            return
        try:
            self.root.after_cancel(job)
        except tk.TclError:
            pass

    def _on_close(self):
        if self._closing:
            return
        self._closing = True
        stop_bridge_server()
        self._cancel_poll()
        self._stop.set()
        self._cancel_pending_review()
        self._save_ui_settings()
        self._close_deadline = time.monotonic() + CLOSE_WAIT_SECONDS
        self._finish_close_when_idle()

    def _finish_close_when_idle(self):
        """ينتظر العامل مهلة قصيرة ثم يغلق؛ لا انتظار أبدي.

        العامل غير daemon وقد يعلق داخل OAuth تفاعلي أو Selenium بلا
        stop_event؛ بلا مهلة كان الإغلاق ينتظر إلى الأبد والنافذة تبقى
        «جارٍ الإنهاء». خيط فحص Facebook daemon أصلاً فلا يُنتظر.
        """
        worker = self._thread
        busy = worker is not None and worker.is_alive()
        deadline = getattr(self, "_close_deadline", None)
        if deadline is None:
            deadline = time.monotonic() + CLOSE_WAIT_SECONDS
            self._close_deadline = deadline
        if busy and time.monotonic() < deadline:
            self.status_lbl.config(text="جارٍ إنهاء العمل بأمان…", fg=WARN)
            self.root.after(100, self._finish_close_when_idle)
            return
        if busy:
            logging.warning("إغلاق الواجهة بعد مهلة الانتظار؛ العامل ما زال يعمل وسيُنهى مع العملية.")
        self.root.destroy()
        if busy:
            # العامل غير daemon: تاركًا العملية تعيش بعد destroy() كانت تُبقي
            # النافذة ميتة والمعالج حيّاً بلا سبب. إنهاء حاسم بعد إغلاق النافذة،
            # برمز خروج غير صفري لأن العملية قُطعت قبل إتمامها (قابل للحقن للاختبار).
            self._exit_fn(3)

    # ─────────── بناء الواجهة ───────────
    def _apply_styles(self):
        s = ttk.Style(); s.theme_use("clam")
        s.configure("TProgressbar", troughcolor=INP, background=ACCENT, borderwidth=0, thickness=12)
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=CARD, foreground=TXT2, padding=[20, 10], font=FB)
        s.map("TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        s.configure("Treeview", background=CARD, foreground=TXT, rowheight=32,
                    fieldbackground=CARD, font=FB, borderwidth=0)
        s.configure("Treeview.Heading", background=PANEL, foreground=ACCENT, font=FS, relief="flat")
        s.map("Treeview", background=[("selected", ACCENT)])
        s.configure("TCombobox", fieldbackground=INP, background=CARD, foreground=TXT,
                    selectbackground=ACCENT, font=FB)
        s.configure("TCheckbutton", background=BG, foreground=TXT, font=FB)

    def _build_header(self):
        h = tk.Frame(self.root, bg=PANEL, pady=16)
        h.grid(row=0, column=0, sticky="ew")
        inner = tk.Frame(h, bg=PANEL); inner.pack(padx=24)
        tk.Label(inner, text="", bg=PANEL, fg=ACCENT, font=("Segoe UI", 26)).pack(side="left", padx=(0, 15))
        tl = tk.Frame(inner, bg=PANEL); tl.pack(side="left")
        tk.Label(tl, text="FB → YouTube PRO", bg=PANEL, fg=TXT,
                 font=("Segoe UI Semibold", 18, "bold")).pack(anchor="w")
        tk.Label(tl, text=f"مراقبة + استوديو + بوابة أمان + سجل حقوق محكوم  •  v{__version__}",
                 bg=PANEL, fg=TXT2, font=FSM).pack(anchor="w")
        Btn(inner, "الإحصائيات", lambda: self.nb.select(self.t_dash), color="#303050").pack(side="right")
        Btn(inner, "التحديثات", self._check_for_updates_manual, color="#303050").pack(side="right", padx=(0, 10))
        tk.Frame(self.root, bg=ACCENT, height=2).grid(row=4, column=0, sticky="ew")

    def _build_nb(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.grid(row=1, column=0, sticky="nsew", padx=16, pady=(12, 0))

        self.t_watch = tk.Frame(self.nb, bg=BG)
        self.t_pages = tk.Frame(self.nb, bg=BG)
        self.t_facebook = tk.Frame(self.nb, bg=BG)
        self.t_yt    = tk.Frame(self.nb, bg=BG)
        self.t_opts  = tk.Frame(self.nb, bg=BG)
        self.t_advanced = tk.Frame(self.nb, bg=BG)
        self.t_studio = tk.Frame(self.nb, bg=BG)
        self.t_ai    = tk.Frame(self.nb, bg=BG)
        self.t_log   = tk.Frame(self.nb, bg=BG)
        self.t_accs  = tk.Frame(self.nb, bg=BG)
        self.t_dash  = tk.Frame(self.nb, bg=BG)

        self.nb.add(self.t_watch, text="  المراقبة المستمرة  ")
        self.nb.add(self.t_pages, text="  الصفحات  ")
        self.nb.add(self.t_facebook, text="  Facebook  ")
        self.nb.add(self.t_yt,    text="  يوتيوب  ")
        self.nb.add(self.t_studio, text="  الاستوديو  ")
        self.nb.add(self.t_ai,    text="  الذكاء الاصطناعي  ")
        self.nb.add(self.t_opts,  text="  خيارات متقدمة  ")
        self.nb.add(self.t_advanced, text="  المسارات المحلية  ")
        self.nb.add(self.t_log,   text="  السجل  ")
        self.nb.add(self.t_accs,  text="  الحسابات  ")
        self.nb.add(self.t_dash,  text="  لوحة التحكم  ")

        self._tab_watch()
        self._tab_pages()
        self._tab_youtube()
        self._tab_options()
        self._tab_advanced()
        self._tab_studio()
        self._tab_facebook()
        self._tab_ai()
        self._tab_log()
        self._tab_accounts()
        self._tab_dashboard()

    # ─────────── تبويب المراقبة ───────────
    def _read_autostart(self):
        try:
            cfg = configparser.ConfigParser(interpolation=None)
            cfg.read(os.path.join(APP_DIRECTORY, "config.ini"), encoding="utf-8-sig")
            return cfg.get("WATCH", "AUTO_START", fallback="false").strip().lower() in ("1", "true", "yes")
        except (configparser.Error, OSError, UnicodeError):
            return False

    def _save_autostart(self):
        try:
            config_path = os.path.join(APP_DIRECTORY, "config.ini")
            cfg = configparser.ConfigParser(interpolation=None)
            cfg.read(config_path, encoding="utf-8-sig")
            if not cfg.has_section("WATCH"):
                cfg.add_section("WATCH")
            auto_start = "true" if self.autostart_var.get() else "false"
            cfg.set("WATCH", "AUTO_START", auto_start)
            _write_config_atomically(cfg, config_path)
            _harden_secret_file(config_path, self._log)
            self._note_side_saved_values({("WATCH", "AUTO_START"): auto_start})
            self._log("حُفظ إعداد البدء التلقائي في config.ini")
        except (configparser.Error, OSError, UnicodeError) as error:
            self._log(f"تعذر حفظ config.ini: {error}")

    def _tab_watch(self):
        out = tk.Frame(self.t_watch, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)

        sec(out, "وضع المراقبة المستمرة — لا يتوقف أبداً", "")
        c = mk_card(out); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")

        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=4)
        tk.Label(r1, text="الفحص كل (دقيقة):", bg=CARD, fg=TXT, width=20, anchor="e").pack(side="left")
        self.interval_e = PEntry(r1, width=8); self.interval_e.insert(0, "10")
        self.interval_e.pack(side="left", padx=10, ipady=4)
        tk.Label(r1, text="كل دورة تكشف الريلز الجديدة وترفعها فوراً، ثم تنتظر وتعيد الفحص.",
                 bg=CARD, fg=TXT2, font=FSM).pack(side="left", padx=10)

        r2 = tk.Frame(inn, bg=CARD); r2.pack(fill="x", pady=4)
        self.fast_scrape_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(r2, text="السحب السريع بدون متصفح (yt-dlp أولاً، والمتصفح احتياطي تلقائي)",
                        variable=self.fast_scrape_var).pack(anchor="w")
        self.autostart_var = tk.BooleanVar(value=self._read_autostart())
        ttk.Checkbutton(inn, text="بدء المراقبة تلقائياً عند فتح البرنامج (للتشغيل الدائم مع بدء Windows)",
                        variable=self.autostart_var,
                        command=self._save_autostart).pack(anchor="w", pady=4)

        self.countdown_var = tk.StringVar(value="المراقبة متوقفة")
        tk.Label(inn, textvariable=self.countdown_var, bg=CARD, fg=INFO,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w", pady=(8, 0))

        sec(out, "حالة الصفحات المراقبة", "")
        self.watch_health_var = tk.StringVar(value="")
        self.watch_health_label = tk.Label(
            out, textvariable=self.watch_health_var, bg=BG, fg=INFO, font=FSM, anchor="w"
        )
        self.watch_health_label.pack(anchor="w", pady=(2, 6))
        tf = mk_card(out); tf.pack(fill="both", expand=True)
        cols = ("الصفحة", "آخر فحص", "روابط", "جديدة", "الحالة", "تتابع الفشل", "آخر نجاح", "الإجراء المقترح")
        self.wtree = ttk.Treeview(tf, columns=cols, show="headings", height=6, selectmode="browse")
        for cl, w in zip(cols, [180, 125, 55, 55, 155, 75, 130, 310]):
            self.wtree.heading(cl, text=cl)
            self.wtree.column(cl, width=w, anchor="center")
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.wtree.yview)
        hsb = ttk.Scrollbar(tf, orient="horizontal", command=self.wtree.xview)
        self.wtree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tf.grid_rowconfigure(0, weight=1)
        tf.grid_columnconfigure(0, weight=1)
        self.wtree.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.wtree.tag_configure("healthy", foreground=SUCCESS)
        self.wtree.tag_configure("attention", foreground=WARN)
        self.wtree.tag_configure("waiting", foreground=TXT2)
        self._refresh_watch_tree()

        history_card = mk_card(out)
        history_card.pack(fill="x", pady=(8, 0))
        history_inner = tk.Frame(history_card, bg=CARD, padx=10, pady=5)
        history_inner.pack(fill="x")
        self.source_health_history_var = tk.StringVar(value="")
        tk.Label(
            history_inner,
            textvariable=self.source_health_history_var,
            bg=CARD,
            fg=TXT2,
            font=FSM,
            justify="right",
            anchor="e",
            wraplength=570,
        ).pack(side="right", fill="x", expand=True, padx=(8, 0))
        self.source_health_history_canvas = tk.Canvas(
            history_inner, width=230, height=54, bg=CARD, highlightthickness=0
        )
        self.source_health_history_canvas.pack(side="left", fill="y")
        self.source_health_history_canvas.bind(
            "<Configure>", lambda _event: self._draw_source_health_history()
        )
        self._refresh_source_health_trend()

    def _refresh_watch_tree(self):
        for i in self.wtree.get_children():
            self.wtree.delete(i)
        enabled_pages = [p for p in self.pages if p.get("enabled", True)]
        counts = source_health_counts(enabled_pages, self.page_status)
        self.watch_health_var.set(
            f"صحة المصادر: {counts['healthy']} سليمة، {counts['needs_action']} تحتاج إجراء، "
            f"{counts['waiting']} بانتظار أول فحص."
        )
        color = WARN if counts["needs_action"] else SUCCESS if not counts["waiting"] else INFO
        self.watch_health_label.config(fg=color)
        for p in enabled_pages:
            st = clean_source_status_record(self.page_status.get(p["url"])) or {}
            diagnosis = diagnose_source_status(st.get("status", ""))
            severity = diagnosis["severity"]
            tag = "attention" if severity in {"warning", "error"} else "healthy" if severity == "ok" else "waiting"
            self.wtree.insert("", "end", iid=p["url"], values=(
                p.get("name") or p["url"],
                st.get("time") or "—",
                st.get("found", "—"),
                st.get("new", "—"),
                st.get("status") or "بانتظار أول فحص…",
                st.get("failure_streak", 0),
                st.get("last_success") or "—",
                diagnosis["action"],
            ), tags=(tag,))

    def _refresh_source_health_trend(self):
        summary = summarize_source_health(self.source_health_history, days=7)
        if not summary["checks"]:
            text = "آخر 7 أيام: لا توجد فحوص مسجلة بعد؛ سيبدأ السجل مع أول فحص."
        else:
            issues = summary["warnings"] + summary["errors"]
            text = (
                f"آخر 7 أيام: {summary['checks']} فحصاً، {summary['healthy']} سليماً، "
                f"{issues} متعثراً ({summary['success_rate']:.1f}% نجاح) في "
                f"{summary['days_with_checks']}/7 أيام."
            )
        self.source_health_history_var.set(text)
        self._draw_source_health_history(summary)

    def _draw_source_health_history(self, summary=None):
        canvas = getattr(self, "source_health_history_canvas", None)
        if canvas is None:
            return
        if summary is None:
            summary = summarize_source_health(self.source_health_history, days=7)
        canvas.delete("all")
        width = max(160, canvas.winfo_width())
        height = max(42, canvas.winfo_height())
        baseline = height - 14
        bar_height = max(14, height - 28)
        entries = summary["days"]
        slot = (width - 12) / max(1, len(entries))
        for index, entry in enumerate(entries):
            center = 6 + slot * (index + 0.5)
            x0, x1 = center - min(10, slot * 0.28), center + min(10, slot * 0.28)
            checks = entry["checks"]
            if checks:
                y = baseline
                for key, color in (("healthy", SUCCESS), ("warnings", "#d29922"), ("errors", ERR)):
                    count = entry[key]
                    segment = bar_height * count / checks
                    if count and segment < 1:
                        segment = 1
                    if segment > 0:
                        canvas.create_rectangle(x0, y - segment, x1, y, fill=color, outline="")
                        y -= segment
                canvas.create_text(center, max(7, baseline - bar_height - 6), text=str(checks), fill=TXT2, font=("Segoe UI", 7))
            else:
                canvas.create_line(x0, baseline, x1, baseline, fill=BORDER, width=2)
            canvas.create_text(center, height - 5, text=entry["date"][-2:], fill=TXT2, font=("Segoe UI", 7))

    # ─────────── تبويب الصفحات ───────────
    def _tab_pages(self):
        out = tk.Frame(self.t_pages, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)
        sec(out, "قائمة الصفحات المستهدفة (تُحفظ تلقائياً في pages.json)", "")
        tf = mk_card(out); tf.pack(fill="both", expand=True, pady=(0, 10))
        cols = ("التفعيل", "الرابط", "اسم الصفحة", "تمرير", "حد")
        self.ptree = ttk.Treeview(tf, columns=cols, show="headings", height=8, selectmode="browse")
        for cl, w in zip(cols, [45, 380, 170, 70, 70]):
            self.ptree.heading(cl, text=cl)
            self.ptree.column(cl, width=w, anchor="center")
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.ptree.yview)
        self.ptree.configure(yscrollcommand=vsb.set)
        self.ptree.pack(side="left", fill="both", expand=True, padx=2, pady=2)
        vsb.pack(side="right", fill="y")
        self.ptree.bind("<Double-1>", self._page_toggle)
        self._reload_pages_tree()

        sec(out, "إضافة صفحة جديدة", "")
        fm = mk_card(out); fm.pack(fill="x", pady=(0, 8))
        inn = tk.Frame(fm, bg=CARD, padx=14, pady=12); inn.pack(fill="x")
        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=4)
        tk.Label(r1, text="رابط الصفحة:", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.pg_url = PEntry(r1, ph="https://www.facebook.com/...", width=60)
        self.pg_url.pack(side="left", padx=10, ipady=4)

        r2 = tk.Frame(inn, bg=CARD); r2.pack(fill="x", pady=4)
        tk.Label(r2, text="اسم الصفحة:", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.pg_name = PEntry(r2, ph="اختياري", width=25)
        self.pg_name.pack(side="left", padx=10, ipady=4)
        tk.Label(r2, text="تمرير:", bg=CARD, fg=TXT).pack(side="left")
        self.pg_scroll = PEntry(r2, width=6); self.pg_scroll.insert(0, "5")
        self.pg_scroll.pack(side="left", padx=8, ipady=4)
        tk.Label(r2, text="حد الفيديوهات:", bg=CARD, fg=TXT).pack(side="left")
        self.pg_limit = PEntry(r2, width=6); self.pg_limit.insert(0, "30")
        self.pg_limit.pack(side="left", padx=8, ipady=4)

        br = tk.Frame(inn, bg=CARD); br.pack(fill="x", pady=(10, 0))
        Btn(br, "إضافة", self._page_add, ACCENT).pack(side="left")
        Btn(br, "حذف", self._page_del, ERR).pack(side="left", padx=10)
        Btn(br, "تفعيل/تعطيل", lambda: self._page_toggle(None), "#6a5acd").pack(side="left")
        Btn(br, "استيراد CSV", self._import_pages, "#37474f").pack(side="right")

    def _reload_pages_tree(self):
        for i in self.ptree.get_children():
            self.ptree.delete(i)
        for p in self.pages:
            self.ptree.insert("", "end", values=(
                "✓" if p.get("enabled", True) else "—",
                p["url"], p.get("name", ""), p.get("scroll", 5), p.get("limit", 30)))

    def _persist_pages_from_tree(self):
        pages = []
        for iid in self.ptree.get_children():
            v = self.ptree.item(iid, "values")
            pages.append({"enabled": v[0] == "✓", "url": v[1], "name": v[2],
                          "scroll": int(v[3]), "limit": int(v[4])})
        self.pages = pages
        try:
            save_pages(pages)
        except OSError:
            self._log("تعذر حفظ pages.json")
        if hasattr(self, "facebook_probe_page_combo"):
            self._refresh_facebook_probe_pages()

    def _page_toggle(self, _event):
        sel = self.ptree.selection()
        if not sel:
            return
        v = list(self.ptree.item(sel[0], "values"))
        v[0] = "—" if v[0] == "✓" else "✓"
        self.ptree.item(sel[0], values=v)
        self._persist_pages_from_tree()
        self._refresh_watch_tree()

    def _page_add(self):
        url = self.pg_url.val().strip()
        if not url:
            return
        try:
            sc, lm = int(self.pg_scroll.get()), int(self.pg_limit.get())
            if not 1 <= sc <= 100 or not 1 <= lm <= 100:
                raise ValueError("scroll/limit out of range")
            self.ptree.insert("", "end", values=("✓", url, self.pg_name.val().strip(), sc, lm))
            self.pg_url.delete(0, "end"); self.pg_url._put()
            self._persist_pages_from_tree()
            self._refresh_watch_tree()
        except ValueError:
            messagebox.showerror("خطأ", "أدخل أرقاماً صحيحة")

    def _page_del(self):
        s = self.ptree.selection()
        if s:
            self.ptree.delete(s[0])
            self._persist_pages_from_tree()
            self._refresh_watch_tree()

    def _import_pages(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv"), ("Text", "*.txt")])
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                p = [x.strip() for x in line.split(",")]
                if p and p[0].startswith("http"):
                    self.ptree.insert("", "end", values=(
                        "✓", p[0], p[1] if len(p) > 1 else "",
                        p[2] if len(p) > 2 else 5, p[3] if len(p) > 3 else 30))
        self._persist_pages_from_tree()
        self._refresh_watch_tree()

    def _get_pages(self):
        return list(self.pages)

    # ─────────── تبويب يوتيوب ───────────
    def _tab_youtube(self):
        out = tk.Frame(self.t_yt, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)
        sec(out, "إعدادات القناة", "")
        c = mk_card(out); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")
        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=4)
        tk.Label(r1, text="الحساب النشط:", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.acc_var = tk.StringVar(value=self.accounts[0] if self.accounts else "account1")
        self.acc_combo = ttk.Combobox(r1, textvariable=self.acc_var, values=self.accounts,
                                      state="readonly", width=30)
        self.acc_combo.pack(side="left", padx=10, ipady=3)

        r1b = tk.Frame(inn, bg=CARD); r1b.pack(fill="x", pady=6)
        tk.Label(r1b, text="محاولات الرفع اليومية:", bg=CARD, fg=TXT, width=22, anchor="e").pack(side="left")
        self.quota_e = PEntry(r1b, width=10); self.quota_e.insert(0, str(DEFAULT_DAILY_UPLOAD_LIMIT))
        self.quota_e.pack(side="left", padx=10, ipady=4)
        self.quota_var = tk.StringVar(value="100 طلب رفع يومياً افتراضياً لكل مشروع Google Cloud")
        tk.Label(r1b, textvariable=self.quota_var, bg=CARD, fg=TXT2, font=FSM).pack(side="left", padx=8)

        sec(out, "تفاصيل الفيديو", "")
        c2 = mk_card(out); c2.pack(fill="x")
        inn2 = tk.Frame(c2, bg=CARD, padx=14, pady=12); inn2.pack(fill="x")

        r2 = tk.Frame(inn2, bg=CARD); r2.pack(fill="x", pady=4)
        tk.Label(r2, text="الخصوصية:", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.priv_var = tk.StringVar(value="private")
        for v, t in [("public", "عام"), ("private", "خاص"), ("unlisted", "غير مدرج")]:
            ttk.Radiobutton(r2, text=t, variable=self.priv_var, value=v).pack(side="left", padx=10)

        r3 = tk.Frame(inn2, bg=CARD); r3.pack(fill="x", pady=6)
        tk.Label(r3, text="الوسوم (Tags):", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.tags_e = PEntry(r3, width=50); self.tags_e.insert(0, "Facebook,Reel,Shorts")
        self.tags_e.pack(side="left", padx=10, ipady=4)

        r3pl = tk.Frame(inn2, bg=CARD); r3pl.pack(fill="x", pady=6)
        tk.Label(r3pl, text="قائمة تشغيل (ID):", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.playlist_e = PEntry(r3pl, width=50)
        self.playlist_e.pack(side="left", padx=10, ipady=4)
        tk.Label(r3pl, text="اختياري — تُستخدم لكل الرفع ما لم يتجاوزها مفتاح playlist لكل صفحة",
                 bg=CARD, fg=TXT2, font=FSM).pack(side="left", padx=6)

        r3b = tk.Frame(inn2, bg=CARD); r3b.pack(fill="x", pady=6)
        tk.Label(r3b, text="التصنيف:", bg=CARD, fg=TXT, width=15, anchor="e").pack(side="left")
        self.cat_var = tk.StringVar(value="أخبار وسياسة (25)")
        ttk.Combobox(r3b, textvariable=self.cat_var, state="readonly", width=28,
                     values=list(YT_CATEGORIES.keys())).pack(side="left", padx=10)

        tk.Label(inn2, text="وصف إضافي:", bg=CARD, fg=TXT, anchor="e").pack(anchor="w", pady=(6, 0))
        self.desc_e = tk.Text(inn2, bg=INP, fg=TXT, height=4, width=70, relief="flat",
                              highlightthickness=1, highlightbackground=BORDER)
        self.desc_e.pack(pady=5)

    # ─────────── تبويب الذكاء الاصطناعي ───────────
    def _tab_ai(self):
        out = tk.Frame(self.t_ai, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)

        sec(out, "تحسين المحتوى بـ Gemini AI", "")
        c = mk_card(out); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")
        self.ai_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn, text="تفعيل Gemini لتحسين الوصف والوسوم مع إبقاء عنوان Facebook الأصلي كما هو",
                        variable=self.ai_enabled_var).pack(anchor="w", pady=2)
        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=6)
        tk.Label(r1, text="النموذج:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.ai_model_var = tk.StringVar(value=GEMINI_MODELS[0])
        ttk.Combobox(r1, textvariable=self.ai_model_var, state="readonly",
                     width=22, values=GEMINI_MODELS).pack(side="left", padx=8)
        tk.Label(r1, text="الأسلوب:", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.ai_style_var = tk.StringVar(value="احترافي متوازن")
        ttk.Combobox(r1, textvariable=self.ai_style_var, state="readonly",
                     width=24, values=list(AI_STYLES.keys())).pack(side="left", padx=8)
        tk.Label(inn, text="يُحفظ اقتراح Gemini لكل فيديو بعد نجاحه، ولا يغيّر التطبيق عنوان Facebook الأصلي.",
                 bg=CARD, fg=TXT2, font=FSM, wraplength=820, justify="left").pack(anchor="w", pady=(4, 0))
        self.local_transcription_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            inn,
            text="استخدم تفريغاً صوتياً محلياً لتحسين وصف ووسوم المقاطع",
            variable=self.local_transcription_var,
        ).pack(anchor="w", pady=(8, 2))
        r_transcription = tk.Frame(inn, bg=CARD); r_transcription.pack(fill="x", pady=4)
        tk.Label(r_transcription, text="نموذج التفريغ:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.transcription_model_var = tk.StringVar(value="base")
        ttk.Combobox(
            r_transcription, textvariable=self.transcription_model_var,
            state="readonly", width=12, values=TRANSCRIPTION_MODELS,
        ).pack(side="left", padx=8)
        tk.Label(r_transcription, text="الجهاز:", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.transcription_device_var = tk.StringVar(value="auto")
        ttk.Combobox(
            r_transcription, textvariable=self.transcription_device_var,
            state="readonly", width=10, values=TRANSCRIPTION_DEVICES,
        ).pack(side="left", padx=8)
        tk.Label(
            inn,
            text="الصوت يُحلل على جهازك؛ عند تفعيل Gemini يُرسل نص التفريغ إليه. تنزيل النموذج يتم عند أول استخدام، والميزة تعمل فقط مع Gemini مفعّل.",
            bg=CARD, fg=WARN, font=FSM, wraplength=820, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        sec(out, "مفاتيح API — من aistudio.google.com/apikey", "")
        c2 = mk_card(out); c2.pack(fill="both", expand=True, pady=(0, 10))
        inn2 = tk.Frame(c2, bg=CARD, padx=14, pady=12); inn2.pack(fill="both", expand=True)
        tk.Label(inn2, text="عند نفاد حصة المفتاح ينتقل البرنامج للتالي تلقائياً، ويعيد تفعيل النافد غداً.",
                 bg=CARD, fg=TXT2, font=FSM).pack(anchor="w", pady=(0, 6))

        list_frame = tk.Frame(inn2, bg=CARD); list_frame.pack(fill="both", expand=True)
        cols = ("#", "المفتاح", "الحالة")
        self.ai_tree = ttk.Treeview(list_frame, columns=cols, show="headings",
                                    height=6, selectmode="browse")
        for cl, w in zip(cols, [40, 460, 300]):
            self.ai_tree.heading(cl, text=cl)
            self.ai_tree.column(cl, width=w, anchor="center")
        ksb = ttk.Scrollbar(list_frame, orient="vertical", command=self.ai_tree.yview)
        self.ai_tree.configure(yscrollcommand=ksb.set)
        self.ai_tree.pack(side="left", fill="both", expand=True)
        ksb.pack(side="right", fill="y")

        r2 = tk.Frame(inn2, bg=CARD); r2.pack(fill="x", pady=(10, 0))
        self.ai_key_e = PEntry(r2, ph="مفتاح API (مخفي)", width=50, show="•")
        self.ai_key_e.pack(side="left", ipady=4)
        Btn(r2, "إضافة", self._ai_key_add, ACCENT).pack(side="left", padx=8)
        Btn(r2, "حذف", self._ai_key_del, ERR).pack(side="left")
        Btn(r2, "تفعيل الكل الآن", self._ai_keys_reset, "#6a5acd").pack(side="left", padx=8)
        self.ai_test_btn = Btn(r2, "اختبار المفاتيح", self._ai_keys_test, "#00695c")
        self.ai_test_btn.pack(side="right")
        self._reload_ai_tree()

    def _reload_ai_tree(self, statuses=None):
        for i in self.ai_tree.get_children():
            self.ai_tree.delete(i)
        for i, entry in enumerate(load_ai_keys()):
            key = entry.get("key", "")
            masked = mask_secret(key)
            if statuses and i in statuses:
                status = statuses[i]
            elif _iso_in_past(entry.get("exhausted_until", "")):
                status = "جاهز"
            else:
                until = entry.get("exhausted_until", "")[:16].replace("T", " ")
                status = f"مستنفد حتى {until}"
            self.ai_tree.insert("", "end", iid=str(i), values=(i + 1, masked, status))

    def _ai_key_add(self):
        key = self.ai_key_e.val().strip()
        if not key:
            return
        keys = load_ai_keys()
        if any(k.get("key") == key for k in keys):
            messagebox.showinfo("مكرر", "هذا المفتاح مضاف مسبقاً")
            return
        keys.append({"key": key, "exhausted_until": "", "last_error": ""})
        save_ai_keys(keys)
        self.ai_key_e.delete(0, "end"); self.ai_key_e._put()
        self._reload_ai_tree()
        self._log(f"أُضيف مفتاح Gemini (الإجمالي: {len(keys)})")

    def _ai_key_del(self):
        sel = self.ai_tree.selection()
        if not sel:
            return
        keys = load_ai_keys()
        del keys[int(sel[0])]
        save_ai_keys(keys)
        self._reload_ai_tree()

    def _ai_keys_reset(self):
        ai_client.clear_dead_keys()
        keys = load_ai_keys()
        for k in keys:
            k["exhausted_until"] = ""
        save_ai_keys(keys)
        self._reload_ai_tree()
        self._log("أُعيد تفعيل كل المفاتيح")

    def _ai_keys_test(self):
        if getattr(self, "_ai_test_running", False):
            return
        keys = load_ai_keys()
        if not keys:
            messagebox.showinfo("لا مفاتيح", "أضف مفتاحاً أولاً")
            return
        model = self.ai_model_var.get()
        self._ai_test_running = True
        if getattr(self, "ai_test_btn", None) is not None:
            self.ai_test_btn.config(state="disabled")

        def job():
            statuses = {}
            error_text = ""
            try:
                self._log(f"اختبار {len(keys)} مفتاح Gemini…")
                for i, entry in enumerate(keys):
                    ok, msg = ai_ping_key(entry.get("key", ""), model)
                    statuses[i] = msg
                    if not ok and ("429" in msg or "403" in msg):
                        fresh = load_ai_keys()          # يحدّث الملف مباشرة دون فقد تعديلات
                        if i < len(fresh):
                            ai_mark_exhausted(fresh, i, msg)
                    self._log(f"   مفتاح #{i+1}: {msg}")
            except Exception as error:
                logging.exception("توقف اختبار مفاتيح Gemini")
                error_text = str(error)
            finally:
                # after() من خيط غير رئيسي غير مدعوم ويمكن أن يرفع
                # RuntimeError فيموت الاختبار صامتاً؛ الطابور هو المسار الآمن.
                self._uiq.put(("ai_test_finished", {"statuses": statuses, "error": error_text}))

        threading.Thread(target=job, daemon=True).start()

    # ─────────── تبويب الخيارات ───────────
    def _tab_options(self):
        out = tk.Frame(self.t_opts, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)
        sec(out, "إعدادات التشغيل الذكي", "")
        c = mk_card(out); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")

        self.headless_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn, text="تشغيل المتصفح في الخلفية (Headless)",
                        variable=self.headless_var).pack(anchor="w", pady=4)
        self.dry_run_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn, text="وضع تجربة: لا يرفع إلى YouTube ولا يحتسب حصة الرفع",
                        variable=self.dry_run_var).pack(anchor="w", pady=4)
        self.update_check_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn, text="التحقق من التحديثات تلقائياً عند فتح البرنامج (مرة في اليوم كحد أقصى)",
                        variable=self.update_check_var).pack(anchor="w", pady=4)
        self.allow_public_automation_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            inn,
            text="السماح بالرفع العام أو المجدول تلقائياً دون معاينة لكل فيديو",
            variable=self.allow_public_automation_var,
        ).pack(anchor="w", pady=4)
        tk.Label(
            inn,
            text="اتركه مغلقاً للمراجعة اليدوية؛ عند فتحه يصبح الرفع العام والـ Shorts المجدولة آلية.",
            bg=CARD,
            fg=WARN,
            font=FSM,
            wraplength=820,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        self.del_after_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn, text="حذف الفيديو من الجهاز بعد الرفع",
                        variable=self.del_after_var).pack(anchor="w", pady=4)
        self.remove_tags_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn, text="تنظيف العنوان من الهاشتاجات الأصلية",
                        variable=self.remove_tags_var).pack(anchor="w", pady=4)

        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=10)
        tk.Label(r1, text="تأخير بين الفيديوهات (ثواني):", bg=CARD, fg=TXT).pack(side="left")
        self.delay_e = PEntry(r1, width=8); self.delay_e.insert(0, "10")
        self.delay_e.pack(side="left", padx=10)
        tk.Label(r1, text="أقصى محاولات للفاشل:", bg=CARD, fg=TXT).pack(side="left", padx=(20, 0))
        self.max_att_e = PEntry(r1, width=6); self.max_att_e.insert(0, "3")
        self.max_att_e.pack(side="left", padx=8)
        tk.Label(r1, text="أدنى مساحة قرص (GB):", bg=CARD, fg=TXT).pack(side="left", padx=(20, 0))
        self.disk_e = PEntry(r1, width=6); self.disk_e.insert(0, "2")
        self.disk_e.pack(side="left", padx=8)

        sec(out, "الجدولة الذكية (تراكمية — لا تتداخل المواعيد)", "")
        c2 = mk_card(out); c2.pack(fill="x", pady=(0, 10))
        inn2 = tk.Frame(c2, bg=CARD, padx=14, pady=12); inn2.pack(fill="x")
        self.sched_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn2, text="تفعيل جدولة النشر على يوتيوب (لتجنب الحظر وتوزيع النشر)",
                        variable=self.sched_var).pack(anchor="w")
        r2 = tk.Frame(inn2, bg=CARD); r2.pack(fill="x", pady=8)
        tk.Label(r2, text="تأخير (دقيقة) من:", bg=CARD, fg=TXT).pack(side="left")
        self.min_d = PEntry(r2, width=6); self.min_d.insert(0, "20")
        self.min_d.pack(side="left", padx=5)
        tk.Label(r2, text="إلى:", bg=CARD, fg=TXT).pack(side="left")
        self.max_d = PEntry(r2, width=6); self.max_d.insert(0, "60")
        self.max_d.pack(side="left", padx=5)

        sec(out, "إشعارات Telegram (اختياري)", "")
        c3 = mk_card(out); c3.pack(fill="x")
        inn3 = tk.Frame(c3, bg=CARD, padx=14, pady=12); inn3.pack(fill="x")
        self.tg_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn3, text="أرسل إشعاراً لكل فيديو يُرفع بنجاح",
                        variable=self.tg_enabled_var).pack(anchor="w")
        self.tg_errors_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn3, text="إشعار الأخطاء الحرجة + ملخص يومي بصحة المراقبة",
                        variable=self.tg_errors_var).pack(anchor="w", pady=2)
        r3 = tk.Frame(inn3, bg=CARD); r3.pack(fill="x", pady=6)
        tk.Label(r3, text="Bot Token:", bg=CARD, fg=TXT, width=12, anchor="e").pack(side="left")
        self.tg_token_e = PEntry(r3, width=45, show="•"); self.tg_token_e.pack(side="left", padx=8, ipady=4)
        tk.Label(r3, text="Chat ID:", bg=CARD, fg=TXT).pack(side="left")
        self.tg_chat_e = PEntry(r3, width=15); self.tg_chat_e.pack(side="left", padx=8, ipady=4)

        sec(out, "جسر التقارير والتحكم الآمن عبر Tailscale (اختياري)", "")
        c4 = mk_card(out); c4.pack(fill="x", pady=(0, 10))
        inn4 = tk.Frame(c4, bg=CARD, padx=14, pady=12); inn4.pack(fill="x")
        self.bridge_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            inn4,
            text="تفعيل الجسر المحلي (تقارير + فحص جاهزية + محاكاة فقط؛ لا رفع حي عن بُعد)",
            variable=self.bridge_enabled_var,
            command=self._on_bridge_enabled_toggle,
        ).pack(anchor="w")
        self.bridge_autostart_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            inn4,
            text="تشغيل الجسر تلقائياً عند تسجيل الدخول إلى Windows (يتطلب تفعيل الجسر أعلاه)",
            variable=self.bridge_autostart_var,
        ).pack(anchor="w", pady=2)
        r4 = tk.Frame(inn4, bg=CARD); r4.pack(fill="x", pady=6)
        tk.Label(r4, text="المنفذ المحلي:", bg=CARD, fg=TXT).pack(side="left")
        self.bridge_port_e = PEntry(r4, width=8); self.bridge_port_e.insert(0, "8765")
        self.bridge_port_e.pack(side="left", padx=8, ipady=4)
        tk.Label(r4, text="رمز الجسر:", bg=CARD, fg=TXT).pack(side="left", padx=(16, 0))
        self.bridge_token_e = PEntry(r4, width=34, show="•")
        self.bridge_token_e.pack(side="left", padx=8, ipady=4)
        Btn(r4, "توليد رمز", self._generate_bridge_token, "#00695c").pack(side="left", padx=6)
        self.bridge_status_lbl = tk.Label(
            inn4, text="الجسر متوقف.", bg=CARD, fg=TXT2, font=FSM,
            wraplength=820, justify="left",
        )
        self.bridge_status_lbl.pack(anchor="w", pady=(2, 0))
        tk.Label(
            inn4,
            text=("يستمع على 127.0.0.1 فقط؛ اعرضه بـ tailscale serve عبر HTTPS على اسم MagicDNS. "
                  "أدخل الرمز في Muse عبر بطاقة الاعتماد الآمنة فقط — لا تلصقه في المحادثة أبداً. "
                  "الرمز بأحرف لاتينية وأرقام فقط؛ ولّده بالزر بدل كتابته يدوياً. "
                  "دورة المحاكاة عبر الجسر ليست بلا آثار: تنزّل وتجهّز وتستهلك حصص Gemini "
                  "وتعدّل قوائم الانتظار والمشاهدة دون رفع، وبين كل محاكاتي جسر فترة تهدئة "
                  "10 دقائق. الدليل الكامل: docs/bridge-tailscale.md"),
            bg=CARD, fg=TXT2, font=FSM, wraplength=820, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        sec(out, "الصيانة", "")
        c5 = mk_card(out); c5.pack(fill="x")
        inn5 = tk.Frame(c5, bg=CARD, padx=14, pady=12); inn5.pack(fill="x")
        rm = tk.Frame(inn5, bg=CARD); rm.pack(fill="x", pady=4)
        try:
            from yt_dlp.version import __version__ as _ytdlp_ver
        except Exception:
            _ytdlp_ver = "؟"
        tk.Label(rm, text=f"إصدار yt-dlp الحالي: {_ytdlp_ver}", bg=CARD, fg=TXT2,
                 font=FSM).pack(side="left")
        Btn(rm, "تحديث yt-dlp", self._update_ytdlp, "#00695c").pack(side="left", padx=15)
        tk.Label(inn5, text="فيسبوك يغيّر موقعه باستمرار — إذا توقف التحميل فجأة، حدّث yt-dlp أولاً.",
                 bg=CARD, fg=TXT2, font=FSM).pack(anchor="w", pady=(4, 0))

    def _browse_video_directory(self):
        current = self.video_directory_e.get().strip() or APP_DIRECTORY
        selected = filedialog.askdirectory(parent=self.root, initialdir=current)
        if selected:
            self.video_directory_e.delete(0, "end")
            self.video_directory_e.insert(0, selected)

    def _browse_oauth_client(self):
        current = self.client_secrets_e.get().strip() or APP_DIRECTORY
        initialdir = current if os.path.isdir(current) else os.path.dirname(current)
        selected = filedialog.askopenfilename(
            parent=self.root,
            initialdir=initialdir or APP_DIRECTORY,
            filetypes=[("Google OAuth client JSON", "*.json"), ("JSON", "*.json")],
        )
        if selected:
            self.client_secrets_e.delete(0, "end")
            self.client_secrets_e.insert(0, selected)

    def _tab_advanced(self):
        out = tk.Frame(self.t_advanced, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=16)
        sec(out, "إعدادات محلية متقدمة", "مسارات التخزين وملف عميل OAuth؛ تُحفظ في config.ini المحلي.")
        card = mk_card(out)
        card.pack(fill="x", pady=(0, 12))
        inner = tk.Frame(card, bg=CARD, padx=18, pady=16)
        inner.pack(fill="x")

        tk.Label(inner, text="مجلد ملفات الفيديو:", bg=CARD, fg=TXT, width=22, anchor="e").grid(
            row=0, column=0, sticky="e", pady=6
        )
        self.video_directory_e = PEntry(inner, width=62)
        self.video_directory_e.grid(row=0, column=1, sticky="ew", padx=8, pady=6, ipady=4)
        Btn(inner, "اختيار مجلد…", self._browse_video_directory, "#37474f").grid(row=0, column=2, padx=4)

        tk.Label(inner, text="ملف عميل Google OAuth:", bg=CARD, fg=TXT, width=22, anchor="e").grid(
            row=1, column=0, sticky="e", pady=6
        )
        self.client_secrets_e = PEntry(inner, width=62)
        self.client_secrets_e.grid(row=1, column=1, sticky="ew", padx=8, pady=6, ipady=4)
        Btn(inner, "اختيار ملف JSON…", self._browse_oauth_client, "#37474f").grid(row=1, column=2, padx=4)
        inner.grid_columnconfigure(1, weight=1)

        tk.Label(
            inner,
            text=(
                "لا تعرض هذه اللوحة محتويات ملف OAuth أو رمز الجلسة. احفظ ملف العميل محلياً ولا تشاركه. "
                "على POSIX تُقيّد أذونات ملفات الإعداد والرموز؛ على Windows احمِ حساب المستخدم والقرص."
            ),
            bg=CARD,
            fg=WARN,
            font=FSM,
            wraplength=850,
            justify="left",
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 4))
        tk.Label(
            inner,
            text="التطبيق واجهة مكتبية محلية؛ لا يفتح منفذ HTTP ولا ينشئ لوحة ويب أو خدمة عامة.",
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=850,
            justify="left",
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 10))
        Btn(inner, "حفظ الإعدادات المحلية", self._save_ui_settings, ACCENT).grid(
            row=4, column=0, columnspan=3, sticky="e", pady=(4, 0)
        )

    def _tab_facebook(self):
        out = tk.Frame(self.t_facebook, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=16)

        sec(out, "إعداد الوصول إلى Facebook", "")
        card = mk_card(out)
        card.pack(fill="x", pady=(0, 12))
        inner = tk.Frame(card, bg=CARD, padx=18, pady=16)
        inner.pack(fill="x")
        tk.Label(
            inner,
            text=(
                "سجّل الدخول إلى Facebook بنفسك، وأكمل أي تحقق أمني، ثم صدّر ملف cookies.txt. "
                "هذا الإعداد لا يتجاوز تسجيل الدخول أو فحوص الأمان."
            ),
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(0, 12))

        self.cookies_enabled_var = tk.BooleanVar(value=False)
        self.cookies_path_var = tk.StringVar(value="cookies.txt")
        self.facebook_cookie_toggle = ttk.Checkbutton(
            inner,
            text="استخدام كوكيز حسابي في Facebook عند السحب والتحميل",
            variable=self.cookies_enabled_var,
        )
        self.facebook_cookie_toggle.pack(anchor="w", pady=4)

        path_row = tk.Frame(inner, bg=CARD)
        path_row.pack(fill="x", pady=8)
        tk.Label(path_row, text="ملف الكوكيز:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.facebook_cookies_entry = tk.Entry(
            path_row,
            textvariable=self.cookies_path_var,
            bg=INP,
            fg=TXT,
            relief="flat",
            font=FB,
            width=54,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.facebook_cookies_entry.pack(side="left", padx=8, ipady=5, fill="x", expand=True)
        self.facebook_pick_button = Btn(path_row, "اختيار ملف…", self._pick_cookies, "#37474f")
        self.facebook_pick_button.pack(side="left")

        tk.Label(
            inner,
            text=(
                "احفظ cookies.txt بجانب البرنامج أو اختر مكانه. الملف سرّي ويمنح الوصول إلى جلسة حسابك؛ "
                "لا تشاركه ولا ترفعه إلى أي مكان."
            ),
            bg=CARD,
            fg=WARN,
            font=FSM,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(2, 12))

        sec(out, "اختبار شبكة Facebook والوكيل الاختياري", "")
        network_card = mk_card(out)
        network_card.pack(fill="x", pady=(0, 12))
        network_inner = tk.Frame(network_card, bg=CARD, padx=18, pady=14)
        network_inner.pack(fill="x")
        proxy_row = tk.Frame(network_inner, bg=CARD)
        proxy_row.pack(fill="x", pady=4)
        tk.Label(proxy_row, text="الوكيل (اختياري):", bg=CARD, fg=TXT, width=17, anchor="e").pack(side="left")
        self.facebook_proxy_var = tk.StringVar(value=config.get("WATCH", "PROXY", fallback=""))
        tk.Entry(
            proxy_row,
            textvariable=self.facebook_proxy_var,
            bg=INP,
            fg=TXT,
            relief="flat",
            font=FB,
            highlightthickness=1,
            highlightbackground=BORDER,
        ).pack(side="left", padx=8, ipady=5, fill="x", expand=True)
        timeout_row = tk.Frame(network_inner, bg=CARD)
        timeout_row.pack(fill="x", pady=4)
        tk.Label(timeout_row, text="مهلة كل مسار (ثوانٍ):", bg=CARD, fg=TXT, width=17, anchor="e").pack(side="left")
        self.facebook_network_timeout_var = tk.StringVar(value=str(_facebook_network_preflight_timeout()))
        tk.Spinbox(
            timeout_row,
            from_=10,
            to=15,
            width=5,
            textvariable=self.facebook_network_timeout_var,
            bg=INP,
            fg=TXT,
            relief="flat",
            font=FB,
            highlightthickness=1,
            highlightbackground=BORDER,
        ).pack(side="left", padx=8)
        tk.Label(
            network_inner,
            text=(
                "يُمنح IPv4 وIPv6 كامل المهلة كلٌّ على حدة. استخدم فقط وكيلاً محلياً تملكه أو تثق به "
                "(http/https/socks4/socks5)؛ لا تضع اسم مستخدم أو كلمة مرور في العنوان."
            ),
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(4, 8))
        network_actions = tk.Frame(network_inner, bg=CARD)
        network_actions.pack(fill="x", pady=2)
        self.facebook_network_test_button = Btn(
            network_actions,
            "اختبار اتصال الشبكة",
            self._test_facebook_network,
            "#455a64",
        )
        self.facebook_network_test_button.pack(side="left")
        self.facebook_network_status_var = tk.StringVar(value="")
        self.facebook_network_status_label = tk.Label(
            network_actions,
            textvariable=self.facebook_network_status_var,
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=740,
            justify="left",
        )
        self.facebook_network_status_label.pack(side="left", padx=12, fill="x", expand=True)

        sec(out, "حالة ملف الجلسة", "")
        status_card = mk_card(out)
        status_card.pack(fill="x", pady=(0, 12))
        status_inner = tk.Frame(status_card, bg=CARD, padx=18, pady=14)
        status_inner.pack(fill="x")
        self.facebook_cookie_status_var = tk.StringVar(value="")
        self.facebook_cookie_status_label = tk.Label(
            status_inner,
            textvariable=self.facebook_cookie_status_var,
            bg=CARD,
            fg=WARN,
            font=FB,
            wraplength=860,
            justify="left",
        )
        self.facebook_cookie_status_label.pack(anchor="w")
        tk.Label(
            status_inner,
            text="هذا فحص محلي للملف؛ لا يثبت أن Facebook سيقبل الجلسة. قد تحتاج إلى تسجيل الدخول والتحقق مجدداً.",
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        actions = tk.Frame(out, bg=BG)
        actions.pack(fill="x", pady=4)
        Btn(actions, "فحص الملف", self._refresh_facebook_cookie_status, "#455a64").pack(side="left", padx=(0, 8))
        self.facebook_save_button = Btn(actions, "حفظ إعدادات Facebook", self._save_facebook_cookie_settings, "#00695c")
        self.facebook_save_button.pack(side="left")

        sec(out, "اختبار الوصول قبل بدء المراقبة", "")
        probe_card = mk_card(out)
        probe_card.pack(fill="x", pady=(10, 0))
        probe_inner = tk.Frame(probe_card, bg=CARD, padx=18, pady=14)
        probe_inner.pack(fill="x")
        tk.Label(
            probe_inner,
            text=(
                "يفتح الاختبار صفحة المصدر في Chrome من دون سحب فيديو أو رفعه. "
                "يكشف تعذر الشبكة، تعذر تسجيل الدخول أو طلب التحقق الأمني."
            ),
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))
        probe_row = tk.Frame(probe_inner, bg=CARD)
        probe_row.pack(fill="x", pady=4)
        tk.Label(probe_row, text="صفحة المصدر:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.facebook_probe_page_var = tk.StringVar(value="")
        self.facebook_probe_page_combo = ttk.Combobox(
            probe_row,
            textvariable=self.facebook_probe_page_var,
            state="readonly",
            width=62,
        )
        self.facebook_probe_page_combo.pack(side="left", padx=8, fill="x", expand=True)
        self.facebook_probe_refresh_button = Btn(
            probe_row,
            "تحديث الصفحات",
            self._refresh_facebook_probe_pages,
            "#455a64",
        )
        self.facebook_probe_refresh_button.pack(side="left")
        self.facebook_probe_status_var = tk.StringVar(value="")
        self.facebook_probe_status_label = tk.Label(
            probe_inner,
            textvariable=self.facebook_probe_status_var,
            bg=CARD,
            fg=TXT2,
            font=FB,
            wraplength=860,
            justify="left",
        )
        self.facebook_probe_status_label.pack(anchor="w", pady=(8, 4))
        self.facebook_probe_button = Btn(
            probe_inner,
            "اختبار Facebook الآن",
            self._start_facebook_page_probe,
            "#1f6feb",
        )
        self.facebook_probe_button.pack(anchor="w", pady=(4, 0))

        self.cookies_enabled_var.trace_add("write", lambda *_args: self._refresh_facebook_cookie_status())
        self.cookies_path_var.trace_add("write", lambda *_args: self._refresh_facebook_cookie_status())
        self._refresh_facebook_cookie_status()
        self._refresh_facebook_probe_pages()

    def _refresh_facebook_cookie_status(self):
        if not hasattr(self, "facebook_cookie_status_var"):
            return
        status = facebook_cookie_setup_status(
            self.cookies_enabled_var.get(),
            self.cookies_path_var.get(),
        )
        self.facebook_cookie_status_var.set(status["message"])
        colors = {
            "ready": SUCCESS,
            "disabled": WARN,
            "path_missing": WARN,
            "file_missing": ERR,
            "invalid_file": ERR,
            "expired": ERR,
            "session_incomplete": WARN,
        }
        self.facebook_cookie_status_label.config(fg=colors.get(status["status"], WARN))
        return status

    def _refresh_facebook_probe_pages(self):
        if not hasattr(self, "facebook_probe_page_combo"):
            return []
        current = self.facebook_probe_page_var.get()
        pages = [page for page in self._get_pages() if page.get("enabled", True)]
        page_urls = {}
        for index, page in enumerate(pages, start=1):
            url = str(page.get("url") or "").strip()
            if not url:
                continue
            name = str(page.get("name") or "صفحة بلا اسم").strip()
            label = f"{name} — {url}"
            if label in page_urls:
                label = f"{name} ({index}) — {url}"
            page_urls[label] = url
        labels = list(page_urls)
        self._facebook_probe_page_urls = page_urls
        self.facebook_probe_page_combo.configure(values=labels)
        if current not in page_urls:
            self.facebook_probe_page_var.set(labels[0] if labels else "")
        if not labels:
            self.facebook_probe_status_var.set("لا توجد صفحات مفعّلة؛ أضف صفحة من تبويب الصفحات أولاً.")
            if not self._facebook_probe_running:
                self.facebook_probe_button.config(state="disabled")
        elif not self._facebook_probe_running:
            self.facebook_probe_button.config(state="normal")
            if not current:
                self.facebook_probe_status_var.set("اختر صفحة ثم اختبر الوصول قبل بدء المراقبة.")
        return labels

    def _set_facebook_probe_controls(self, running):
        control_state = "disabled" if running else "normal"
        self.facebook_cookie_toggle.config(state=control_state)
        self.facebook_cookies_entry.config(state=control_state)
        self.facebook_pick_button.config(state=control_state)
        self.facebook_save_button.config(state=control_state)
        self.facebook_probe_refresh_button.config(state=control_state)
        self.facebook_probe_page_combo.config(state="disabled" if running else "readonly")
        has_pages = bool(getattr(self, "_facebook_probe_page_urls", {}))
        self.facebook_probe_button.config(state="disabled" if running or not has_pages else "normal")

    def _start_facebook_page_probe(self):
        if self._closing or self._facebook_probe_running:
            return
        if self._watching or (self._thread is not None and self._thread.is_alive()):
            messagebox.showwarning(
                "العامل يعمل",
                "أوقف المراقبة قبل اختبار Facebook حتى لا يعمل متصفحان معاً.",
                parent=self.root,
            )
            return
        page_label = self.facebook_probe_page_var.get()
        page_url = getattr(self, "_facebook_probe_page_urls", {}).get(page_label)
        if not page_url:
            messagebox.showwarning(
                "اختر صفحة",
                "أضف صفحة Facebook مفعّلة أو اختر صفحة من القائمة أولاً.",
                parent=self.root,
            )
            return
        cookie_status = self._refresh_facebook_cookie_status()
        cookies_enabled = bool(self.cookies_enabled_var.get())
        cookies_file = self.cookies_path_var.get().strip()
        if cookies_enabled and cookie_status.get("status") != "ready":
            self.facebook_probe_status_var.set(cookie_status["message"])
            self.facebook_probe_status_label.config(fg=WARN)
            return

        try:
            page_timeout = config.getint("WATCH", "PAGE_LOAD_TIMEOUT", fallback=25)
        except (ValueError, configparser.Error):
            page_timeout = 25
        self._facebook_probe_running = True
        self._set_facebook_probe_controls(True)
        self.facebook_probe_status_var.set("جارٍ فحص الشبكة وفتح الصفحة في Chrome…")
        self.facebook_probe_status_label.config(fg=WARN)
        self._log(f"بدء اختبار وصول Facebook إلى {page_label}؛ لن يُنزّل أو يرفع أي فيديو.")

        def network_probe():
            if not _facebook_network_preflight(self._log):
                return None
            return _FACEBOOK_NETWORK_ROUTE

        def worker():
            try:
                result = probe_facebook_page_access(
                    page_url,
                    cookies_enabled,
                    cookies_file,
                    network_probe=network_probe,
                    driver_factory=lambda: init_driver(headless=True, log_cb=self._log),
                    cookie_loader=lambda driver, path: load_cookies_to_driver(
                        driver, path, self._log, page_load_timeout=page_timeout
                    ),
                    page_timeout=page_timeout,
                )
            except Exception:
                logging.exception("فشل اختبار وصول صفحة Facebook")
                result = {
                    "status": "probe_error",
                    "message": "تعذر إكمال الاختبار. راجع سجل البرنامج ثم أعد المحاولة.",
                    "network_route": None,
                }
            self._uiq.put(("facebook_probe_result", (page_label, result)))

        self._facebook_probe_thread = threading.Thread(
            target=worker,
            daemon=True,
            name="facebook-page-preflight",
        )
        self._facebook_probe_thread.start()

    def _finish_facebook_page_probe(self, payload):
        page_label, result = payload
        self._facebook_probe_running = False
        self._facebook_probe_thread = None
        self._set_facebook_probe_controls(False)
        route = result.get("network_route")
        route_note = {
            "ipv4": "المسار: IPv4. ",
            "ipv6": "المسار: IPv6 (تحويل تلقائي من IPv4). ",
            "proxy": "المسار: الوكيل. ",
            "direct": "المسار: مباشر. ",
        }.get(route, "")
        self.facebook_probe_status_var.set(f"{page_label}: {route_note}{result.get('message', '')}")
        colors = {
            "page_accessible": SUCCESS,
            "login_required": WARN,
            "security_checkpoint": WARN,
            "recovery_required": WARN,
            "page_timeout": WARN,
            "cookies_unready": WARN,
            "network_unavailable": ERR,
            "browser_unavailable": ERR,
            "browser_error": ERR,
            "cookies_not_loaded": ERR,
            "invalid_url": ERR,
            "probe_error": ERR,
        }
        status = result.get("status", "probe_error")
        self.facebook_probe_status_label.config(fg=colors.get(status, WARN))
        self._log(f"انتهى اختبار Facebook ({status}): {result.get('message', '')}")

    def _pick_cookies(self):
        path = filedialog.askopenfilename(filetypes=[("Cookies", "*.txt"), ("كل الملفات", "*.*")])
        if path:
            self.cookies_path_var.set(path)

    def _pick_cutter_root(self):
        path = filedialog.askdirectory(title="حدد مجلد OUSSAMA Cutter")
        if path:
            self.cutter_root_var.set(path)

    def _pick_cutter_python(self):
        path = filedialog.askopenfilename(
            title="حدد مفسّر Python الخاص بأداة المراجعة",
            filetypes=[("Python", "python*"), ("كل الملفات", "*.*")],
        )
        if path:
            self.cutter_python_var.set(path)

    def _queue_edit_lock(self, title):
        """يمنع تعديل قائمة الانتظار من نسخة ثانية أو تشغيل CLI متزامن.

        القفل داخل العملية فقط كان يحمي من خيطها؛ عمليتان تكتبان من لقطتين
        مختلفتين تُفقد إحداهما الأخرى، وقد يختفي مدخل «رفع قيد التنفيذ».
        """
        try:
            return AutomationRunLock(os.path.join(APP_DIRECTORY, ".automation.lock")).acquire()
        except AutomationAlreadyRunning:
            messagebox.showwarning(
                title,
                "يوجد تشغيل آخر (واجهة ثانية أو CLI) يستخدم هذا المجلد. "
                "أوقفه ثم أعد المحاولة؛ لن أعدّل قائمة الانتظار من نسخة مختلفة.",
                parent=self.root,
            )
            return None
        except OSError as error:
            messagebox.showerror(
                title,
                f"تعذر تأمين قائمة الانتظار: {error}",
                parent=self.root,
            )
            return None

    def _reconcile_unknown_upload(self):
        worker = getattr(self, "_thread", None)
        if self._watching or (worker is not None and worker.is_alive()):
            messagebox.showwarning("العامل يعمل", "أوقف العامل قبل مطابقة نتيجة الرفع.", parent=self.root)
            return
        lock = self._queue_edit_lock("العامل يعمل")
        if lock is None:
            return
        try:
            self._reconcile_unknown_upload_locked()
        finally:
            lock.release()

    def _reconcile_unknown_upload_locked(self):
        try:
            items = load_failed_queue()
            recovered, recovered_count = recover_interrupted_uploads(items, load_uploaded_ids())
            if recovered_count or recovered != items:
                items = recovered
                save_failed_queue(items)
            unresolved = [item for item in items if item.get("last_error") == UPLOAD_RESULT_UNKNOWN]
            if not unresolved:
                messagebox.showinfo("لا توجد نتيجة معلّقة", "لا توجد محاولة رفع غير مؤكدة تحتاج إلى مطابقة.", parent=self.root)
                return
            def _label(entry):
                account_note = f" [{entry['upload_account']}]" if entry.get("upload_account") else ""
                return f"{entry.get('id', '')} — {entry.get('upload_title', 'عنوان غير محفوظ')[:60]}{account_note}"

            choices = "\n".join(_label(entry) for entry in unresolved)
            source_id = simpledialog.askstring(
                "مطابقة نتيجة الرفع",
                "اختر معرّف المصدر من القائمة والصقه هنا:\n\n" + choices,
                parent=self.root,
            )
            if not source_id:
                return
            source_id = source_id.strip()
            item = next((entry for entry in unresolved if str(entry.get("id", "")) == source_id), None)
            if item is None:
                messagebox.showerror("معرّف غير صالح", "المعرّف ليس ضمن النتائج المعلّقة.", parent=self.root)
                return
            youtube_value = simpledialog.askstring(
                "رابط الفيديو في YouTube",
                "ألصق رابط الفيديو الذي ظهر في YouTube Studio، أو معرّف الفيديو المكوّن من 11 حرفاً.",
                parent=self.root,
            )
            if not youtube_value:
                return
            video_id = extract_youtube_video_id(youtube_value)
            if not video_id:
                messagebox.showerror("رابط غير صالح", "لم أتعرف على رابط أو معرّف YouTube صالح.", parent=self.root)
                return
            account = self.acc_var.get().strip()
            if not account:
                messagebox.showerror("حساب YouTube", "اختر حساب YouTube النشط أولاً.", parent=self.root)
                return
            stored_account = str(item.get("upload_account") or "").strip()
            if stored_account and stored_account != account:
                # التحقق على قناة أخرى يجيب «غير موجود» لفيديو موجود فعلاً،
                # فيُعتمد للرفع مرة ثانية على الحساب الخطأ.
                messagebox.showwarning(
                    "حساب مختلف",
                    f"هذه المحاولة نُفّذت على الحساب «{stored_account}» والحساب النشط الآن «{account}».\n"
                    "بدّل الحساب النشط إلى الحساب الأصلي ثم أعد المحاولة؛ لن تُعتمد النتيجة على قناة أخرى.",
                    parent=self.root,
                )
                return
            youtube, error = get_youtube(account, allow_interactive=False)
            if not youtube:
                messagebox.showerror("تعذر الاتصال", error or "تعذر الاتصال بحساب YouTube الحالي.", parent=self.root)
                return
            try:
                exists = youtube_video_belongs_to_current_channel(youtube, video_id)
            except Exception as error:
                messagebox.showerror("تعذر التحقق", f"لم أتمكن من التحقق من القناة: {error}", parent=self.root)
                return
            if exists:
                confirmed = messagebox.askyesno(
                    "تأكيد المطابقة",
                    f"أكدت YouTube أن الفيديو {video_id} موجود في القناة الحالية.\n"
                    f"تحقق أنه يطابق المصدر {source_id} قبل تأكيد المطابقة.\n\nهل هو الفيديو المقصود؟",
                    parent=self.root,
                )
                if not confirmed:
                    return
                updated, decision = reconcile_upload_result(items, source_id, video_exists=True)
                if decision != "uploaded":
                    messagebox.showerror("تعذر الحفظ", "تغيرت حالة العنصر؛ أعد فحص قائمة الانتظار.", parent=self.root)
                    return
                source_record = next(
                    (entry for entry in items if str(entry.get("id") or "").strip() == source_id), {}
                )
                persist_upload_receipt(
                    source_id,
                    video_id,
                    account=account,
                    url=source_record.get("url", ""),
                    page=source_record.get("page", ""),
                    title=source_record.get("upload_title", source_record.get("title", "")),
                )
                save_uploaded_id(source_id)
                save_failed_queue(updated)
                append_history({
                    "source_id": source_id, "youtube_id": video_id,
                    "account": account, "status": "uploaded_reconciled",
                    "error": "تمت المطابقة يدوياً مع فيديو أكد YouTube وجوده في القناة الحالية.",
                })
                self._log(f"طوبقت محاولة المصدر {source_id} مع فيديو القناة {video_id}؛ لن تُعاد.")
                messagebox.showinfo("اكتملت المطابقة", "سُجل المصدر كمرفوع وأُزيل من قائمة الإعادة.", parent=self.root)
                return
            retry = messagebox.askyesno(
                "الفيديو غير موجود في القناة الحالية",
                f"لم يعثر YouTube على الفيديو {video_id} في القناة الحالية.\n"
                f"افحص YouTube Studio بنفسك. إذا تأكدت أن المصدر {source_id} لم يُرفع،"
                " هل تريد اعتماده لإعادة محاولة واحدة؟",
                parent=self.root,
            )
            if not retry:
                return
            updated, decision = reconcile_upload_result(items, source_id, video_exists=False)
            if decision != "retry":
                messagebox.showerror("تعذر الحفظ", "تغيرت حالة العنصر؛ أعد فحص قائمة الانتظار.", parent=self.root)
                return
            if is_shorts_marker(item):
                # علامة Shorts ليست مصدراً قابلاً للتنزيل؛ إبقاؤها «معتمدة»
                # كان سيجعلها تدور في القائمة بلا نهاية.
                updated = remove_queue_item(updated, source_id)
                save_failed_queue(updated)
                self._log(f"حُذفت علامة Shorts {source_id} بعد تأكيد عدم وجود الفيديو؛ أعد توليد المقطع من الأصل عند الحاجة.")
                messagebox.showinfo(
                    "حُذفت علامة Shorts",
                    "النسخة القصيرة لم تُرفع. أعد توليدها من الفيديو الأصلي إن أردت نشرها.",
                    parent=self.root,
                )
                return
            save_failed_queue(updated)
            self._log(f"اعتمد المشغّل إعادة محاولة المصدر {source_id} بعد التحقق من YouTube Studio.")
            messagebox.showinfo("أُجيزت إعادة المحاولة", "أُعيد العنصر إلى قائمة العمل؛ لن يبدأ الرفع إلا في الدورة التالية.", parent=self.root)
        except Exception as error:
            logging.exception("تعذر مطابقة نتيجة الرفع")
            messagebox.showerror("تعذر إكمال المطابقة", str(error), parent=self.root)

    def _release_policy_holds(self):
        worker = getattr(self, "_thread", None)
        if self._watching or (worker is not None and worker.is_alive()):
            messagebox.showwarning("العامل يعمل", "أوقف العامل أو انتظر انتهاء الدورة قبل تعديل قائمة الانتظار.", parent=self.root)
            return
        lock = self._queue_edit_lock("العامل يعمل")
        if lock is None:
            return
        try:
            self._release_policy_holds_locked()
        finally:
            lock.release()

    def _release_policy_holds_locked(self):
        try:
            items = load_failed_queue()
            safety_count = sum(
                item.get("last_error") == "content_safety_review_required" for item in items
            )
            publication_count = sum(
                item.get("last_error") == "publication_approval_required" for item in items
            )
            rights_count = sum(
                item.get("last_error") == "rights_review_required" for item in items
            )
            retry_count = sum(
                item.get("last_error") in {"abandoned", UPLOAD_REJECTED} for item in items
            )
            if not safety_count and not publication_count and not rights_count and not retry_count:
                messagebox.showinfo("لا توجد عناصر معلّقة", "لا توجد عناصر سياسة أو حقوق أو محاولات متوقفة تحتاج إلى إعادة فحص.", parent=self.root)
                return
            if safety_count:
                if not self.content_review_enabled_var.get():
                    messagebox.showwarning(
                        "بوابة الأمان معطّلة",
                        "فعّل بوابة مراجعة المحتوى وصحّح إعداداتها قبل تحرير عناصرها.",
                        parent=self.root,
                    )
                    return
                review_errors = validate_content_review_settings(
                    True,
                    self.cutter_root_var.get().strip(),
                    self.cutter_python_var.get().strip(),
                )
                if review_errors:
                    messagebox.showwarning(
                        "إعدادات بوابة الأمان غير مكتملة",
                        "\n".join(review_errors),
                        parent=self.root,
                    )
                    return
            if publication_count:
                publication_errors = validate_publication_controls(
                    self.priv_var.get(),
                    self.sched_var.get(),
                    self.review_before_upload_var.get(),
                    self.allow_public_automation_var.get(),
                    dry_run=self.dry_run_var.get(),
                )
                if publication_errors:
                    messagebox.showwarning(
                        "إعدادات النشر غير مكتملة",
                        "\n".join(publication_errors),
                        parent=self.root,
                    )
                    return
            if rights_count:
                rights_settings = {
                    "rights_gate_mode": self.rights_gate_var.get(),
                    "rights_operator_basis": self.rights_basis_var.get(),
                    "rights_operator_statement": self.rights_statement_e.get().strip(),
                    "rights_operator_evidence": self.rights_evidence_e.get().strip(),
                    "review_before_upload": self.review_before_upload_var.get(),
                    "dry_run": self.dry_run_var.get(),
                }
                rights_errors = automatic_rights_preflight_errors(rights_settings)
                if (
                    not rights_settings["review_before_upload"]
                    and not rights_settings["dry_run"]
                    and str(rights_settings["rights_gate_mode"]).strip().lower() == "strict"
                ):
                    rights_errors.append(
                        "فعّل المراجعة اليدوية لكل فيديو أو أكمل إقرار المشغل الحقيقي قبل إعادة العناصر إلى قائمة العمل."
                    )
                if rights_errors:
                    messagebox.showwarning(
                        "إعدادات بوابة الحقوق غير مكتملة",
                        "\n".join(rights_errors),
                        parent=self.root,
                    )
                    return
            confirmed = messagebox.askyesno(
                "إعادة فحص العناصر المعلّقة",
                f"ستعود العناصر ({rights_count} محجوبة بالحقوق) إلى قائمة العمل فقط، ولن تُرفع الآن؛ "
                "ستُفحص مجدداً في الدورة التالية. تأكد من إصلاح السبب الحقيقي قبل المتابعة. هل تريد المتابعة؟",
                parent=self.root,
            )
            if not confirmed:
                return
            released, count = release_policy_holds(items)
            if count:
                save_failed_queue(released)
            self._log(f"حُرّرت {count} عناصر لإعادة فحصها قبل الرفع.")
        except Exception as error:
            self._log(f"تعذر تحرير العناصر المعلّقة: {error}")

    # ─────────── المراجعة السريعة بالجملة ───────────
    def _bulk_release_errors(self, selected):
        """أخطاء تمنع تحرير عناصر محددة، بنفس شروط التحرير الجماعي الحالي.

        عنصر محجوب بالأمان لا يُحرَّر وبوابة الأمان معطّلة أو غير مكتملة،
        وعنصر محجوب بالنشر لا يُحرَّر وإعدادات النشر غير مكتملة، وعنصر
        محجوب بالحقوق لا يُحرَّر وإقرار المشغل غير مكتمل في الوضع الصارم.
        """
        errors = []
        reasons = {str(item.get("last_error") or "") for item in selected}
        if "content_safety_review_required" in reasons:
            if not self.content_review_enabled_var.get():
                errors.append("فعّل بوابة مراجعة المحتوى وصحّح إعداداتها قبل تحرير عناصرها.")
            else:
                errors.extend(validate_content_review_settings(
                    True,
                    self.cutter_root_var.get().strip(),
                    self.cutter_python_var.get().strip(),
                ))
        if "publication_approval_required" in reasons:
            errors.extend(validate_publication_controls(
                self.priv_var.get(),
                self.sched_var.get(),
                self.review_before_upload_var.get(),
                self.allow_public_automation_var.get(),
                dry_run=self.dry_run_var.get(),
            ))
        if "rights_review_required" in reasons:
            rights_settings = {
                "rights_gate_mode": self.rights_gate_var.get(),
                "rights_operator_basis": self.rights_basis_var.get(),
                "rights_operator_statement": self.rights_statement_e.get().strip(),
                "rights_operator_evidence": self.rights_evidence_e.get().strip(),
                "review_before_upload": self.review_before_upload_var.get(),
                "dry_run": self.dry_run_var.get(),
            }
            errors.extend(automatic_rights_preflight_errors(rights_settings))
            if (
                not rights_settings["review_before_upload"]
                and not rights_settings["dry_run"]
                and str(rights_settings["rights_gate_mode"]).strip().lower() == "strict"
            ):
                errors.append(
                    "فعّل المراجعة اليدوية لكل فيديو أو أكمل إقرار المشغل الحقيقي قبل إعادة العناصر إلى قائمة العمل."
                )
        return errors

    def _open_bulk_review(self):
        """نافذة المراجعة السريعة لقائمة الانتظار: تصفية وتحديد جماعي.

        إجراءاتها فرز فقط: إعادة الإدراج تعيد العنصر إلى قائمة العمل ليفحص
        مجدداً في الدورة التالية (ويبقى رفعه خاضعاً لنافذة المراجعة وبوابة
        الحقوق)، والحذف يزيله من القائمة؛ لا موافقة على الرفع تحدث هنا أبداً.
        """
        if getattr(self, "_bulk_review_window", None) is not None:
            try:
                window = self._bulk_review_window
                if window.winfo_exists():
                    window.lift()
                    return
            except tk.TclError:
                pass
            self._bulk_review_window = None
        if self._watching or (self._thread is not None and self._thread.is_alive()):
            messagebox.showwarning("العامل يعمل", "أوقف العامل قبل مراجعة قائمة الانتظار.", parent=self.root)
            return
        lock = self._queue_edit_lock("مراجعة قائمة الانتظار")
        if lock is None:
            return
        try:
            self._open_bulk_review_locked(lock)
        except Exception as error:
            try:
                lock.release()
            except Exception:
                pass
            self._log(f"تعذر فتح المراجعة السريعة: {error}")

    def _open_bulk_review_locked(self, lock):
        items = load_failed_queue()
        if not items:
            lock.release()
            messagebox.showinfo("قائمة الانتظار فارغة", "لا توجد عناصر فاشلة أو محجوبة تحتاج إلى مراجعة.", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        self._bulk_review_window = window
        window.title("مراجعة سريعة — قائمة الانتظار")
        window.transient(self.root)
        screen_w = window.winfo_screenwidth()
        screen_h = window.winfo_screenheight()
        width = max(760, min(1100, screen_w - 60))
        height = max(520, min(760, screen_h - 80))
        window.geometry(f"{width}x{height}")
        window.minsize(720, 480)
        window.configure(bg=BG)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(2, weight=1)

        released_lock = [False]

        def close_window():
            if not released_lock[0]:
                released_lock[0] = True
                try:
                    lock.release()
                except Exception:
                    pass
            self._bulk_review_window = None
            try:
                if window.winfo_exists():
                    window.destroy()
            except tk.TclError:
                pass

        state = {"items": items, "reason": "", "query": ""}

        header = tk.Frame(window, bg=PANEL, padx=16, pady=10)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="مراجعة سريعة — قائمة الانتظار", bg=PANEL, fg=TXT,
                 font=("Segoe UI Semibold", 15, "bold")).pack(anchor="e")
        tk.Label(header, text="إعادة الإدراج تعيد العنصر إلى قائمة العمل ليفحص مجدداً؛ "
                              "لا يُرفع أي عنصر من هنا.",
                 bg=PANEL, fg=TXT2, font=FSM).pack(anchor="e", pady=(2, 0))

        filters = tk.Frame(window, bg=BG, padx=16, pady=8)
        filters.grid(row=1, column=0, sticky="ew")
        filters.grid_columnconfigure(1, weight=1)
        tk.Label(filters, text="السبب:", bg=BG, fg=TXT, font=FB).grid(row=0, column=0, sticky="e")
        reasons_present = []
        for error, label in QUEUE_REASON_LABELS.items():
            if any(str(item.get("last_error") or "") == error for item in items):
                reasons_present.append((label, error))
        unknown_errors = sorted({str(item.get("last_error") or "")
                                 for item in items if str(item.get("last_error") or "")
                                 and str(item.get("last_error") or "") not in QUEUE_REASON_LABELS})
        for error in unknown_errors:
            reasons_present.append((error, error))
        reason_labels = ["الكل", *[label for label, _error in reasons_present]]
        reason_by_label = {label: error for label, error in reasons_present}
        reason_var = tk.StringVar(value="الكل")
        reason_combo = ttk.Combobox(filters, textvariable=reason_var, values=reason_labels,
                                    state="readonly", justify="right", width=28)
        reason_combo.grid(row=0, column=1, sticky="e", padx=(8, 0))
        tk.Label(filters, text="بحث (صفحة/عنوان):", bg=BG, fg=TXT, font=FB).grid(row=0, column=2, sticky="e", padx=(16, 0))
        query_var = tk.StringVar(value="")
        query_entry = tk.Entry(filters, textvariable=query_var, bg=INP, fg=TXT,
                               insertbackground=TXT, relief="flat", justify="right",
                               font=FB, highlightthickness=1, highlightbackground=BORDER)
        query_entry.grid(row=0, column=3, sticky="ew", padx=(8, 0), ipady=4)
        count_var = tk.StringVar(value="")
        tk.Label(filters, textvariable=count_var, bg=BG, fg=INFO, font=FB).grid(row=1, column=0, columnspan=4, sticky="e", pady=(6, 0))

        body = tk.Frame(window, bg=BG, padx=16)
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        cols = ("العنوان", "الصفحة", "السبب", "المحاولات")
        tree = ttk.Treeview(body, columns=cols, show="headings", height=14, selectmode="extended")
        for col, w in zip(cols, [420, 200, 180, 80]):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="center" if col != "العنوان" else "e")
        vsb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

        def refresh():
            for child in tree.get_children():
                tree.delete(child)
            shown = filter_bulk_review_items(state["items"], state["reason"], state["query"])
            for item in shown:
                source_id = str(item.get("id") or "").strip()
                if not source_id:
                    continue
                tree.insert("", "end", iid=source_id, values=(
                    str(item.get("upload_title") or item.get("title") or "بدون عنوان")[:90],
                    str(item.get("page") or "—")[:40],
                    queue_reason_label(item.get("last_error")),
                    str(item.get("attempts", 0)),
                ))
            count_var.set(f"المعروض: {len(shown)} من {len(state['items'])}")

        def apply_filters(*_args):
            state["reason"] = reason_by_label.get(reason_var.get(), "")
            state["query"] = query_var.get()
            refresh()

        reason_combo.bind("<<ComboboxSelected>>", apply_filters)
        query_var.trace_add("write", apply_filters)
        refresh()

        def selected_ids():
            return [str(iid).strip() for iid in tree.selection() if str(iid).strip()]

        def requeue_selected():
            ids = selected_ids()
            if not ids:
                messagebox.showinfo("لا يوجد تحديد", "حدّد عنصراً واحداً على الأقل لإعادة إدراجه.", parent=window)
                return
            if not messagebox.askyesno(
                "إعادة إدراج المحدد",
                f"ستعود {len(ids)} عناصر إلى قائمة العمل فقط، ولن تُرفع الآن؛ "
                "ستُفحص مجدداً في الدورة التالية. هل تريد المتابعة؟",
                parent=window,
            ):
                return
            selected = [item for item in state["items"]
                        if str(item.get("id") or "").strip() in set(ids)]
            release_errors = self._bulk_release_errors(selected)
            if release_errors:
                messagebox.showwarning(
                    "إعدادات البوابة غير مكتملة",
                    "\n".join(release_errors),
                    parent=window,
                )
                return
            released, count = release_policy_holds_for_ids(state["items"], ids)
            if count:
                save_failed_queue(released)
                state["items"] = released
                self._log(f"أعيد إدراج {count} عناصر من المراجعة السريعة.")
            else:
                messagebox.showinfo("لا تغيير", "لا توجد عناصر قابلة للتحرير ضمن المحدد.", parent=window)
            refresh()

        def delete_selected():
            ids = selected_ids()
            if not ids:
                messagebox.showinfo("لا يوجد تحديد", "حدّد عنصراً واحداً على الأقل لحذفه.", parent=window)
                return
            if not messagebox.askyesno(
                "حذف المحدد",
                f"سيُحذف {len(ids)} عناصر نهائياً من قائمة الانتظار. هل أنت متأكد؟",
                parent=window,
            ):
                return
            remaining = state["items"]
            for source_id in ids:
                remaining = remove_queue_item(remaining, source_id)
            save_failed_queue(remaining)
            state["items"] = remaining
            self._log(f"حُذف {len(ids)} عناصر من قائمة الانتظار.")
            refresh()

        def select_all_visible():
            tree.selection_set(tree.get_children())

        def toggle_focused():
            focused = tree.focus()
            if not focused:
                return
            if focused in tree.selection():
                tree.selection_remove(focused)
            else:
                tree.selection_add(focused)
            return "break"

        footer = tk.Frame(window, bg=PANEL, padx=16, pady=12)
        footer.grid(row=3, column=0, sticky="ew")
        tk.Label(footer, text="R: إعادة إدراج المحدد  •  Delete: حذف المحدد  •  A: تحديد الكل  •  "
                              "مسافة: تبديل التحديد  •  Esc: إغلاق",
                 bg=PANEL, fg=TXT2, font=FSM).pack(anchor="e", pady=(0, 8))
        actions = tk.Frame(footer, bg=PANEL)
        actions.pack(fill="x")
        Btn(actions, "إغلاق", close_window, "#455a64").pack(side="left")
        Btn(actions, "حذف المحدد", delete_selected, ERR).pack(side="left", padx=8)
        Btn(actions, "إعادة إدراج المحدد", requeue_selected, SUCCESS).pack(side="right")

        def _bulk_key_allowed():
            return not _shortcut_typing_focus(window.focus_get())

        tree.bind("<space>", lambda _event: toggle_focused())
        window.bind("<KeyPress-r>", lambda _event: _bulk_key_allowed() and requeue_selected())
        window.bind("<KeyPress-R>", lambda _event: _bulk_key_allowed() and requeue_selected())
        window.bind("<KeyPress-a>", lambda _event: _bulk_key_allowed() and select_all_visible())
        window.bind("<KeyPress-A>", lambda _event: _bulk_key_allowed() and select_all_visible())
        window.bind("<Delete>", lambda _event: _bulk_key_allowed() and delete_selected())
        window.bind("<Escape>", lambda _event: close_window())
        window.protocol("WM_DELETE_WINDOW", close_window)
        window.grab_set()
        tree.focus_set()

    def _update_ytdlp(self):
        if getattr(sys, "frozen", False):
            # لا Python ولا pip داخل النسخة المثبّتة؛ yt-dlp مضمّن مع الحزمة
            # ويُحدَّث عبر مثبّت جديد، لا من داخل التطبيق.
            self._log("تحديث yt-dlp غير متاح في النسخة المثبّتة؛ يأتي مضمّناً مع الحزمة.")
            return
        if getattr(self, "_ytdlp_update_running", False):
            self._log("تحديث yt-dlp يعمل بالفعل؛ انتظر انتهاءه.")
            return
        self._ytdlp_update_running = True

        def job():
            self._log("جاري تحديث yt-dlp…")
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "-U", "yt-dlp"],
                    capture_output=True, text=True, timeout=600)
                tail = (proc.stdout or proc.stderr).strip().splitlines()[-1:]
                self._log(("تم: " if proc.returncode == 0 else "خطأ: ") + (tail[0] if tail else "اكتمل التحديث"))
            except Exception as error:
                self._log(f"فشل التحديث: {error}")
            finally:
                self._ytdlp_update_running = False
        threading.Thread(target=job, daemon=True).start()

    # ─────────── تبويب الاستوديو (العنوان + الشعار) ───────────
    def _tab_studio(self):
        canvas = tk.Canvas(self.t_studio, bg=BG, highlightthickness=0)
        vsb = ttk.Scrollbar(self.t_studio, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        out = tk.Frame(canvas, bg=BG)
        win = canvas.create_window((0, 0), window=out, anchor="nw")
        out.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))
        canvas.bind_all("<MouseWheel>",
                        lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        pad = tk.Frame(out, bg=BG); pad.pack(fill="both", expand=True, padx=20, pady=10)

        # ── تحسين العنوان ──
        sec(pad, "تحسين العنوان قبل الرفع", "")
        c = mk_card(pad); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")
        self.preserve_facebook_title_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            inn,
            text="نقل عنوان Facebook إلى YouTube دون إعادة صياغة (افتراضي)",
            variable=self.preserve_facebook_title_var,
        ).pack(anchor="w", pady=2)
        tk.Label(
            inn,
            text="يحفظ صياغة العنوان والهاشتاجات مع تجريد إشارات المصدر (اسم الصفحة و«فيسبوك» وعبارات النقل)؛ ويتجاوز التحسين والبادئة واللاحقة وإضافة #Shorts. عنوان يتجاوز 100 حرف يتوقف للمراجعة ولا يُقص تلقائياً.",
            bg=CARD,
            fg=TXT2,
            font=FSM,
            wraplength=820,
            justify="left",
        ).pack(anchor="w", padx=(20, 0), pady=(0, 6))

        self.title_opt_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn, text="تحسين ذكي: إزالة الحشو والكلمات المكررة من عناوين فيسبوك",
                        variable=self.title_opt_var).pack(anchor="w", pady=2)
        self.omit_source_page_name_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            inn,
            text="حذف اسم صفحة المصدر من العنوان فقط",
            variable=self.omit_source_page_name_var,
        ).pack(anchor="w", pady=2)
        tk.Label(
            inn,
            text="يبقى اسم الصفحة ورابط المقطع في الوصف وسجل الحقوق.",
            bg=CARD,
            fg=TXT2,
            font=FSM,
        ).pack(anchor="w", padx=(20, 0), pady=(0, 4))

        self.auto_shorts_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn, text="إضافة #Shorts تلقائياً للمقاطع الأقصر من 60 ثانية",
                        variable=self.auto_shorts_var).pack(anchor="w", pady=2)
        r1 = tk.Frame(inn, bg=CARD); r1.pack(fill="x", pady=6)
        tk.Label(r1, text="بادئة العنوان:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.title_prefix_e = PEntry(r1, width=24)
        self.title_prefix_e.pack(side="left", padx=8, ipady=4)
        tk.Label(r1, text="لاحقة العنوان:", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.title_suffix_e = PEntry(r1, width=24)
        self.title_suffix_e.pack(side="left", padx=8, ipady=4)

        sec(pad, "الوصف والهاشتاجات", "")
        c1b = mk_card(pad); c1b.pack(fill="x", pady=(0, 10))
        inn1b = tk.Frame(c1b, bg=CARD, padx=14, pady=12); inn1b.pack(fill="x")
        self.auto_tags_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn1b, text="توليد هاشتاجات تلقائية في الوصف من كلمات العنوان + الوسوم",
                        variable=self.auto_tags_var).pack(anchor="w", pady=2)
        r1c = tk.Frame(inn1b, bg=CARD); r1c.pack(fill="x", pady=6)
        tk.Label(r1c, text="سطر حقوق/توقيع:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.credit_e = PEntry(r1c, ph="مثال: تابعونا على قناة الوطنية", width=50)
        self.credit_e.pack(side="left", padx=8, ipady=4)

        # ── تركيب الشعار ──
        sec(pad, "الشعار فوق الشعار الأصلي (يتطلب ffmpeg)", "")
        c2 = mk_card(pad); c2.pack(fill="x", pady=(0, 10))
        inn2 = tk.Frame(c2, bg=CARD, padx=14, pady=12); inn2.pack(fill="x")
        self.logo_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn2, text="تفعيل تركيب شعارك على الفيديو قبل الرفع",
                        variable=self.logo_enabled_var).pack(anchor="w", pady=2)
        self.cover_old_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn2, text="تغطية شعار الصفحة الأصلي بخلفية معتمة تحت شعارك",
                        variable=self.cover_old_var).pack(anchor="w", pady=2)
        self.plate_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn2, text="لوحة داكنة خلف الشعار (بدونها: شعارك يوضع فوق شعار القناة القديم مباشرة)",
                        variable=self.plate_var).pack(anchor="w", pady=2)
        r2 = tk.Frame(inn2, bg=CARD); r2.pack(fill="x", pady=6)
        tk.Label(r2, text="ملف الشعار:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.logo_path_var = tk.StringVar(value="logo.png")
        tk.Entry(r2, textvariable=self.logo_path_var, bg=INP, fg=TXT, relief="flat",
                 font=FB, width=38, highlightthickness=1,
                 highlightbackground=BORDER).pack(side="left", padx=8, ipady=4)
        Btn(r2, "اختيار", self._pick_logo, "#37474f").pack(side="left")
        r3 = tk.Frame(inn2, bg=CARD); r3.pack(fill="x", pady=6)
        tk.Label(r3, text="الموضع:", bg=CARD, fg=TXT, width=14, anchor="e").pack(side="left")
        self.logo_pos_var = tk.StringVar(value="أعلى اليمين")
        ttk.Combobox(r3, textvariable=self.logo_pos_var, state="readonly", width=12,
                     values=list(LOGO_POSITIONS.keys())).pack(side="left", padx=8)
        tk.Label(r3, text="الحجم % من العرض:", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.logo_scale_e = PEntry(r3, width=5); self.logo_scale_e.insert(0, "8")
        self.logo_scale_e.pack(side="left", padx=6)
        tk.Label(r3, text="الشفافية %:", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.logo_op_e = PEntry(r3, width=5); self.logo_op_e.insert(0, "100")
        self.logo_op_e.pack(side="left", padx=6)
        r3b = tk.Frame(inn2, bg=CARD); r3b.pack(fill="x", pady=6)
        tk.Label(r3b, text="عرض بطاقة التغطية (%):", bg=CARD, fg=TXT,
                 width=22, anchor="e").pack(side="left")
        self.logo_cover_width_e = PEntry(r3b, width=5)
        self.logo_cover_width_e.insert(0, "20")
        self.logo_cover_width_e.pack(side="left", padx=8)
        tk.Label(r3b, text="10–40% من عرض الفيديو", bg=CARD, fg=TXT2,
                 font=FSM).pack(side="left")
        r3s = tk.Frame(inn2, bg=CARD); r3s.pack(fill="x", pady=4)
        self.secondary_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(r3s, text="علامة شعار ثانوية صغيرة في الركن المقابل (تظهر أثناء المقطع)",
                        variable=self.secondary_var).pack(side="left")
        self.secondary_cover_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(r3s, text="مع غطاء معتم تحت العلامة الثانوية",
                        variable=self.secondary_cover_var).pack(side="left", padx=(12, 0))
        tk.Label(inn2, text="ضع شعارك بجانب البرنامج باسم logo.png (يفضّل PNG بخلفية شفافة)",
                 bg=CARD, fg=TXT2, font=FSM).pack(anchor="w", pady=(4, 0))

        # ── المصغرة والنسخة القصيرة ──
        sec(pad, "صورة مصغرة ونسخة قصيرة", "")
        c2b = mk_card(pad); c2b.pack(fill="x", pady=(0, 10))
        inn2b = tk.Frame(c2b, bg=CARD, padx=14, pady=12); inn2b.pack(fill="x")
        self.review_before_upload_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn2b, text="معاينة وموافقة يدوية قبل كل رفع (العنوان، الوصف، الخصوصية والصورة المصغرة)",
                        variable=self.review_before_upload_var).pack(anchor="w", pady=2)
        self.rights_auto_draft_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn2b, text="إنشاء مسودة غير معتمدة لتوثيق التحويلات؛ لا تثبت الملكية أو الإذن — يلزم الإقرار اليدوي قبل الرفع",
                        variable=self.rights_auto_draft_var).pack(anchor="w", pady=2)
        gate_row = tk.Frame(inn2b, bg=CARD); gate_row.pack(fill="x", pady=(6, 2))
        tk.Label(gate_row, text="بوابة الحقوق:", bg=CARD, fg=TXT,
                 width=13, anchor="e").pack(side="left")
        self.rights_gate_var = tk.StringVar(value="strict")
        ttk.Combobox(gate_row, textvariable=self.rights_gate_var, state="readonly",
                     width=22, values=("strict", "operator_confirmed")).pack(side="left", padx=8)
        tk.Label(gate_row, text="أساس الحقوق:", bg=CARD, fg=TXT,
                 width=12, anchor="e").pack(side="left")
        self.rights_basis_var = tk.StringVar(value="owned")
        ttk.Combobox(gate_row, textvariable=self.rights_basis_var, state="readonly",
                     width=16, values=tuple(RIGHTS_BASIS_LABELS)).pack(side="left", padx=8)
        stmt_row = tk.Frame(inn2b, bg=CARD); stmt_row.pack(fill="x", pady=2)
        tk.Label(stmt_row, text="إقرار المشغل:", bg=CARD, fg=TXT,
                 width=13, anchor="e").pack(side="left")
        self.rights_statement_e = tk.Entry(stmt_row, bg=INP, fg=TXT, relief="flat",
                                           font=FB, highlightthickness=1,
                                           highlightbackground=BORDER)
        self.rights_statement_e.pack(side="left", fill="x", expand=True, padx=8, ipady=4)
        ev_row = tk.Frame(inn2b, bg=CARD); ev_row.pack(fill="x", pady=2)
        tk.Label(ev_row, text="مرجع الإثبات:", bg=CARD, fg=TXT,
                 width=13, anchor="e").pack(side="left")
        self.rights_evidence_e = tk.Entry(ev_row, bg=INP, fg=TXT, relief="flat",
                                          font=FB, highlightthickness=1,
                                          highlightbackground=BORDER)
        self.rights_evidence_e.pack(side="left", fill="x", expand=True, padx=8, ipady=4)
        tk.Label(inn2b, text="operator_confirmed: يُرفع آلياً بناءً على الإقرار المحفوظ ويُوثّق في rights_manifest.json. "
                             "strict: يتوقف الرفع حتى الإقرار اليدوي لكل مقطع.",
                 bg=CARD, fg=TXT2, font=FSM, wraplength=680, justify="right"
                 ).pack(anchor="e", pady=(2, 0))
        self.thumbnail_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn2b, text="توليد صورة مصغرة من الفيديو مع العنوان ورفعها (50 وحدة/رفع — تتطلب قناة موثّقة)",
                        variable=self.thumbnail_var).pack(anchor="w", pady=2)
        self.shorts_cut_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(inn2b, text="قص المشهد الأعلى صوتاً كنسخة Shorts إضافية (للمقاطع 95 ثانية وأكثر)",
                        variable=self.shorts_cut_var).pack(anchor="w", pady=2)

        # ── فلاتر المحتوى ──
        sec(pad, "فلاتر المحتوى")
        c3 = mk_card(pad); c3.pack(fill="x")
        inn3 = tk.Frame(c3, bg=CARD, padx=14, pady=12); inn3.pack(fill="x")
        r4 = tk.Frame(inn3, bg=CARD); r4.pack(fill="x", pady=4)
        tk.Label(r4, text="أدنى مدة (ثانية):", bg=CARD, fg=TXT, width=16, anchor="e").pack(side="left")
        self.min_dur_e = PEntry(r4, width=6); self.min_dur_e.insert(0, "0")
        self.min_dur_e.pack(side="left", padx=6)
        tk.Label(r4, text="أقصى مدة (ثانية، 0 = بلا سقف):", bg=CARD, fg=TXT).pack(side="left", padx=(14, 0))
        self.max_dur_e = PEntry(r4, width=6); self.max_dur_e.insert(0, "0")
        self.max_dur_e.pack(side="left", padx=6)
        tk.Label(inn3, text="الفيديوهات خارج النطاق تُتخطى وتُؤرشف ولا تُعاد.",
                 bg=CARD, fg=TXT2, font=FSM).pack(anchor="w", pady=(4, 0))

        self.dedupe_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inn3, text="منع رفع نفس المحتوى مرتين (تطابق العناوين بين الصفحات)",
                        variable=self.dedupe_var).pack(anchor="w", pady=6)

        sec(pad, "بوابة مراجعة سياسة المحتوى", "")
        c4 = mk_card(pad); c4.pack(fill="x", pady=(10, 0))
        inn4 = tk.Frame(c4, bg=CARD, padx=14, pady=12); inn4.pack(fill="x")
        self.content_review_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            inn4,
            text="اشترط تقرير مراجعة نصية حديثة قبل كل رفع؛ أي تقرير مفقود أو غير واضح يوقفه",
            variable=self.content_review_enabled_var,
        ).pack(anchor="w", pady=2)
        cutter_root_row = tk.Frame(inn4, bg=CARD); cutter_root_row.pack(fill="x", pady=5)
        tk.Label(cutter_root_row, text="مجلد OUSSAMA Cutter:", bg=CARD, fg=TXT,
                 width=20, anchor="e").pack(side="left")
        self.cutter_root_var = tk.StringVar(value="")
        tk.Entry(cutter_root_row, textvariable=self.cutter_root_var, bg=INP, fg=TXT,
                 relief="flat", font=FB, width=48, highlightthickness=1,
                 highlightbackground=BORDER).pack(side="left", padx=8, ipady=4)
        Btn(cutter_root_row, "اختيار المجلد", self._pick_cutter_root, "#37474f").pack(side="left")
        cutter_python_row = tk.Frame(inn4, bg=CARD); cutter_python_row.pack(fill="x", pady=5)
        tk.Label(cutter_python_row, text="Python الخاص بالمراجع:", bg=CARD, fg=TXT,
                 width=20, anchor="e").pack(side="left")
        self.cutter_python_var = tk.StringVar(value="")
        tk.Entry(cutter_python_row, textvariable=self.cutter_python_var, bg=INP, fg=TXT,
                 relief="flat", font=FB, width=48, highlightthickness=1,
                 highlightbackground=BORDER).pack(side="left", padx=8, ipady=4)
        Btn(cutter_python_row, "اختيار Python", self._pick_cutter_python, "#37474f").pack(side="left")
        tk.Label(
            inn4,
            text="عند تفعيلها، يمرّ الفيديو النهائي إلى أداة Cutter المحلية؛ قد ترسل الأداة نص التفريغ إلى مزوّد ذكاء اصطناعي حسب إعدادها. الفحص نصّي فقط، لا يحلل الصور ولا يضمن قرار YouTube. زر إعادة المحاولة يحرّر العناصر المعلّقة فقط؛ ثم يعيد العامل فحصها قبل أي رفع.",
            bg=CARD, fg=TXT2, font=FSM, wraplength=900, justify="left",
        ).pack(anchor="w", pady=(4, 8))
        Btn(inn4, "إعادة فحص العناصر المعلّقة", self._release_policy_holds,
            "#7f1d1d").pack(anchor="w")
        tk.Label(
            inn4,
            text="إذا انقطع الاتصال أثناء videos.insert، لا يعيد البرنامج الرفع تلقائياً؛ طابق النتيجة هنا لتجنب نسخة مكررة.",
            bg=CARD, fg=TXT2, font=FSM, wraplength=900, justify="left",
        ).pack(anchor="w", pady=(8, 4))
        Btn(inn4, "مطابقة نتيجة رفع غير مؤكدة", self._reconcile_unknown_upload,
            "#8a5b13").pack(anchor="w")


    def _pick_logo(self):
        path = filedialog.askopenfilename(
            filetypes=[("صور", "*.png *.jpg *.jpeg *.webp"), ("كل الملفات", "*.*")])
        if path:
            self.logo_path_var.set(path)

    # ─────────── تبويب السجل ───────────
    def _tab_log(self):
        out = tk.Frame(self.t_log, bg=BG)
        out.pack(fill="both", expand=True, padx=14, pady=10)
        actions = tk.Frame(out, bg=BG)
        actions.pack(fill="x", pady=(0, 8))
        self.diagnostic_report_button = Btn(
            actions,
            "إنشاء تقرير تشخيصي",
            self._create_diagnostic_report,
            "#455a64",
        )
        self.diagnostic_report_button.pack(side="left")
        tk.Label(
            actions,
            text="تقرير محلي للتشخيص؛ راجعه قبل مشاركته.",
            bg=BG,
            fg=TXT2,
            font=FSM,
        ).pack(side="left", padx=10)

        lf = tk.Frame(out, bg=INP, highlightbackground=BORDER, highlightthickness=1)
        lf.pack(fill="both", expand=True)
        self.log_txt = tk.Text(lf, bg=INP, fg=TXT, font=FM, wrap="word",
                               state="disabled", relief="flat", padx=10, pady=8)
        vsb = ttk.Scrollbar(lf, orient="vertical", command=self.log_txt.yview)
        self.log_txt.configure(yscrollcommand=vsb.set)
        self.log_txt.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.log_txt.tag_config("ok", foreground=SUCCESS)
        self.log_txt.tag_config("err", foreground=ERR)
        self.log_txt.tag_config("warn", foreground=WARN)
        self.log_txt.tag_config("ts", foreground="#555570")

    def _create_diagnostic_report(self):
        if self._diagnostic_report_running:
            return
        self._diagnostic_report_running = True
        self.diagnostic_report_button.config(state="disabled")
        self._log("بدأ جمع مؤشرات تشخيصية محلية؛ لا تُرسل أي بيانات إلى خدمة خارجية.")

        def worker():
            try:
                path = write_diagnostic_report(APP_DIRECTORY, __version__)
                result = {"path": os.path.relpath(path, APP_DIRECTORY)}
            except Exception as error:
                logging.exception("تعذر إنشاء التقرير التشخيصي المحلي: %s", type(error).__name__)
                result = {"error_type": type(error).__name__}
            self._uiq.put(("diagnostic_report_finished", result))

        threading.Thread(
            target=worker,
            daemon=True,
            name="diagnostic-report-worker",
        ).start()

    def _log(self, msg, replace_last=False):
        msg = redact_sensitive_text(msg)
        if not replace_last and "pytest" not in sys.modules:
            try:
                _configure_cli_logger().info("%s", msg)
            except Exception:
                logging.exception("تعذر حفظ رسالة واجهة المستخدم في automation.log")
        self._logq.put((msg, replace_last))

    # ─────────── تبويب الحسابات ───────────
    def _tab_accounts(self):
        out = tk.Frame(self.t_accs, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)
        sec(out, "إدارة الحسابات", "")
        c = mk_card(out); c.pack(fill="x", pady=(0, 10))
        inn = tk.Frame(c, bg=CARD, padx=14, pady=12); inn.pack(fill="x")
        self.acc_lb = tk.Listbox(inn, bg=INP, fg=TXT, font=FB, relief="flat", height=8)
        self.acc_lb.pack(fill="x", pady=8)
        for a in self.accounts:
            self.acc_lb.insert("end", a)
        r = tk.Frame(inn, bg=CARD); r.pack(fill="x")
        self.new_acc_e = PEntry(r, ph="اسم الحساب", width=30)
        self.new_acc_e.pack(side="left", ipady=4)
        Btn(r, "إضافة", self._acc_add, ACCENT).pack(side="left", padx=10)
        Btn(r, "حذف", self._acc_del, ERR).pack(side="left")

    def _acc_add(self):
        n = self.new_acc_e.val().strip()
        if n and n not in self.accounts:
            self.accounts.append(n); save_accounts(self.accounts)
            self.acc_lb.insert("end", n); self.acc_combo["values"] = self.accounts
        self.new_acc_e.delete(0, "end"); self.new_acc_e._put()

    def _acc_del(self):
        s = self.acc_lb.curselection()
        if s:
            n = self.acc_lb.get(s[0]); self.accounts.remove(n); save_accounts(self.accounts)
            self.acc_lb.delete(s[0]); self.acc_combo["values"] = self.accounts

    # ─────────── لوحة التحكم ───────────
    def _tab_dashboard(self):
        out = tk.Frame(self.t_dash, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=10)
        sec(out, "إحصائيات الأداء", "")
        self.stats_card = StatsCard(out)
        row = tk.Frame(out, bg=BG); row.pack(pady=10)
        Btn(row, "تحديث البيانات", lambda: self.stats_card.refresh(), color="#455a64").pack(side="left", padx=5)
        Btn(row, "فتح الأرشيف", self._open_history, color="#37474f").pack(side="left", padx=5)
        Btn(row, "مراجعة سريعة لقائمة الانتظار", self._open_bulk_review, color="#2e7d32").pack(side="left", padx=5)
        self._preflight_btn = Btn(row, "فحص الجاهزية", self._start_readiness_check, color="#1f6feb")
        self._preflight_btn.pack(side="left", padx=5)
        tk.Label(
            out,
            text="الفحص محلي للمتطلبات والإعدادات؛ لا يرفع ملفات ولا يغيّر إعداداتك.",
            bg=BG,
            fg=TXT2,
            font=FS,
        ).pack(anchor="w", pady=(2, 0))

    def _start_readiness_check(self):
        if self._watching or (self._thread is not None and self._thread.is_alive()):
            messagebox.showwarning(
                "العامل يعمل",
                "أوقف العامل قبل فحص الجاهزية حتى لا تُقرأ الإعدادات أثناء التشغيل.",
                parent=self.root,
            )
            return
        if self._preflight_running:
            return
        self._preflight_running = True
        self._preflight_btn.config(state="disabled")
        self.status_lbl.config(text="جاري فحص الجاهزية...", fg=WARN)

        def worker():
            try:
                result = run_readiness_check(APP_DIRECTORY)
            except Exception as error:
                logging.exception("تعذر إكمال فحص الجاهزية")
                result = (2, f"تعذر إكمال فحص الجاهزية: {error}")
            self._uiq.put(("preflight_result", result))

        threading.Thread(target=worker, daemon=True).start()

    def _show_readiness_report(self, return_code, output):
        window = tk.Toplevel(self.root)
        title = "تقرير الجاهزية — جاهز" if return_code == 0 else "تقرير الجاهزية — يحتاج مراجعة"
        window.title(title)
        window.geometry("860x620")
        window.minsize(680, 440)
        window.configure(bg=PANEL)
        window.transient(self.root)
        window.grid_rowconfigure(1, weight=1)
        window.grid_columnconfigure(0, weight=1)

        tk.Label(
            window,
            text=title,
            bg=PANEL,
            fg=SUCCESS if return_code == 0 else WARN,
            font=FB,
            anchor="e",
        ).grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 10))

        body = tk.Frame(window, bg=PANEL)
        body.grid(row=1, column=0, sticky="nsew", padx=18)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        report = tk.Text(
            body,
            wrap="word",
            bg=BG,
            fg=TXT,
            insertbackground=TXT,
            relief="flat",
            padx=12,
            pady=10,
            font=("TkDefaultFont", 10),
        )
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=report.yview)
        report.configure(yscrollcommand=scrollbar.set)
        report.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        report.insert("1.0", output or "لم يُنتج التشخيص تقريراً.")
        report.configure(state="disabled")

        actions = tk.Frame(window, bg=PANEL)
        actions.grid(row=2, column=0, sticky="ew", padx=18, pady=14)

        def copy_report():
            self.root.clipboard_clear()
            self.root.clipboard_append(output or "لم يُنتج التشخيص تقريراً.")
            self.status_lbl.config(text="نُسخ تقرير الجاهزية", fg=SUCCESS)

        Btn(actions, "نسخ التقرير", copy_report, "#455a64").pack(side="left")
        Btn(actions, "إغلاق", window.destroy, ACCENT).pack(side="right")
        window.grab_set()
        window.lift()

    def _open_history(self):
        if os.path.exists(HISTORY_FILE):
            try:
                os.startfile(HISTORY_FILE)  # Windows
            except AttributeError:
                try:
                    subprocess.Popen(
                        ["xdg-open", HISTORY_FILE],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    ).poll()
                except OSError as error:
                    messagebox.showerror("الأرشيف", f"تعذر فتح الملف: {error}", parent=self.root)
        else:
            messagebox.showinfo("الأرشيف", "لا يوجد أرشيف بعد — سيُنشأ مع أول عملية.")

    # ─────────── التذييل والتحكم ───────────
    def _build_footer(self):
        # تخطيط grid ثابت — قضيب الأزرار ظاهر دائماً مهما كان حجم النافذة
        tk.Frame(self.root, bg=BORDER, height=1).grid(row=2, column=0, sticky="ew")
        foot = tk.Frame(self.root, bg=PANEL, pady=15)
        foot.grid(row=3, column=0, sticky="ew")
        inn = tk.Frame(foot, bg=PANEL); inn.pack(padx=25, fill="x")

        pg_row = tk.Frame(inn, bg=PANEL); pg_row.pack(fill="x", pady=(0, 8))
        self.prog_var = tk.DoubleVar()
        ttk.Progressbar(pg_row, variable=self.prog_var, orient="horizontal",
                        mode="determinate").pack(side="left", fill="x", expand=True, padx=(0, 15))
        self.pct_lbl = tk.Label(pg_row, text="0%", bg=PANEL, fg=ACCENT, font=FS, width=5)
        self.pct_lbl.pack(side="right")

        ctrl = tk.Frame(inn, bg=PANEL); ctrl.pack(fill="x")
        self.status_lbl = tk.Label(ctrl, text="جاهز — الصفحات محفوظة في pages.json",
                                   bg=PANEL, fg=TXT2, font=FB)
        self.status_lbl.pack(side="left")

        self.start_once_btn = Btn(ctrl, "▶ تشغيل مرة واحدة", lambda: self._do_start(False), SUCCESS)
        self.start_once_btn.pack(side="right")
        self.watch_btn = Btn(ctrl, "بدء المراقبة المستمرة", lambda: self._do_start(True), ACCENT)
        self.watch_btn.pack(side="right", padx=10)
        self.stop_btn = Btn(ctrl, "إيقاف", self._do_stop, ERR)
        self.stop_btn.pack(side="right")
        self.stop_btn.config(state="disabled")

    def _do_stop(self):
        self._stop.set()
        self._cancel_pending_review()
        self._save_ui_settings()
        self.status_lbl.config(text="جاري الإيقاف...", fg=ERR)
        self.countdown_var.set("جاري الإيقاف...")

    def _show_upload_review(self, request):
        if request["ready"].is_set() or self._stop.is_set():
            request["decision"].update({"action": "cancel"})
            request["ready"].set()
            return

        payload = request["payload"]
        window = tk.Toplevel(self.root)
        self._pending_review = {**request, "window": window}
        window.title("مراجعة الفيديو قبل الرفع")
        window.transient(self.root)
        screen_w = window.winfo_screenwidth()
        screen_h = window.winfo_screenheight()
        width = max(720, min(1040, screen_w - 60))
        height = max(640, min(900, screen_h - 70))
        window.geometry(f"{width}x{height}")
        window.minsize(680, 600)
        window.configure(bg=BG)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(1, weight=1)

        top = tk.Frame(window, bg=PANEL, padx=18, pady=12)
        top.grid(row=0, column=0, sticky="ew")
        tk.Label(top, text="معاينة وموافقة قبل الرفع", bg=PANEL, fg=TXT,
                 font=("Segoe UI Semibold", 16, "bold")).pack(anchor="e")
        tk.Label(top, text=f"الصفحة: {payload.get('page') or 'غير محددة'}  •  "
                           f"المدة: {int(payload.get('duration') or 0)} ثانية",
                 bg=PANEL, fg=TXT2, font=FSM).pack(anchor="e", pady=(4, 0))
        tk.Label(top, text=f"راجعت {getattr(self, '_run_review_count', 0)} في هذه الدورة  •  "
                           "Ctrl+Enter: موافقة  •  S: تخطي  •  A: موافقة",
                 bg=PANEL, fg=INFO, font=FSM).pack(anchor="e", pady=(2, 0))
        review_tags = payload.get("tags") or []
        if isinstance(review_tags, str):
            review_tags = [review_tags]
        review_tags_text = "، ".join(str(tag).strip() for tag in review_tags if str(tag).strip())
        tk.Label(
            top,
            text="وسوم YouTube التي ستُرسل: " + (review_tags_text or "لا توجد"),
            bg=PANEL,
            fg=TXT2,
            font=FSM,
            justify="right",
            wraplength=width - 48,
        ).pack(anchor="e", pady=(4, 0))
        duplicate_matches = payload.get("duplicate_matches", [])
        channel_index_warning = payload.get("channel_index_warning", "")
        rights_manifest_warning = payload.get("rights_manifest_warning", "")
        warning_lines = ["تغيير الشعار أو العنوان وحده لا يجعل الفيديو أصلياً ولا يضمن قبوله لتحقيق الربح."]
        if payload.get("title_missing"):
            warning_lines.insert(0, "لم يعثر Facebook على عنوان صالح؛ هذا العنوان ليس منقولاً من المصدر، أدخل عنواناً يدوياً قبل الموافقة.")
        if rights_manifest_warning:
            warning_lines.append(f"{rights_manifest_warning}")
        if channel_index_warning:
            warning_lines.append(f"{channel_index_warning}")
        if duplicate_matches:
            if any(match.get("match_type") == "visual_fingerprint" for match in duplicate_matches):
                warning_lines.append("تشابه بصري محتمل مع فيديو رفعه هذا المشروع سابقاً؛ البصمة قرينة للمراجعة وليست حكماً نهائياً.")
            else:
                warning_lines.append("احتمال تكرار: التشابه مبني على العنوان/المدة فقط، وليس إثباتاً لتطابق الفيديو.")
            for match in duplicate_matches[:3]:
                details = f"• {match.get('title', '')[:95]}"
                if match.get("matched_frames") is not None:
                    details += f" — تطابق بصري في {match['matched_frames']} إطارات"
                if match.get("published_at"):
                    details += f" — {match['published_at'][:10]}"
                if match.get("duration_delta") is not None:
                    details += f" — فرق المدة {match['duration_delta']} ث"
                if match.get("video_id"):
                    details += f" — https://www.youtube.com/watch?v={match['video_id']}"
                warning_lines.append(details)
        warning_lines.extend(build_upload_review_warnings(payload))
        if warning_lines:
            tk.Label(top, text="\n".join(warning_lines), bg=PANEL, fg=WARN,
                     font=FSM, justify="right", wraplength=width - 48).pack(anchor="e", pady=(8, 0))

        body = tk.Frame(window, bg=BG, padx=18, pady=12)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)

        preview_frame = tk.Frame(body, bg=CARD, padx=10, pady=8)
        preview_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        preview_frame.grid_columnconfigure(0, weight=1)
        preview_path = payload.get("thumbnail_path")
        preview_label = tk.Label(preview_frame, bg=CARD, fg=TXT2, font=FB)
        preview_label.pack(pady=4)

        def display_preview(path):
            if path and os.path.isfile(path):
                try:
                    from PIL import ImageTk
                    image = Image.open(path).convert("RGB")
                    image.thumbnail((width - 90, 340), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(image)
                    preview_label.configure(image=photo, text="")
                    preview_label.image = photo
                    window._review_photo = photo
                    return True
                except Exception as error:
                    logging.warning("تعذر عرض الصورة المصغرة في نافذة المراجعة: %s", error)
                    preview_label.configure(image="", text="تعذر عرض الصورة المصغرة؛ ستظل بيانات الفيديو قابلة للمراجعة.")
                    preview_label.image = None
                    return False
            preview_label.configure(image="", text="لا توجد صورة مصغرة للمعاينة.")
            preview_label.image = None
            return False

        display_preview(preview_path)

        thumbnail_base_path = payload.get("thumbnail_base_path")
        preview_job = [None]
        request["preview_job"] = preview_job
        preview_status = tk.Label(preview_frame, text="تتحدث المعاينة مع تعديل العنوان.",
                                  bg=CARD, fg=TXT2, font=FSM)
        preview_status.pack(anchor="e", pady=(2, 0))

        def refresh_thumbnail_preview():
            preview_job[0] = None
            if not thumbnail_base_path or not preview_path:
                return
            rendered = render_thumbnail_title_from_base(
                thumbnail_base_path, title_var.get().strip(), out_path=preview_path)
            if rendered:
                display_preview(rendered)
                preview_status.configure(text="المعاينة مطابقة للعنوان الحالي.", fg=SUCCESS)
            else:
                preview_status.configure(text="تعذر تحديث الصورة؛ لن تُرفع صورة مصغّرة مخصصة.", fg=WARN)

        def schedule_thumbnail_preview(*_args):
            if preview_job[0] is not None:
                try:
                    window.after_cancel(preview_job[0])
                except tk.TclError:
                    pass
            preview_job[0] = window.after(180, refresh_thumbnail_preview)

        fields = tk.Frame(body, bg=CARD, padx=14, pady=10)
        fields.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        fields.grid_columnconfigure(0, weight=1)
        tk.Label(fields, text="العنوان (حتى 100 حرف):", bg=CARD, fg=TXT,
                 font=FB).grid(row=0, column=0, sticky="e")
        title_var = tk.StringVar(value=payload.get("title", ""))
        title_entry = tk.Entry(fields, textvariable=title_var, bg=INP, fg=TXT,
                               insertbackground=TXT, relief="flat", justify="right",
                               font=FB, highlightthickness=1, highlightbackground=BORDER)
        title_entry.grid(row=1, column=0, sticky="ew", pady=(4, 8), ipady=5)
        title_var.trace_add("write", schedule_thumbnail_preview)

        tk.Label(fields, text="الوصف (حتى 5000 حرف):", bg=CARD, fg=TXT,
                 font=FB).grid(row=2, column=0, sticky="e")
        desc_frame = tk.Frame(fields, bg=CARD)
        desc_frame.grid(row=3, column=0, sticky="ew", pady=(4, 8))
        desc_frame.grid_columnconfigure(0, weight=1)
        desc_text = tk.Text(desc_frame, height=5, wrap="word", bg=INP, fg=TXT,
                            insertbackground=TXT, relief="flat", font=FB,
                            highlightthickness=1, highlightbackground=BORDER)
        desc_scroll = ttk.Scrollbar(desc_frame, orient="vertical", command=desc_text.yview)
        desc_text.configure(yscrollcommand=desc_scroll.set)
        desc_text.grid(row=0, column=0, sticky="ew")
        desc_scroll.grid(row=0, column=1, sticky="ns")
        desc_text.insert("1.0", payload.get("description", ""))

        privacy_names = {"private": "خاص", "unlisted": "غير مدرج", "public": "عام"}
        privacy_values = list(privacy_names.values())
        current_privacy = payload.get("privacy", "private")
        privacy_var = tk.StringVar(value=privacy_names.get(current_privacy, "خاص"))
        privacy_row = tk.Frame(fields, bg=CARD)
        privacy_row.grid(row=4, column=0, sticky="ew")
        tk.Label(privacy_row, text="الخصوصية:", bg=CARD, fg=TXT,
                 font=FB).pack(side="right", padx=(8, 0))
        privacy_combo = ttk.Combobox(privacy_row, textvariable=privacy_var,
                                     values=privacy_values, state="readonly", width=16)
        privacy_combo.pack(side="right")
        scheduled = bool(payload.get("scheduled"))
        if scheduled:
            privacy_var.set("خاص")
            privacy_combo.configure(state="disabled")
            tk.Label(privacy_row, text="النشر المجدول يبقى خاصاً حتى موعده.",
                     bg=CARD, fg=TXT2, font=FSM).pack(side="right", padx=10)

        initial_rights = payload.get("rights_record") or {}
        remembered = getattr(self, "_last_rights_form", None) or {}
        rights_form = initial_rights_form(initial_rights, remembered)
        basis_choices = ["اختر أساس حقوق الاستخدام…", *RIGHTS_BASIS_LABELS.values()]
        basis_var = tk.StringVar(value=RIGHTS_BASIS_LABELS.get(
            rights_form["rights_basis"], basis_choices[0]))
        evidence_var = tk.StringVar(value=rights_form["evidence_reference"])
        # الإقرار لا يُورَّث أبداً: كل فيديو يحتاج تأكيداً صريحاً جديداً.
        attested_var = tk.BooleanVar(value=rights_form["attested"])
        rights_box = tk.LabelFrame(
            fields, text="الحقوق والإضافة التحريرية الأصلية", bg=CARD, fg=TXT,
            padx=10, pady=6, font=FB
        )
        rights_box.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        rights_box.grid_columnconfigure(0, weight=1)
        tk.Label(rights_box, text="أساس حق النشر:", bg=CARD, fg=TXT, font=FB).grid(
            row=0, column=0, sticky="e")
        basis_combo = ttk.Combobox(
            rights_box, textvariable=basis_var, values=basis_choices,
            state="readonly", justify="right")
        basis_combo.grid(row=1, column=0, sticky="ew", pady=(2, 6))
        tk.Label(rights_box, text="مرجع الترخيص أو الإذن (إذا كان المحتوى مرخّصاً):",
                 bg=CARD, fg=TXT, font=FB).grid(row=2, column=0, sticky="e")
        evidence_entry = tk.Entry(
            rights_box, textvariable=evidence_var, bg=INP, fg=TXT,
            insertbackground=TXT, relief="flat", justify="right", font=FB,
            highlightthickness=1, highlightbackground=BORDER)
        evidence_entry.grid(row=3, column=0, sticky="ew", pady=(2, 6), ipady=4)
        tk.Label(rights_box, text="ما الإضافة الأصلية الفعلية؟ (تعليق، تحليل، تقرير، سياق جديد…):",
                 bg=CARD, fg=TXT, font=FB).grid(row=4, column=0, sticky="e")
        contribution_text = tk.Text(
            rights_box, height=2, wrap="word", bg=INP, fg=TXT,
            insertbackground=TXT, relief="flat", font=FB,
            highlightthickness=1, highlightbackground=BORDER)
        contribution_text.grid(row=5, column=0, sticky="ew", pady=(2, 6))
        contribution_text.insert("1.0", rights_form["original_contribution"])
        tk.Label(rights_box, text="إذا ظهر تشابه: وضّح الفرق الفعلي عن الفيديو السابق:",
                 bg=CARD, fg=TXT, font=FB).grid(row=6, column=0, sticky="e")
        duplicate_note_text = tk.Text(
            rights_box, height=2, wrap="word", bg=INP, fg=TXT,
            insertbackground=TXT, relief="flat", font=FB,
            highlightthickness=1, highlightbackground=BORDER)
        duplicate_note_text.grid(row=7, column=0, sticky="ew", pady=(2, 6))
        duplicate_note_text.insert("1.0", initial_rights.get("duplicate_review_note", ""))
        tk.Checkbutton(
            rights_box,
            text="أؤكد أن لدي حق النشر أو إذناً موثقاً، وأن وصفي للإضافة الأصلية دقيق.",
            variable=attested_var, bg=CARD, fg=TXT, selectcolor=INP,
            activebackground=CARD, activeforeground=TXT, justify="right",
            wraplength=width - 100, font=FB
        ).grid(row=8, column=0, sticky="e", pady=(2, 0))

        footer = tk.Frame(window, bg=PANEL, padx=16, pady=12)
        footer.grid(row=2, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        tk.Label(footer, text="الموافقة ترفع الفيديو. إغلاق النافذة يتخطاه دون رفع.",
                 bg=PANEL, fg=TXT2, font=FSM).grid(row=0, column=0, sticky="w", pady=(0, 8))

        def finish(action):
            if request["ready"].is_set():
                return
            # مؤقت المعاينة مسجّل على المفسّر لا على النافذة: destroy لا
            # يلغيه، فيعمل لاحقاً على عناصر ميتة ويعيد إنشاء ملف المعاينة
            # بعد أن حذفه العامل.
            if preview_job[0] is not None:
                try:
                    window.after_cancel(preview_job[0])
                except tk.TclError:
                    pass
                preview_job[0] = None
            decision = {"action": action}
            if action == "approve":
                title = title_var.get().strip()
                description = desc_text.get("1.0", "end-1c").strip()
                if not title:
                    messagebox.showerror("عنوان مطلوب", "اكتب عنواناً قبل الموافقة.", parent=window)
                    return
                if len(title) > 100:
                    messagebox.showerror("العنوان طويل", "حد عنوان YouTube هو 100 حرف.", parent=window)
                    return
                if len(description) > 5000:
                    messagebox.showerror("الوصف طويل", "اختصر الوصف إلى 5000 حرف أو أقل.", parent=window)
                    return
                selected_basis = next(
                    (key for key, label in RIGHTS_BASIS_LABELS.items() if label == basis_var.get()), "")
                rights_record = new_rights_record(
                    rights_basis=selected_basis,
                    evidence_reference=evidence_var.get(),
                    original_contribution=contribution_text.get("1.0", "end-1c"),
                    duplicate_review_note=duplicate_note_text.get("1.0", "end-1c"),
                    source_url=payload.get("source_url", ""),
                    attested=attested_var.get(),
                )
                rights_errors = rights_record_errors(rights_record, bool(duplicate_matches))
                if rights_errors:
                    messagebox.showerror(
                        "مراجعة الحقوق مطلوبة",
                        "لا يمكن رفع الفيديو قبل استكمال هذه النقاط:\n• " + "\n• ".join(rights_errors),
                        parent=window,
                    )
                    return
                # يُعبَّأ نموذج الحقوق في الحوار التالي من هذا الفيديو؛
                # الإقرار نفسه لا يُورَّث ويبقى تأكيداً صريحاً لكل فيديو.
                self._last_rights_form = {
                    "rights_basis": selected_basis,
                    "evidence_reference": evidence_var.get(),
                    "original_contribution": contribution_text.get("1.0", "end-1c"),
                }
                selected_privacy = "private" if scheduled else next(
                    (key for key, value in privacy_names.items() if value == privacy_var.get()),
                    "private")
                thumbnail_for_upload = None
                if thumbnail_base_path and preview_path:
                    if preview_job[0] is not None:
                        try:
                            window.after_cancel(preview_job[0])
                        except tk.TclError:
                            pass
                        preview_job[0] = None
                    thumbnail_for_upload = render_thumbnail_title_from_base(
                        thumbnail_base_path, title, out_path=preview_path)
                    if thumbnail_for_upload:
                        display_preview(thumbnail_for_upload)
                        preview_status.configure(text="تمت مزامنة الصورة المصغّرة مع العنوان.", fg=SUCCESS)
                    else:
                        preview_status.configure(text="تعذر إنشاء الصورة المخصصة؛ سيُرفع الفيديو دونها.", fg=WARN)
                decision.update({"title": title, "description": description,
                                 "privacy": selected_privacy,
                                 "thumbnail_path": thumbnail_for_upload,
                                 "rights_record": rights_record})
            request["decision"].update(decision)
            if action in ("approve", "skip"):
                self._run_review_count = getattr(self, "_run_review_count", 0) + 1
            request["ready"].set()
            self._pending_review = None
            try:
                if window.winfo_exists():
                    window.destroy()
            except tk.TclError:
                pass

        def stop_worker():
            self._stop.set()
            self._save_ui_settings()
            self.status_lbl.config(text="جاري الإيقاف...", fg=ERR)
            self.countdown_var.set("جاري الإيقاف...")
            finish("cancel")

        actions = tk.Frame(footer, bg=PANEL)
        actions.grid(row=1, column=0, sticky="ew")
        Btn(actions, "تخطي هذا الفيديو", lambda: finish("skip"), "#455a64").pack(side="left")
        Btn(actions, "إيقاف العامل", stop_worker, ERR).pack(side="left", padx=8)
        Btn(actions, "موافقة ورفع", lambda: finish("approve"), SUCCESS).pack(side="right")
        window.protocol("WM_DELETE_WINDOW", lambda: finish("skip"))
        window.bind("<Escape>", lambda _event: finish("skip"))

        def _review_key_allowed():
            """الاختصارات أحادية الحرف لا تعمل أثناء الكتابة في حقل نصي."""
            return not _shortcut_typing_focus(window.focus_get())

        window.bind("<Control-Return>", lambda _event: finish("approve"))
        window.bind("<KeyPress-a>", lambda _event: _review_key_allowed() and finish("approve"))
        window.bind("<KeyPress-A>", lambda _event: _review_key_allowed() and finish("approve"))
        window.bind("<KeyPress-s>", lambda _event: _review_key_allowed() and finish("skip"))
        window.bind("<KeyPress-S>", lambda _event: _review_key_allowed() and finish("skip"))
        window.grab_set()
        window.lift()
        title_entry.focus_set()

    # ─────────── مضخة رسائل الواجهة ───────────
    def _poll(self):
        """ينفذ كل تحديثات Tkinter من الخيط الرئيسي فقط.

        استثناء واحد داخل معالجة حدث كان يقتل سلسلة after نهائياً: تتجمد
        الواجهة، ولا يُعالج حدث "finished"، ويبقى العامل ينتظر موافقة مراجعة
        لن تظهر. الآن تُعزل الأخطاء وتُعاد الجدولة دائماً.
        """
        try:
            self._drain_queues()
        except Exception:
            logging.exception("تعذر تحديث الواجهة؛ سأعيد المحاولة في النبضة التالية")
        if self._closing:
            return
        try:
            self._poll_after_id = self.root.after(100, self._poll)
        except tk.TclError:
            self._poll_after_id = None

    def _drain_queues(self):
        while not self._logq.empty():
            msg, repl = self._logq.get_nowait()
            self.log_txt.configure(state="normal")
            ts = datetime.now().strftime("%H:%M:%S")
            if repl and self._last_log_replace:
                self.log_txt.delete("end-2l", "end-1c")
            low = msg
            if "خطأ" in low or "فشل" in low or "رفض" in low:
                tag = "err"
            elif "تحذير" in low or "تعذر" in low or "تنبيه" in low:
                tag = "warn"
            elif "اكتملت" in low or "نجاح" in low or "تم الرفع" in low:
                tag = "ok"
            else:
                tag = "info"
            self.log_txt.insert("end", f"[{ts}] ", "ts")
            self.log_txt.insert("end", f"{msg}\n", tag)
            self.log_txt.see("end")
            self.log_txt.configure(state="disabled")
            self._last_log_replace = repl

        while not self._uiq.empty():
            event, payload = self._uiq.get_nowait()
            try:
                self._handle_ui_event(event, payload)
            except Exception:
                logging.exception("تعذر معالجة حدث واجهة: %s", event)

    def _handle_ui_event(self, event, payload):
        """يعالج حدثاً واحداً؛ منفصل ليبقى عزل الأخطاء واضحاً في _drain_queues."""
        if event == "review_request":
            if self._stop.is_set() or payload["ready"].is_set():
                payload["decision"].update({"action": "cancel"})
                payload["ready"].set()
            else:
                try:
                    self._show_upload_review(payload)
                except Exception as error:
                    logging.exception("تعذر فتح نافذة مراجعة الفيديو")
                    payload["decision"].update({"action": "cancel"})
                    payload["ready"].set()
                    self._log(f"تعذر فتح نافذة المراجعة؛ أُعيد الفيديو إلى قائمة الانتظار: {error}")
        elif event == "progress":
            self.prog_var.set(payload)
            self.pct_lbl.config(text=f"{payload}%")
        elif event == "countdown":
            self.countdown_var.set(payload)
        elif event == "facebook_network_test_finished":
            self._facebook_network_test_running = False
            self.facebook_network_test_button.config(state="normal")
            route = payload.get("route")
            if route == "proxy":
                message = "منفذ الوكيل يستجيب؛ اختبر صفحة المصدر للتأكد من أن Facebook متاح عبره."
                color = WARN
            elif route:
                route_label = {"ipv4": "IPv4", "ipv6": "IPv6", "direct": "المسار المباشر"}.get(route, route)
                message = f"اتصال TCP بفيسبوك متاح عبر {route_label}؛ لم تُختبر صلاحية تسجيل الدخول أو الصفحة."
                color = SUCCESS
            else:
                timeout = payload.get("timeout", DEFAULT_NETWORK_PREFLIGHT_TIMEOUT)
                message = (
                    f"تعذر اتصال TCP عبر {timeout} ثانية لكل مسار. افحص إن كان الإنترنت يعمل "
                    "في المتصفح أو يحجب جدار حماية Windows/مزود الخدمة Facebook."
                )
                color = ERR
            self.facebook_network_status_var.set(message)
            self.facebook_network_status_label.config(fg=color)
            self._log(message)
        elif event == "facebook_probe_result":
            self._finish_facebook_page_probe(payload)
        elif event == "preflight_result":
            self._preflight_running = False
            self._preflight_btn.config(state="normal")
            return_code, output = payload
            status = "فحص الجاهزية اكتمل" if return_code == 0 else "فحص الجاهزية يحتاج مراجعة"
            color = SUCCESS if return_code == 0 else WARN
            self.status_lbl.config(text=status, fg=color)
            self._show_readiness_report(return_code, output)
        elif event == "diagnostic_report_finished":
            self._diagnostic_report_running = False
            self.diagnostic_report_button.config(state="normal")
            if payload.get("path"):
                self._log(
                    f"حُفظ التقرير التشخيصي محلياً في {payload['path']}. "
                    "راجعه قبل مشاركته؛ لا يحتوي على قيم كوكيز أو رموز OAuth."
                )
            else:
                self._log(
                    "تعذر إنشاء التقرير التشخيصي؛ راجع errors.log محلياً "
                    f"(نوع الخطأ: {payload.get('error_type', 'غير معروف')})."
                )
        elif event == "page_status":
            url = payload.get("url") if isinstance(payload, dict) else None
            if not isinstance(url, str) or not _is_valid_facebook_status_url(url):
                logging.warning("تجاهل حدث حالة صفحة بمصدر غير صالح")
                return
            previous = clean_source_status_record(self.page_status.get(url)) or {}
            current = advance_source_status_record(payload, previous)
            if current is None:
                return
            self.page_status[url] = current
            try:
                save_page_status(self.page_status)
            except OSError:
                logging.exception("تعذر حفظ آخر حالة للصفحات")
            self.source_health_history = record_source_health_check(
                self.source_health_history, current
            )
            try:
                save_source_health_history(self.source_health_history)
            except OSError:
                logging.exception("تعذر حفظ ملخص صحة المصادر")
            if should_alert_on_failure_streak(
                previous.get("failure_streak", 0),
                current.get("failure_streak", 0),
                FAILURE_ALERT_THRESHOLD,
            ):
                source_name = next((
                    str(page.get("name")).strip()
                    for page in self.pages
                    if page.get("url") == url and str(page.get("name") or "").strip()
                ), "مصدر Facebook")
                self._log(
                    f"تنبيه صحة المصادر: {source_name} تعثّر {current['failure_streak']} مرات متتالية. "
                    f"{current['action']}"
                )
            self._refresh_watch_tree()
            self._refresh_source_health_trend()
        elif event == "quota":
            self.quota_var.set(f"طلبات الرفع اليوم: {payload['used']} / {payload['limit']}")
        elif event == "ai_test_finished":
            self._ai_test_running = False
            if getattr(self, "ai_test_btn", None) is not None:
                self.ai_test_btn.config(state="normal")
            statuses = payload.get("statuses") or {}
            if statuses:
                self._reload_ai_tree(statuses)
            if payload.get("error"):
                self._log(f"توقف اختبار المفاتيح: {payload['error']}")
        elif event == "update_available":
            self._update_check_running = False
            self.status_lbl.config(text=f"تحديث متوفر: v{payload.version}", fg=ACCENT)
            self._log(f"إصدار جديد متوفر: v{payload.version} — افتح نافذة التحديثات للتحميل.")
            self._show_update_dialog(payload)
        elif event == "update_check_finished":
            self._update_check_running = False
            if payload.get("manual"):
                if payload.get("error"):
                    messagebox.showwarning(
                        "تعذر التحقق من التحديثات",
                        "تعذر الوصول إلى GitHub الآن؛ تحقق من الاتصال وحاول لاحقاً.",
                        parent=self.root,
                    )
                else:
                    messagebox.showinfo(
                        "لا توجد تحديثات", f"أنت على أحدث إصدار (v{__version__}).", parent=self.root
                    )
                self.status_lbl.config(text="جاهز", fg=TXT2)
        elif event == "update_download_progress":
            dlg = self._update_dialog
            if dlg is not None:
                downloaded, total = payload
                if total:
                    dlg["status_var"].set(
                        f"جارٍ تنزيل المثبّت… {downloaded // (1024 * 1024)} / {total // (1024 * 1024)} MB"
                    )
        elif event == "update_download_finished":
            dlg = self._update_dialog
            if dlg is None:
                return
            dlg["downloading"] = False
            if payload.get("error"):
                dlg["status_var"].set("فشل التنزيل")
                messagebox.showerror("تعذر تنزيل المثبّت", payload["error"], parent=dlg["window"])
                dlg["action_btn"].config(state="normal")
                return
            path = payload["path"]
            dlg["status_var"].set("تم التنزيل")
            if messagebox.askyesno(
                "تثبيت التحديث",
                "تم تنزيل المثبّت. تثبيته الآن؟ سيُغلق التطبيق.",
                parent=dlg["window"],
            ):
                try:
                    updater.launch_installer(path)
                except Exception as error:
                    messagebox.showerror("تعذر تشغيل المثبّت", str(error), parent=dlg["window"])
                    dlg["action_btn"].config(state="normal")
                    return
                dlg["window"].destroy()
                self._update_dialog = None
                self._on_close()
            else:
                dlg["action_btn"].config(state="normal")
        elif event == "finished":
            self._finish_worker(payload)

    # ════════════════════════════════════════════════
    # إعدادات العامل — تُقرأ قبل بدء الخيط الخلفي
    # ════════════════════════════════════════════════
    def _capture_worker_settings(self):
        try:
            min_delay = int(self.min_d.get() or 20)
            max_delay = int(self.max_d.get() or 60)
            between_videos = int(self.delay_e.get() or 10)
            interval = int(self.interval_e.get() or 10)
            daily_upload_limit = int(self.quota_e.get() or DEFAULT_DAILY_UPLOAD_LIMIT)
            max_attempts = int(self.max_att_e.get() or 3)
            min_disk = float(self.disk_e.get() or 2)
        except ValueError as error:
            raise ValueError("أدخل أرقاماً صحيحة للتأخيرات وفاصل المراقبة وحد الرفع.") from error
        if min_delay < 1 or max_delay < min_delay or between_videos < 0:
            raise ValueError("تحقق من نطاق الجدولة والتأخير بين الفيديوهات.")
        if not (1 <= interval <= 720):
            raise ValueError("فاصل المراقبة يجب أن يكون بين 1 و720 دقيقة.")
        if not (1 <= max_attempts <= 10):
            raise ValueError("محاولات الفاشل بين 1 و10.")
        if daily_upload_limit < 1:
            raise ValueError("حد الرفع اليومي يجب أن يكون رقماً موجباً.")

        if not math.isfinite(min_disk) or min_disk < 0:
            raise ValueError("قيمة مساحة القرص غير صالحة.")
        try:
            logo_scale = int(self.logo_scale_e.get() or 8)
            logo_opacity = int(self.logo_op_e.get() or 100)
            logo_cover_width = int(self.logo_cover_width_e.get() or 20)
            min_dur = int(self.min_dur_e.get() or 0)
            max_dur = int(self.max_dur_e.get() or 0)
        except ValueError as error:
            raise ValueError("أدخل أرقاماً صحيحة لإعدادات الشعار وفلاتر المدة.") from error
        if not (1 <= logo_scale <= 60) or not (5 <= logo_opacity <= 100):
            raise ValueError("حجم الشعار بين 1 و60%، والشفافية بين 5 و100%.")
        if not (10 <= logo_cover_width <= 40):
            raise ValueError("عرض بطاقة التغطية بين 10 و40% من عرض الفيديو.")
        if min_dur < 0 or max_dur < 0 or (max_dur and max_dur <= min_dur):
            raise ValueError("تحقق من نطاق فلتر المدة.")
        if self.logo_enabled_var.get() and not ffmpeg_available():
            raise ValueError("فعّلتَ تركيب الشعار لكن ffmpeg غير مثبت على الجهاز.\n"
                             "حمّله من ffmpeg.org وأضفه إلى PATH، أو عطّل الميزة.")
        logo_path = self.logo_path_var.get().strip()
        if self.logo_enabled_var.get() and not os.path.isfile(logo_path):
            raise ValueError("فعّلتَ تركيب الشعار لكن الملف غير موجود. اختر صورة صالحة؛ يفضّل PNG بخلفية شفافة.")
        content_review_enabled = self.content_review_enabled_var.get()
        dry_run = self.dry_run_var.get()
        cutter_root = self.cutter_root_var.get().strip()
        cutter_python = self.cutter_python_var.get().strip()
        review_errors = validate_content_review_settings(
            content_review_enabled and not dry_run, cutter_root, cutter_python
        )
        if review_errors:
            raise ValueError("إعدادات بوابة مراجعة المحتوى غير مكتملة:\n• " + "\n• ".join(review_errors))
        allow_public_automation = self.allow_public_automation_var.get()
        publication_errors = validate_publication_controls(
            self.priv_var.get(),
            self.sched_var.get(),
            self.review_before_upload_var.get(),
            allow_public_automation,
            dry_run=dry_run,
        )
        if publication_errors:
            raise ValueError("إعدادات النشر تحتاج تأكيداً صريحاً:\n• " + "\n• ".join(publication_errors))


        video_directory_value = self.video_directory_e.get().strip()
        client_secrets_value = self.client_secrets_e.get().strip()
        if not video_directory_value or not client_secrets_value:
            raise ValueError("حدد مجلد الفيديو وملف عميل OAuth في تبويب المسارات المحلية.")
        if "\x00" in video_directory_value or "\x00" in client_secrets_value:
            raise ValueError("أحد المسارات يحتوي محرفاً غير صالح.")
        video_directory = _app_path(video_directory_value)
        client_secrets_file = _app_path(client_secrets_value)

        try:
            facebook_network_preflight = config.getboolean("WATCH", "NETWORK_PREFLIGHT", fallback=True)
        except (ValueError, configparser.Error):
            facebook_network_preflight = True
        return {
            "account": self.acc_var.get().strip(),
            "video_directory": video_directory,
            "client_secrets_file": client_secrets_file,
            "headless": self.headless_var.get(),
            "remove_tags": self.remove_tags_var.get(),
            "extra_description": self.desc_e.get("1.0", "end").strip(),
            "schedule_enabled": self.sched_var.get(),
            "min_delay": min_delay,
            "max_delay": max_delay,
            "privacy": self.priv_var.get(),
            "dry_run": dry_run,
            "dry_run_limit": _config_int("SETTINGS", "DRY_RUN_LIMIT", DEFAULT_DRY_RUN_LIMIT),
            "failed_max_age_days": _bounded_int(
                _config_int("SETTINGS", "FAILED_MAX_AGE_DAYS",
                            FAILED_QUEUE_MAX_AGE_DAYS),
                FAILED_QUEUE_MAX_AGE_DAYS, 0, 3650),
            "shorts_first": _config_bool("SETTINGS", "SHORTS_FIRST", True),
            "queue_alert_threshold": _queue_alert_threshold(),
            "content_review_enabled": content_review_enabled,
            "cutter_root": cutter_root,
            "allow_public_automation": allow_public_automation,

            "cutter_python": cutter_python,
            "tags": self.tags_e.get().split(","),
            "delete_after_upload": self.del_after_var.get(),
            "between_videos": between_videos,
            "interval_minutes": interval,
            "fast_scrape": self.fast_scrape_var.get(),
            "facebook_network_preflight": facebook_network_preflight,
            "daily_upload_limit": daily_upload_limit,
            "max_attempts": max_attempts,
            "min_disk_gb": min_disk,
            "telegram_enabled": self.tg_enabled_var.get(),
            "tg_token": self.tg_token_e.get(),
            "tg_chat_id": self.tg_chat_e.get(),
            "tg_errors": self.tg_errors_var.get(),
            "cookies_enabled": self.cookies_enabled_var.get(),
            "cookies_file": self.cookies_path_var.get().strip(),
            "dedupe_content": self.dedupe_var.get(),
            "ai_enabled": self.ai_enabled_var.get(),
            "ai_model": self.ai_model_var.get(),
            "ai_style": self.ai_style_var.get(),
            "local_transcription_enabled": self.local_transcription_var.get(),
            "transcription_model": self.transcription_model_var.get(),
            "transcription_device": (
                self.transcription_device_var.get()
                if self.transcription_device_var.get() in TRANSCRIPTION_DEVICES
                else "auto"
            ),
            # ── الاستوديو ──
            "title_optimize": self.title_opt_var.get(),
            "preserve_facebook_title": self.preserve_facebook_title_var.get(),
            "omit_source_page_name": self.omit_source_page_name_var.get(),
            "auto_shorts": self.auto_shorts_var.get(),
            "title_prefix": self.title_prefix_e.get().strip(),
            "title_suffix": self.title_suffix_e.get().strip(),
            "auto_hashtags": self.auto_tags_var.get(),
            "credit_line": self.credit_e.val().strip(),
            "logo_enabled": self.logo_enabled_var.get(),
            "logo_path": self.logo_path_var.get().strip(),
            "logo_position": self.logo_pos_var.get(),
            "logo_scale": logo_scale,
            "logo_opacity": logo_opacity,
            "logo_cover_width": logo_cover_width,
            "logo_cover_old": self.cover_old_var.get(),
            "logo_plate": self.plate_var.get(),
            "logo_secondary_enabled": self.secondary_var.get(),
            "logo_secondary_cover_old": self.secondary_cover_var.get(),
            "logo_hw_encode": _config_bool("STUDIO", "LOGO_HW_ENCODE", True),
            "playlist_id": self.playlist_e.get().strip(),
            "review_before_upload": self.review_before_upload_var.get(),
            "rights_auto_draft": self.rights_auto_draft_var.get(),
            "rights_gate_mode": self.rights_gate_var.get(),
            "rights_operator_basis": self.rights_basis_var.get(),
            "rights_operator_statement": self.rights_statement_e.get().strip(),
            "rights_operator_evidence": self.rights_evidence_e.get().strip(),
            "thumbnail_enabled": self.thumbnail_var.get(),
            "shorts_cut_enabled": self.shorts_cut_var.get(),
            "min_duration": min_dur,
            "max_duration": max_dur,
            "category": YT_CATEGORIES.get(
                self.cat_var.get(), str(self.cat_var.get() or "25")),
        }

    def _apply_runtime_paths(self, settings):
        global VIDEO_DIRECTORY, CLIENT_SECRETS_FILE
        video_directory = _app_path(settings.get("video_directory") or VIDEO_DIRECTORY)
        client_secrets_file = _app_path(settings.get("client_secrets_file") or CLIENT_SECRETS_FILE)
        try:
            os.makedirs(video_directory, exist_ok=True)
            if not os.path.isdir(video_directory) or not os.access(video_directory, os.W_OK | os.X_OK):
                raise OSError("selected video directory is not writable")
        except OSError as error:
            raise ValueError(
                "تعذر استخدام مجلد الفيديو المحدد. اختر مجلداً محلياً موجوداً أو قابلاً للإنشاء والكتابة."
            ) from error
        VIDEO_DIRECTORY = video_directory
        CLIENT_SECRETS_FILE = client_secrets_file
        settings["video_directory"] = video_directory
        settings["client_secrets_file"] = client_secrets_file
        if not config.has_section("SETTINGS"):
            config.add_section("SETTINGS")
        config.set("SETTINGS", "VIDEO_DIRECTORY", video_directory)
        config.set("SETTINGS", "CLIENT_SECRETS_FILE", client_secrets_file)

    def _do_start(self, watch_mode):
        if self._closing:
            return
        if getattr(self, "_facebook_probe_running", False):
            messagebox.showwarning(
                "اختبار Facebook يعمل",
                "انتظر انتهاء اختبار الصفحة قبل بدء المراقبة.",
                parent=self.root,
            )
            return
        if self._thread is not None and self._thread.is_alive():
            self._log("العامل الحالي ما زال يعمل؛ لن أبدأ عملية متزامنة ثانية.")
            return
        pages = [p for p in self._get_pages() if p.get("enabled", True)]
        if not pages:
            messagebox.showerror("خطأ", "أضف صفحة مفعّلة واحدة على الأقل")
            return
        try:
            settings = self._capture_worker_settings()
        except ValueError as error:
            messagebox.showerror("خطأ في الإعدادات", str(error))
            return
        if not settings["account"]:
            messagebox.showerror("خطأ", "اختر حساب YouTube نشطاً أولاً")
            return
        rights_setup_errors = automatic_rights_preflight_errors(settings)
        if rights_setup_errors:
            self._log("أُوقف التشغيل قبل الاتصال بـFacebook أو تنزيل أي فيديو بسبب نقص إعدادات بوابة الحقوق:")
            for error in rights_setup_errors:
                self._log(f"• {error}")
            self._log("أكمل الإقرار الحقيقي ومرجع الإثبات في الاستوديو > حقوق النشر، أو استخدم المراجعة اليدوية لكل فيديو؛ لا تُدخل إقراراً غير صحيح.")
            self.status_lbl.config(text="التشغيل الآلي متوقف: أكمل إعداد بوابة الحقوق", fg=WARN)
            self.nb.select(self.t_log)
            return
        if self._save_ui_settings() is False:
            self.status_lbl.config(text="لم يبدأ التشغيل: تعذر حفظ الإعدادات", fg=ERR)
            return
        try:
            self._apply_runtime_paths(settings)
        except ValueError as error:
            messagebox.showerror("مسار غير صالح", str(error), parent=self.root)
            self._log(f"لم يبدأ التشغيل بسبب إعداد مسار غير صالح: {error}")
            return
        self._stop.clear()
        self._last_rights_form = None
        self._run_review_count = 0
        self._watching = watch_mode
        self.start_once_btn.config(state="disabled")
        self.watch_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        mode_txt = "المراقبة المستمرة تعمل…" if watch_mode else "تشغيل مرة واحدة…"
        self.status_lbl.config(text=mode_txt, fg=SUCCESS)
        self.nb.select(self.t_log if not watch_mode else self.t_watch)
        self._thread = threading.Thread(
            target=self._worker, args=(pages, settings, watch_mode),
            daemon=False, name="fb-youtube-watch-worker",
        )
        self._thread.start()

    # ════════════════════════════════════════════════
    # منطق العامل الخلفي — لا يلمس Tkinter إطلاقاً
    # ════════════════════════════════════════════════
    def _worker(self, pages, settings, watch_mode):
        up_total, fail_total = 0, 0
        network_error_total = 0
        cycle_error_total = 0
        fatal_error = None
        run_lock = None
        _orig_log = self._log
        _had_own_log = "_log" in self.__dict__

        def _progress_log(msg, replace_last=False):
            if _cycle_progress_payload() is not None:
                _set_cycle_progress(last_log=str(msg))
            try:
                return _orig_log(msg, replace_last=replace_last)
            except TypeError:
                return _orig_log(msg)

        self._log = _progress_log
        try:
            run_lock = AutomationRunLock(os.path.join(APP_DIRECTORY, ".automation.lock")).acquire()
            if settings.get("cli_mode"):
                yt, error = get_youtube(settings["account"], allow_interactive=False)
            else:
                yt, error = get_youtube(settings["account"])
            if not yt:
                fatal_error = error or "تعذر ربط حساب YouTube."
                self._log(f"خطأ: {fatal_error}")
                return
            self._log("متصل بـ YouTube API")
            quota = QuotaManager(settings["daily_upload_limit"], self._log)
            ctx = {"yt": yt, "quota": quota, "account": settings["account"]}
            self._uiq.put(("quota", {"used": quota.used, "limit": quota.daily_limit}))

            if not watch_mode:
                up, fail = self._run_cycle(ctx, pages, settings, watch_mode=False)
                up_total, fail_total = up, fail
                network_error_total = int(bool(ctx.pop("facebook_network_unavailable", False)))
            else:
                self._log(f"بدأت المراقبة المستمرة — الفحص كل {settings['interval_minutes']} دقيقة")
                send_telegram(settings, "بدأت المراقبة المستمرة للريلز.", self._log)
                cycle, consec_errors = 0, 0
                while not self._stop.is_set():
                    cycle += 1
                    try:
                        self._log(f"━━ دورة المراقبة #{cycle} ━━")
                        up, fail = self._run_cycle(ctx, pages, settings, watch_mode=True)
                        up_total += up; fail_total += fail
                        network_unavailable = bool(ctx.pop("facebook_network_unavailable", False))
                        if network_unavailable:
                            network_error_total += 1
                        if ctx.pop("facebook_auth_required", False):
                            self._log("المراقبة معلّقة بانتظار جلسة Facebook صالحة؛ لن تُعاد محاولات تسجيل الدخول تلقائياً.")
                            if settings.get("tg_errors"):
                                try:
                                    send_telegram(settings, "المراقبة معلّقة: أكمل التحقق من Facebook، حدّث ملف cookies واضغط حفظ إعدادات Facebook. ستُستأنف المراقبة تلقائياً عند اكتشاف جلسة صالحة.", self._log)
                                except Exception:
                                    logging.exception("تعذر إرسال تنبيه انتهاء جلسة Facebook")
                            previous_cookie_fingerprint = ctx.pop("facebook_cookie_fingerprint", None)
                            if self._wait_for_facebook_cookie_refresh(settings, previous_cookie_fingerprint):
                                self._log("اكتُشف ملف cookies محدّث؛ ستُستأنف المراقبة في الدورة التالية.")
                                continue
                            break
                        if ctx.get("channel_limit_reached"):
                            self._log("توقف الرفع عند حد القناة اليومي؛ أعد تشغيل البرنامج بعد تجدد الحد.")
                            break
                        if ctx.pop("youtube_auth_required", False):
                            self._log("المراقبة متوقفة بانتظار تجديد تفويض YouTube؛ لن تُعاد المحاولات تلقائياً.")
                            break
                        if not settings.get("dry_run"):
                            self.stats["cycles"] = self.stats.get("cycles", 0) + 1
                        if network_unavailable:
                            consec_errors += 1
                            wait_min = min(60, settings["interval_minutes"] * (2 ** consec_errors))
                            self._log(f"تعذر فحص بعض صفحات المصدر؛ إعادة الفحص بعد {wait_min} دقيقة.")
                        else:
                            consec_errors = 0
                            wait_min = settings["interval_minutes"]
                    except Exception as error:
                        consec_errors += 1
                        cycle_error_total += 1
                        logging.exception("خطأ غير متوقع في دورة المراقبة #%s", cycle)
                        wait_min = min(60, settings["interval_minutes"] * (2 ** consec_errors))
                        self._log(f"خطأ في الدورة: {error} — إعادة المحاولة بعد {wait_min} دقيقة")
                        if settings.get("tg_errors"):
                            send_telegram(settings, f"خطأ في دورة المراقبة: {error}", self._log)
                    if self._stop.is_set():
                        break
                    self._maybe_daily_summary(settings)
                    _set_cycle_progress(phase="waiting", index=0, total=0)
                    self._countdown_wait(wait_min * 60, "الفحص القادم بعد")
                self._log("توقفت المراقبة المستمرة.")
        except AutomationAlreadyRunning as error:
            fatal_error = "يوجد تشغيل آخر للبرنامج؛ لن تبدأ عملية ثانية."
            self._log(f"{fatal_error} ({error})")
        except Exception as error:
            logging.exception("توقف عامل المراقبة بصورة غير متوقعة")
            fatal_error = f"خطأ غير متوقع: {error}"
            self._log(f"{fatal_error}")
            if settings.get("tg_errors"):
                try:
                    send_telegram(settings, f"توقف البرنامج بخطأ: {error}", self._log)
                except Exception:
                    pass
        finally:
            _clear_cycle_progress()
            if _had_own_log:
                self._log = _orig_log
            else:
                self.__dict__.pop("_log", None)
            if run_lock is not None:
                try:
                    run_lock.release()
                except Exception:
                    logging.exception("تعذر تحرير قفل التشغيل")
            try:
                if not settings.get("dry_run"):
                    self.stats["total_uploaded"] += up_total
                    self.stats["total_failed"] += fail_total
            except (KeyError, TypeError, ValueError):
                # stats.json محرَّر يدوياً بقيم نصية كان يُسقط هذا السطر
                # فيفقد حدث "finished" وتبقى الواجهة «قيد التشغيل» للأبد.
                logging.exception("تعذر تحديث الإحصاءات المجمعة")
            try:
                if not settings.get("dry_run"):
                    save_stats(self.stats)
            except Exception:
                logging.exception("تعذر حفظ الإحصاءات")
            try:
                pending_total = len(load_failed_queue())
            except Exception:
                logging.exception("تعذر قراءة عدد العناصر المعلقة")
                pending_total = None
            pending_label = pending_total if pending_total is not None else "غير معروف"
            try:
                self._log(
                    f"انتهى! مرفوع: {up_total}, فشل فعلي: {fail_total}, "
                    f"تعذر اتصال الشبكة: {network_error_total}, أخطاء دورات: {cycle_error_total}, "
                    f"قيد الانتظار/المراجعة: {pending_label}"
                )
            finally:
                # لا شيء بعده قد يمنع إعادة تمكين أزرار الواجهة.
                self._uiq.put(("finished", {
                    "uploaded": up_total, "failed": fail_total, "pending": pending_total,
                    "network_errors": network_error_total, "cycle_errors": cycle_error_total,
                    "fatal": fatal_error, "watch": watch_mode,
                }))

    def _run_cycle(self, ctx, pages, settings, watch_mode):
        """دورة واحدة: سحب الروابط الجديدة + إعادة محاولة الفاشلين + الرفع.

        ctx = {"yt": اتصال يوتيوب, "quota": العداد المشترك للمشروع, "account": اسم الحساب}.
        """
        up_count, fail_count, dry_count = 0, 0, 0
        cycle_started = time.time()
        _set_cycle_progress(phase="scraping", index=0, total=0, started=True)
        ctx["facebook_network_unavailable"] = False
        ctx["facebook_auth_required"] = False
        _maybe_compact_receipts()
        receipts = load_upload_receipts()
        uploaded_ids, rejected_source_ids = _active_uploaded_ids(
            receipts, load_uploaded_ids()
        )
        receipt_source_ids = set(receipts) - rejected_source_ids
        for source_id in receipt_source_ids - uploaded_ids:
            try:
                save_uploaded_id(source_id)
            except (OSError, RuntimeError, ValueError):
                logging.exception("Upload receipt is authoritative; legacy uploaded-id sync failed")
            uploaded_ids.add(source_id)
        seen_ids = load_seen_ids()
        stored_queue = load_failed_queue()
        dry_run = bool(settings.get("dry_run"))
        if dry_run:
            # Dry-run is non-destructive: no interrupted-upload recovery
            # rewrite, no rights-hold release, no age prune. Item
            # statuses are preserved exactly as stored.
            recovered_queue, recovered_count = list(stored_queue), 0
            rights_released_count = 0
        else:
            recovered_queue, recovered_count = recover_interrupted_uploads(stored_queue, uploaded_ids)
            recovered_queue, rights_released_count = release_rights_holds_for_auto_mode(
                recovered_queue, settings
            )
            if recovered_queue != stored_queue:
                save_failed_queue(recovered_queue)
        if recovered_count:
            self._log(f"استُعيدت {recovered_count} محاولة رفع غير مكتملة وعُلّقت للتحقق اليدوي؛ لن تُعاد تلقائياً منعاً للتكرار.")
        if rights_released_count:
            self._log(f"أُعيدت {rights_released_count} مواد محجوبة سابقاً بالحقوق إلى قائمة المعالجة؛ ستُفحص للتكرار قبل الرفع.")
        dropped_uploaded = len({str(it.get("id", "")).strip() for it in stored_queue if str(it.get("id", "")).strip()}) - len(
            {str(it.get("id", "")).strip() for it in recovered_queue if str(it.get("id", "")).strip()}
        )
        if dropped_uploaded > 0:
            self._log(f"تخطّينا {dropped_uploaded} عنصراً من قائمة الإعادة لأنه مسجّل مسبقاً كمرفوع؛ لن يُعاد رفعه.")
        failed_q, held_duplicate_q = split_duplicate_review_queue(
            recovered_queue if dry_run else prune_failed_queue(
                recovered_queue,
                settings.get("failed_max_age_days", FAILED_QUEUE_MAX_AGE_DAYS)),
            settings.get("review_before_upload", False)
        )
        queued_ids = {it["id"] for it in failed_q + held_duplicate_q}
        cycle_started = time.time()
        cookies = cookies_arg(settings)
        ctx["facebook_cookie_fingerprint"] = facebook_cookie_fingerprint(cookies)
        if settings.get("ai_enabled"):
            # فحص رخيص قبل أي تنزيل: مفتاح ميت (401/403) يُعلَّم ويُتخطى
            # للجلسة بدل اكتشافه وسط الدورة بعد إهدار محاولات.
            gemini_keys_health_check(log_cb=self._log)
        if settings.get("cookies_enabled"):
            if not cookies:
                self._log("كوكيز Facebook مفعّلة لكن الملف المحدد غير موجود أو غير قابل للقراءة.")
            else:
                cookie_status = inspect_facebook_cookies(cookies)
                if cookie_status["has_active_session_pair"]:
                    self._log("ملف Facebook يحتوي مبدئياً على c_user وxs؛ صلاحية الجلسة لا تُؤكَّد إلا عند فتح الصفحة.")
                else:
                    self._log("الملف لا يحتوي على زوج جلسة Facebook نشط c_user/xs؛ أعد تصديره من جلسة مسجّلة.")
        else:
            self._log("استخدام كوكيز Facebook معطّل؛ فعّله إذا كانت صفحة المصدر تتطلب تسجيل الدخول.")

        if settings.get("facebook_network_preflight", False) and not _facebook_network_preflight(self._log):
            ctx["facebook_network_unavailable"] = True
            for page in pages:
                self._emit_page_status(page, 0, 0, "تعذر الاتصال بفيسبوك")
            retry_items = [dict(item, retry=True) for item in failed_q]
            failed_q = held_duplicate_q
            self._requeue_unprocessed(failed_q, retry_items)
            save_failed_queue(failed_q)
            self._log("أُجّلت الدورة قبل السحب بسبب الشبكة؛ لم يُنزّل أو يُرفع أي فيديو، وبقيت العناصر معلّقة للمحاولة التالية.")
            record_bridge_cycle_report(ctx, settings, {"up_count": 0, "fail_count": 0, "pending": len(failed_q), "dry_count": 0}, cycle_started)
            return 0, 0

        # ─── 1) سحب الروابط من كل الصفحات (متصفح واحد يُعاد استخدامه) ───
        fresh = []
        scrape_failures = 0
        scrape_network_failures = 0
        network_failures = False
        driver = None
        for page in pages:
            if self._stop.is_set():
                break
            label = page.get("name") or page["url"]
            links = None
            if settings["fast_scrape"]:
                try:
                    links = scrape_links_fast(_safe_normalize_channel_url(page["url"]), page["limit"], self._log, cookies)
                    if links:
                        self._log(f"سحب سريع: {len(links)} رابط من {label}")
                except FacebookNetworkUnavailable as error:
                    scrape_failures += 1
                    scrape_network_failures += 1
                    network_failures = True
                    logging.info("Facebook network unavailable during fast scraping for %s: %s", page["url"], error)
                    self._emit_page_status(page, 0, 0, "تعذر الاتصال بفيسبوك")
                    continue
                except Exception as error:
                    logging.info("السحب السريع فشل لـ %s: %s", page["url"], error)
                    links = None
            if links is None:
                if driver is None:
                    driver = init_driver(settings["headless"], self._log)
                    if driver is not None and cookies:
                        try:
                            load_cookies_to_driver(
                                driver, cookies, self._log,
                                page_load_timeout=_facebook_page_load_timeout(),
                            )
                        except Exception as error:
                            logging.warning("تعذر حقن الكوكيز: %s", error)
                if driver is None:
                    scrape_failures += 1
                    self._emit_page_status(page, 0, 0, "تعذر تشغيل المتصفح")
                    continue
                try:
                    self._log(f"سحب عبر المتصفح: {label}")
                    links = get_reels(driver, _safe_normalize_channel_url(page["url"]), page["scroll"], page["limit"], self._log)
                except FacebookLoginRequired as error:
                    scrape_failures += 1
                    ctx["facebook_auth_required"] = True
                    self._emit_page_status(page, 0, 0, "يلزم تسجيل الدخول إلى Facebook")
                    self._log(f"توقّف سحب المصادر عند {label}: أكمل تسجيل الدخول أو التحقق يدوياً ثم أعد التشغيل. ({error})")
                    break
                except FacebookNetworkUnavailable as error:
                    scrape_failures += 1
                    scrape_network_failures += 1
                    network_failures = True
                    logging.info("Facebook network unavailable for %s: %s", page["url"], error)
                    self._emit_page_status(page, 0, 0, "تعذر الاتصال بفيسبوك")
                    continue
                except WebDriverException as error:
                    logging.warning("تعطل المتصفح، إعادة تشغيله: %s", error)
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    driver = init_driver(settings["headless"], self._log)
                    if driver is None:
                        scrape_failures += 1
                        self._emit_page_status(page, 0, 0, "تعطل المتصفح")
                        continue
                    if cookies:
                        try:
                            load_cookies_to_driver(
                                driver, cookies, self._log,
                                page_load_timeout=_facebook_page_load_timeout(),
                            )
                        except Exception:
                            pass
                    try:
                        links = get_reels(driver, _safe_normalize_channel_url(page["url"]), page["scroll"], page["limit"], self._log)
                    except FacebookLoginRequired as error:
                        scrape_failures += 1
                        ctx["facebook_auth_required"] = True
                        self._emit_page_status(page, 0, 0, "يلزم تسجيل الدخول إلى Facebook")
                        self._log(f"توقّف سحب المصادر عند {label}: أكمل تسجيل الدخول أو التحقق يدوياً ثم أعد التشغيل. ({error})")
                        break
                    except FacebookNetworkUnavailable as retry_error:
                        scrape_failures += 1
                        scrape_network_failures += 1
                        network_failures = True
                        logging.info("Facebook retry network failure for %s: %s", page["url"], retry_error)
                        self._emit_page_status(page, 0, 0, "تعذر الاتصال بفيسبوك")
                        continue
                    except Exception as retry_error:
                        scrape_failures += 1
                        transient_error = is_transient_facebook_error(retry_error)
                        network_failures = network_failures or transient_error
                        scrape_network_failures += int(transient_error)
                        logging.exception("فشل استخراج الروابط بعد إعادة تشغيل المتصفح")
                        self._emit_page_status(page, 0, 0, f"فشل بعد إعادة تشغيل المتصفح: {retry_error}")
                        continue
                except Exception as error:
                    scrape_failures += 1
                    transient_error = is_transient_facebook_error(error)
                    network_failures = network_failures or transient_error
                    scrape_network_failures += int(transient_error)
                    logging.exception("خطأ في استخراج الروابط")
                    self._emit_page_status(page, 0, 0, f"خطأ: {error}")
                    continue
            new_items = filter_new_reels(links or [], uploaded_ids, seen_ids, queued_ids)
            for it in new_items:
                it["page"] = page.get("name", "")
                it["attempts"] = 0
            fresh.extend(new_items)
            queued_ids.update(it["id"] for it in new_items)  # لا تُكرر داخل الدورة نفسها
            if links is None:
                scrape_failures += 1
                page_status = "تعذر استخراج روابط الفيديو"
                self._log(f"تعذر استخراج روابط فيديو من {label}؛ تحقق من رابط الصفحة أو تسجيل الدخول/الكوكيز.")
            elif not links:
                scrape_failures += 1
                page_status = "لم تُرجع الصفحة روابط فيديو؛ يلزم التحقق"
                self._log(f"لم تُرجع صفحة {label} أي روابط فيديو؛ سُجّلت الدورة كمشكلة سحب بدلاً من نجاح زائف.")
            elif not new_items:
                page_status = "لا توجد روابط جديدة"
                self._log(f"عُثر على {len(links)} رابطاً في {label}، لكن لا يوجد عنصر جديد غير مرفوع أو معلّق.")
            else:
                page_status = "تم الفحص"
            self._emit_page_status(page, len(links or []), len(new_items), page_status)
        if ctx.get("facebook_auth_required"):
            self._safe_quit_driver(driver)
            driver = None
            pending = [dict(item, retry=True) for item in failed_q] + fresh
            failed_q = held_duplicate_q
            self._requeue_unprocessed(failed_q, pending)
            save_failed_queue(failed_q)
            ctx["facebook_network_unavailable"] = False
            self._log("أُوقفت الدورة قبل أي تنزيل أو رفع بسبب جلسة Facebook؛ حُفظت العناصر المكتشفة لإكمالها بعد تحديث الجلسة.")
            self._safe_quit_driver(driver)
            record_bridge_cycle_report(ctx, settings, {"up_count": up_count, "fail_count": fail_count + max(1, scrape_failures), "pending": len(failed_q), "dry_count": dry_count}, cycle_started)
            return up_count, fail_count + max(1, scrape_failures)
        if scrape_failures:
            fail_count += max(0, scrape_failures - scrape_network_failures)
            ctx["facebook_network_unavailable"] = network_failures
            self._log(f"تعذر فحص {scrape_failures} صفحة مصدر؛ اعتُبرت هذه الدورة متعثرة بدلاً من تسجيلها كنجاح فارغ.")

        # ─── 2) قائمة المعالجة: الفاشلون أولاً ثم الجدد ───
        history_pages = self._history_page_index()
        for stale in failed_q:
            if not str(stale.get("page") or "").strip() and not str(stale.get("title_hint") or "").strip():
                known_page = history_pages.get(str(stale.get("id") or "").strip(), "")
                if known_page:
                    stale["page"] = known_page
        # علامات "_shorts" ليست روابط Facebook؛ تمريرها إلى قائمة العمل كان
        # سيجعل العامل يحاول تنزيلها كفيديو جديد. تُبقى للمطابقة اليدوية فقط.
        process_list = [dict(it, retry=True) for it in failed_q if not is_shorts_marker(it)] + fresh
        # Shorts intent markers are not processable, but they must stay
        # threaded through failed_q for the whole cycle; dropping them
        # here meant the first/final queue save erased them from disk.
        failed_q = held_duplicate_q + [
            dict(it) for it in failed_q if is_shorts_marker(it)]
        if settings.get("shorts_first", True):
            ordered = sort_shorts_first(process_list)
            if ordered != process_list:
                self._log("ترتيب القصيرة أولاً: العناصر ذات المدة المعروفة الأقصر تُعالج قبل الطويلة والمجهولة.")
            process_list = ordered
        # C1: failed_q is the authoritative on-disk queue for the whole
        # cycle. Every item to be processed is merged into it NOW and
        # saved, so any mid-cycle save (failure, hold, upload intent,
        # confirmation, shorts marker) includes the unprocessed
        # remainder. An item leaves failed_q only on a terminal outcome
        # (confirmed upload, seen-skip); holds/failures update it in
        # place. Previously process_list lived only in memory and the
        # first mid-cycle save erased the remainder from disk.
        for _pending in process_list:
            _entry = {k: v for k, v in _pending.items() if k != "retry"}
            if not str(_entry.get("last_error") or "").strip():
                _entry["last_error"] = "مؤجل"
            _entry["failed_at"] = _entry.get("failed_at") or time.time()
            failed_q = upsert_queue_item(failed_q, _entry)
        if process_list:
            save_failed_queue(failed_q)
        if settings.get("dry_run"):
            dry_limit = dry_run_limit_from_settings(settings)
            if dry_limit and len(process_list) > dry_limit:
                deferred = process_list[dry_limit:]
                process_list = process_list[:dry_limit]
                self._requeue_unprocessed(failed_q, deferred)
                save_failed_queue(failed_q)
                self._log(
                    f"محاكاة محدودة: تُعالج أول {dry_limit} عنصر فقط "
                    f"(حد SETTINGS.DRY_RUN_LIMIT) وأُجّل {len(deferred)} "
                    "عنصراً للدورة القادمة؛ المحاكاة للاختبار السريع لا "
                    "لمعالجة القائمة كلها.")
        total = len(process_list)
        if total == 0:
            if held_duplicate_q:
                self._log(f"{len(held_duplicate_q)} عنصر ينتظر تفعيل المراجعة اليدوية؛ لم يُرفع ولم يُحذف من السجل.")
            else:
                self._log("لا توجد فيديوهات جديدة — في انتظار الدورة القادمة.")
            save_failed_queue(failed_q)
            self._safe_quit_driver(driver)
            record_bridge_cycle_report(ctx, settings, {"up_count": up_count, "fail_count": fail_count, "pending": len(failed_q), "dry_count": dry_count}, cycle_started)
            return up_count, fail_count
        self._log(f"هذه الدورة: {total} فيديو للمعالجة ({len(fresh)} جديد + {total - len(fresh)} إعادة محاولة)")
        gate_mode = str(settings.get("rights_gate_mode", "strict")).strip() or "strict"
        if gate_mode == "operator_confirmed":
            self._log("بوابة الحقوق: إقرار المشغل مفعّل — الرفع الآلي مستمر.")
        else:
            self._log("بوابة الحقوق: strict — لا يُستخدم إقرار عام؛ يلزم سجل حقوق صالح خاص بهذا الفيديو أو استكمال المراجعة اليدوية قبل رفعه.")

        channel_videos = []
        channel_index_warning = ""
        if settings.get("dedupe_content", True):
            try:
                channel_videos = fetch_channel_video_index(
                    ctx["yt"], ctx.get("account", ""), log_cb=self._log
                )
                if any(video.get("_stale_index") for video in channel_videos):
                    channel_index_warning = "تعذر تحديث سجل القناة؛ استُخدمت نسخة قديمة وقد تفوتها فيديوهات أحدث."
            except Exception as error:
                if _is_definitive_youtube_auth_failure(error):
                    # Trip the same breaker as an upload auth failure:
                    # watch mode stops for re-auth instead of looping
                    # on the unverified-index pause with no diagnosis.
                    ctx["youtube_auth_required"] = True
                    self._log("فشل تفويض YouTube (401/403) أثناء فحص سجل القناة — أُوقفت الدورة؛ أُعيدت العناصر دون احتساب محاولات. جدّد تسجيل الدخول ثم أعد التشغيل.")
                    self._requeue_unprocessed(failed_q, process_list)
                    save_failed_queue(failed_q)
                    self._safe_quit_driver(driver)
                    record_bridge_cycle_report(ctx, settings, {"up_count": up_count, "fail_count": fail_count + 1, "pending": len(failed_q), "dry_count": dry_count}, cycle_started)
                    return up_count, fail_count + 1
                logging.warning("تعذر فحص سجل فيديوهات القناة: %s", error)
                channel_index_warning = "تعذر التحقق من سجل القناة عبر YouTube Data API."
                self._log("تعذر فحص سجل القناة.")

        if should_pause_for_unverified_channel(
            settings.get("dedupe_content", True),
            settings.get("review_before_upload", False),
            not channel_index_warning,
        ):
            self._log("أُوقفت الدفعة الآلية: لم أستطع التحقق من سجل القناة؛ أُعيدت العناصر إلى قائمة الانتظار منعاً لرفع مكرر غير مفحوص.")
            self._requeue_unprocessed(failed_q, process_list)
            save_failed_queue(failed_q)
            self._safe_quit_driver(driver)
            record_bridge_cycle_report(ctx, settings, {"up_count": up_count, "fail_count": fail_count + 1, "pending": len(failed_q), "dry_count": dry_count}, cycle_started)
            return up_count, fail_count + 1

        _set_cycle_progress(phase="processing", index=0, total=total)
        for index, item in enumerate(process_list, start=1):
            video_data = None
            branded_path = None
            upload_receipt_recorded = False
            try:
                _set_cycle_progress(phase="processing", index=index, total=total)
                if self._stop.is_set():
                    self._requeue_unprocessed(failed_q, process_list[index - 1:])
                    break
                if disk_free_gb() < settings["min_disk_gb"]:
                    self._log(f"مساحة القرص أقل من {settings['min_disk_gb']}GB — أُوقفت الدورة حمايةً للنظام.")
                    self._requeue_unprocessed(failed_q, process_list[index - 1:])
                    break

                self._uiq.put(("progress", int(((index - 1) / total) * 100)))
                tag = "إعادة" if item.get("retry") else ""
                self._log(f"{tag} [{index}/{total}] {item['url']}")

                video_data = None
                preserve_facebook_title = bool(settings.get("preserve_facebook_title", True))
                try:
                    video_data = download_video(
                        item["url"], item.get("page", ""), self._log,
                        MAX_RETRIES,
                        False if preserve_facebook_title else settings["remove_tags"],
                        cookies,
                        self._stop,
                        False if preserve_facebook_title else settings.get("omit_source_page_name", True),
                        output_dir=settings.get("video_directory", VIDEO_DIRECTORY),
                        title_hint=item.get("title_hint", ""),
                        page_title_fetcher=(
                            (lambda u: self._rescue_title_via_driver(driver, u))
                            if driver is not None else None
                        ),
                        preserve_facebook_title=preserve_facebook_title,
                    )
                except StopRequested:
                    self._log("أُوقف التنزيل الجاري بناءً على طلب المستخدم.")
                    self._requeue_unprocessed(failed_q, process_list[index - 1:])
                    save_failed_queue(failed_q)
                    break
                except PipelineFailure as failure:
                    self._log(str(failure))
                    # Download-stage failures are Facebook-side: a yt-dlp
                    # "HTTP Error 401: Unauthorized" must count as a
                    # download attempt below, never as dead YouTube
                    # credentials. Only an explicit YouTube auth code
                    # trips that breaker here.
                    if failure.code == "facebook_auth_required":
                        ctx["facebook_auth_required"] = True
                        self._requeue_unprocessed(failed_q, process_list[index - 1:])
                        save_failed_queue(failed_q)
                        break
                    if _is_auth_failure(failure):
                        ctx["youtube_auth_required"] = True
                        fail_count += 1
                        self._requeue_unprocessed(
                            failed_q, process_list[index - 1:])
                        save_failed_queue(failed_q)
                        self._log("فشل تفويض — أُوقفت الدورة؛ أُعيدت العناصر دون احتساب محاولات.")
                        break
                    fail_count += 1
                    self._handle_failure(
                        failed_q, seen_ids, item, failure.code, settings,
                        failure_details=failure,
                    )
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "status": failure.code,
                        "error": str(failure), "failure_stage": failure.stage,
                        "failure_cause": failure.cause, "next_action": failure.action,
                    })
                    continue
                if not video_data:
                    failure = PipelineFailure(
                        "تنزيل الفيديو", "download_missing_output",
                        "لم يُرجع yt-dlp ملفاً صالحاً.",
                        "تحقق من رابط Facebook والجلسة والاتصال ثم أعد المحاولة.",
                        retryable=True,
                    )
                    self._log(str(failure))
                    fail_count += 1
                    self._handle_failure(
                        failed_q, seen_ids, item, failure.code, settings,
                        failure_details=failure,
                    )
                    continue
                if not dry_run:
                    self.stats["total_downloaded"] = self.stats.get("total_downloaded", 0) + 1
                if _known_duration(video_data) is not None:
                    item["duration"] = _known_duration(video_data)

                _ok_media, _media_info = validate_media(
                    video_data["file"], expected_duration=video_data.get("duration")
                )
                if not _ok_media:
                    failure = PipelineFailure(
                        "فحص سلامة الفيديو",
                        str(_media_info.get("error", "invalid_media")),
                        str(_media_info.get("cause", "تعذر إثبات سلامة الملف.")),
                        str(_media_info.get("action", "أعد التنزيل ثم أعد الفحص.")),
                        retryable=True,
                    )
                    self._log(str(failure))
                    self._cleanup_file(video_data)
                    fail_count += 1
                    self._handle_failure(
                        failed_q, seen_ids, item, failure.code, settings,
                        failure_details=failure,
                    )
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "status": failure.code,
                        "error": str(failure), "failure_stage": failure.stage,
                        "failure_cause": failure.cause, "next_action": failure.action,
                    })
                    continue

                title_missing = bool(video_data.get("title_generic")) or is_generic_title(
                    video_data.get("title", "")
                )
                if preserve_facebook_title and title_missing:
                    video_data["title"] = ""
                    video_data["title_generic"] = True
                    video_data["title_missing"] = True
                    message = (
                        "Facebook لم يوفر عنواناً واضحاً؛ لن أرفع عنواناً مُختلقاً أو مُعاد الصياغة. "
                        "أدخل عنواناً يدوياً في المراجعة أو حسّن استخراج عنوان المصدر."
                    )
                    if not settings.get("review_before_upload", False):
                        self._log(message + " أُعيد العنصر إلى قائمة الانتظار.")
                        self._cleanup_file(video_data)
                        item["upload_title"] = ""
                        self._handle_failure(failed_q, seen_ids, item,
                                             "facebook_title_missing", settings)
                        append_history({
                            "source_id": item["id"], "url": item["url"],
                            "page": item.get("page", ""), "title": "",
                            "status": "facebook_title_missing", "error": message,
                        })
                        fail_count += 1
                        continue
                    self._log(message + " أدخل عنواناً بنفسك في نافذة المراجعة.")

                media_hash = ""
                if settings.get("dedupe_content", True):
                    try:
                        media_hash = file_sha256(video_data["file"])
                        video_data["source_sha256"] = media_hash
                    except OSError as error:
                        logging.warning("تعذر حساب بصمة المقطع %s: %s", video_data.get("file"), error)
                    if media_hash and is_known_media_hash(media_hash):
                        self._log("هذا ملف مطابق تماماً لفيديو سبق رفعه؛ أُلغي الرفع.")
                        self._cleanup_file(video_data)
                        if not dry_run:
                            save_seen_id(item["id"]); seen_ids.add(item["id"])
                            failed_q = remove_queue_item(failed_q, item["id"])
                            save_failed_queue(failed_q)
                        append_history({"source_id": item["id"], "url": item["url"],
                                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                                        "status": "skipped", "error": "تطابق SHA-256 مع فيديو مرفوع سابقاً"})
                        continue
                    try:
                        frame_fingerprint = extract_video_fingerprint(
                            video_data["file"], video_data.get("duration")
                        )
                        video_data["frame_fingerprint"] = frame_fingerprint
                        frame_matches = find_video_fingerprint_matches(
                            frame_fingerprint, load_state().get("video_frame_fingerprints", [])
                        )
                        if frame_matches:
                            self._log("عُثر على تشابه بصري مع فيديو رفعه هذا المشروع سابقاً؛ ستُطلب مراجعة بشرية.")
                            video_data["visual_duplicate_matches"] = frame_matches
                    except Exception as error:
                        logging.warning("تعذر استخراج بصمة الإطارات: %s", error)
                        video_data["frame_fingerprint"] = None

                # ─── فلتر المدة ───
                ok_dur, why = duration_ok(video_data.get("duration", 0),
                                          settings["min_duration"], settings["max_duration"])
                if not ok_dur:
                    self._log(f"تخطي ({why}): {video_data['title'][:40]}")
                    self._cleanup_file(video_data)
                    if not dry_run:
                        save_seen_id(item["id"]); seen_ids.add(item["id"])
                        failed_q = remove_queue_item(failed_q, item["id"])
                        save_failed_queue(failed_q)
                    append_history({"source_id": item["id"], "url": item["url"],
                                    "page": item.get("page", ""), "status": "skipped",
                                    "error": f"فلتر المدة: {why}"})
                    continue

                # ─── مقارنة الملف والعنوان بتاريخ القناة ───
                duplicate_matches = list(video_data.get("visual_duplicate_matches", []))
                if settings.get("dedupe_content", True):
                    if is_duplicate_content(video_data.get("title", "")):
                        duplicate_matches.append({
                            "video_id": "", "title": "عنوان مشابه رُفع سابقاً بواسطة هذا المشروع",
                            "published_at": "", "duration": None, "similarity": 1.0,
                            "duration_delta": None,
                        })
                    duplicate_matches.extend(find_channel_title_matches(
                        video_data.get("title", ""), video_data.get("duration"), channel_videos
                    ))
                    unique_matches = {}
                    for match in duplicate_matches:
                        key = match.get("video_id") or match.get("title", "")
                        unique_matches[key] = match
                    duplicate_matches = list(unique_matches.values())
                    if duplicate_matches:
                        if settings.get("review_before_upload", False):
                            video_data["duplicate_matches"] = duplicate_matches
                            self._log(f"عُثر على {len(duplicate_matches)} عنوان مشابه في القناة؛ راجعه قبل الرفع.")
                        else:
                            self._log(f"احتمال تكرار العنوان ({video_data['title'][:40]}). حُفظ للمراجعة اليدوية؛ لم يُرفع ولم يُسجّل كمكتمل.")
                            self._cleanup_file(video_data)
                            self._policy_hold(
                                failed_q, item,
                                "duplicate_review_required", settings)
                            append_history({"source_id": item["id"], "url": item["url"],
                                            "page": item.get("page", ""), "title": video_data["title"],
                                            "status": "duplicate_review_required",
                                            "duplicate_video_ids": [match.get("video_id") for match in duplicate_matches if match.get("video_id")],
                                            "error": "عنوان مشابه؛ ينتظر مراجعة بشرية"})
                            continue

                rights_manifest_path = settings.get("rights_manifest_file") or RIGHTS_MANIFEST_FILE
                rights_manifest_warning = ""
                try:
                    rights_record = get_rights_record(item["id"], rights_manifest_path)
                except Exception as error:
                    logging.warning("تعذر قراءة سجل الحقوق: %s", error)
                    rights_record = None
                    rights_manifest_warning = "تعذر قراءة rights_manifest.json؛ أصلح الملف قبل الرفع."

                rights_errors = []
                transformations = []
                if settings.get("logo_enabled"):
                    transformations.append("إضافة شعار القناة على الفيديو")
                if settings.get("shorts_cut_enabled"):
                    transformations.append("إعادة قص المشاهد وتنسيقها")
                if settings.get("auto_shorts"):
                    transformations.append("توليد نسخة عمودية مقصوصة")
                if settings.get("ai_enabled"):
                    transformations.append("إعادة صياغة العنوان والوصف تحريرياً بالذكاء الاصطناعي")
                operator_gate = str(settings.get("rights_gate_mode", "strict")).strip() == "operator_confirmed"
                if operator_gate and not rights_manifest_warning \
                        and rights_record_errors(rights_record, bool(duplicate_matches)):
                    if duplicate_matches:
                        self._log("الإقرار العام في الإعدادات لا يحسم تشابه هذا الفيديو؛ يلزم توثيق الفرق لكل فيديو في نافذة المراجعة.")
                    else:
                        try:
                            operator_record = build_operator_rights_record(
                                item.get("url", ""),
                                transformations,
                                basis=str(settings.get("rights_operator_basis", "owned")).strip(),
                                statement=str(settings.get("rights_operator_statement", "")).strip(),
                                evidence_reference=str(settings.get("rights_operator_evidence", "")).strip(),
                            )
                        except ValueError as error:
                            self._log(f"إقرار المشغل غير مكتمل: {error}؛ سيُوقف الرفع حتى تصحيحه.")
                        else:
                            operator_errors = rights_record_errors(operator_record, False)
                            if operator_errors:
                                self._log("إقرار المشغل غير مكتمل: " + "؛ ".join(operator_errors) + "؛ سيُوقف الرفع حتى تصحيحه.")
                            else:
                                if dry_run:
                                    rights_record = operator_record
                                else:
                                    try:
                                        save_rights_record(item["id"], operator_record, rights_manifest_path)
                                    except Exception as error:
                                        logging.warning("تعذر حفظ سجل الحقوق الآلي: %s", error)
                                    else:
                                        rights_record = operator_record
                                        self._log("يُرفع آلياً بناءً على إقرار المشغل المحفوظ في config.ini (RIGHTS_GATE_MODE=operator_confirmed).")
                elif rights_record is None and not rights_manifest_warning and not duplicate_matches \
                        and settings.get("rights_auto_draft", True):
                    auto_record = build_auto_rights_record(item.get("url", ""), transformations)
                    if auto_record is not None and not dry_run:
                        try:
                            save_rights_record(item["id"], auto_record, rights_manifest_path)
                        except Exception as error:
                            logging.warning("تعذر حفظ مسودة الحقوق الآلية: %s", error)
                        else:
                            rights_record = auto_record
                            self._log("حُفظت مسودة توثيق غير معتمدة؛ لا تثبت الملكية أو الإذن.")

                if not settings.get("review_before_upload", False):
                    rights_errors = rights_record_errors(rights_record, bool(duplicate_matches))
                    if rights_manifest_warning or rights_errors:
                        reason = rights_manifest_warning or " | ".join(rights_errors)
                        gate_mode = str(settings.get("rights_gate_mode", "strict")).strip() or "strict"
                        self._log(f"أُوقف الرفع الآلي (بوابة الحقوق: {gate_mode}): {reason}.")
                        if gate_mode == "operator_confirmed":
                            self._log("الإقرار غير مكتمل: عبّئ «إقرار المشغل» في قسم حقوق النشر (لا يقل عن 25 حرفاً)، ثم احفظ الإعدادات وأعد التشغيل.")
                        self._cleanup_file(video_data)
                        self._policy_hold(
                            failed_q, item, "rights_review_required", settings)
                        append_history({"source_id": item["id"], "url": item["url"],
                                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                                        "status": "rights_review_required", "error": reason})
                        continue

                if settings.get("ai_enabled") and settings.get("local_transcription_enabled"):
                    try:
                        transcript = transcribe_video_file(
                            video_data.get("file", ""),
                            settings.get("transcription_model", "base"),
                            self._log,
                            self._stop,
                            device=settings.get("transcription_device", "auto"),
                        )
                        if transcript:
                            video_data["transcript"] = transcript
                    except TranscriptionCancelled:
                        self._log("أُوقف التفريغ المحلي بناءً على طلب المستخدم؛ حُفظ المقطع لإكماله لاحقاً.")
                        self._cleanup_file(video_data)
                        self._requeue_unprocessed(failed_q, process_list[index - 1:])
                        save_failed_queue(failed_q)
                        break
                    except LocalTranscriptionError as error:
                        self._log(f"تعذر التفريغ المحلي؛ أتابع بالمعلومات المتاحة: {error}")
                elif settings.get("local_transcription_enabled"):
                    self._log("التفريغ المحلي يحتاج تفعيل تحسين Gemini AI؛ لم يُعالج الصوت.")

                # ─── تحسين الذكاء الاصطناعي (Gemini) قبل القواعد ───
                configured_tags = settings.get("tags") or []
                eff_tags = [configured_tags] if isinstance(configured_tags, str) else list(configured_tags)
                # العنوان الأصلي من فيسبوك يُنقل كما هو (بعد التنظيف) ولا يعيد Gemini
                # صياغته؛ الذكاء الاصطناعي يحسّن الوصف والوسوم فقط بطلب صريح من المشغل.
                ai_meta = None
                if settings.get("ai_enabled"):
                    try:
                        ai_meta = self._ai_metadata(item, video_data, settings)
                    except Exception:
                        logging.exception("تعذر توليد بيانات AI؛ تستمر الدورة بنص المصدر")
                        ai_meta = None
                    if ai_meta:
                        if ai_meta.get("description"):
                            video_data["desc"] = ai_meta["description"]
                        for t in ai_meta.get("tags", []):
                            if t not in eff_tags:
                                eff_tags.append(t)
                eff_tags = normalize_youtube_tags(eff_tags, self._log)

                # ─── تحسين العنوان وبناء الوصف ───
                if settings["title_optimize"] and not preserve_facebook_title:
                    # عنوان النموذج يُستخدم فقط عندما أوقف المشغّل حماية عنوان
                    # المصدر صراحةً؛ وكان يُولَّد ثم يُهمل تماماً قبل ذلك.
                    ai_title = normalize_generated_title(
                        str((ai_meta or {}).get("title") or "")
                    )
                    if ai_title and not is_generic_title(ai_title):
                        video_data["title"] = ai_title
                    else:
                        video_data["title"] = optimize_title(
                            video_data["title"], item.get("page", ""),
                            duration=video_data.get("duration", 0),
                            prefix=settings["title_prefix"], suffix=settings["title_suffix"],
                            auto_shorts=settings["auto_shorts"],
                            remove_hashtags=settings["remove_tags"])
                source_names = list(video_data.get("source_names") or [])
                if item.get("page"):
                    source_names.insert(0, item["page"])
                video_data["title"] = _prepare_facebook_title(
                    video_data.get("title", ""),
                    source_names,
                    settings["remove_tags"],
                    settings.get("omit_source_page_name", True),
                    preserve_facebook_title,
                )
                video_data["preserve_facebook_title"] = preserve_facebook_title
                if is_generic_title(video_data["title"]):
                    # اسم صفحة فقط -> مسار التنظيف ينتج «مقطع فيديو»؛ رفعها يعني
                    # فيديو بلا عنوان حقيقي على YouTube.
                    placeholder_message = (
                        "عنوان المصدر بعد التنظيف عام أو اسم صفحة فقط؛ لن يُرفع عنوان بديل "
                        "مثل «مقطع فيديو»."
                    )
                    if not settings.get("review_before_upload", False):
                        self._log(placeholder_message + " أُعيد العنصر لتراجع عنوانه يدوياً.")
                        self._cleanup_file(video_data)
                        item["upload_title"] = ""
                        self._handle_failure(failed_q, seen_ids, item,
                                             "facebook_title_missing", settings)
                        append_history({
                            "source_id": item["id"], "url": item["url"],
                            "page": item.get("page", ""), "title": "",
                            "status": "facebook_title_missing", "error": placeholder_message,
                        })
                        fail_count += 1
                        continue
                    self._log(placeholder_message + " أدخل عنواناً واضحاً في نافذة المراجعة.")
                    video_data["title"] = ""
                    video_data["title_missing"] = True
                self._log(f"العنوان النهائي: {video_data['title'][:60]}")
                source_page = video_data.get("source_page") or item.get("page", "")
                source_url = video_data.get("source_url") or item.get("url", "")
                video_data["desc"] = ensure_source_attribution(
                    video_data.get("desc", ""), source_page, source_url
                )
                video_data["desc"] = build_description(
                    video_data["desc"], settings["extra_description"],
                    video_data["title"], eff_tags,
                    auto_hashtags=settings["auto_hashtags"],
                    credit_line=settings["credit_line"])

                # ─── تركيب الشعار ───
                branded_path = None
                if settings["logo_enabled"]:
                    branded_path = apply_logo_overlay(
                        video_data["file"], settings["logo_path"],
                        position_name=settings["logo_position"],
                        scale_pct=settings["logo_scale"],
                        opacity=settings["logo_opacity"],
                        cover_old=settings["logo_cover_old"],
                        plate=settings.get("logo_plate", True),
                        landscape_cover_width_pct=settings["logo_cover_width"],
                        secondary_enabled=settings.get("logo_secondary_enabled", False),
                        secondary_cover_old=settings.get("logo_secondary_cover_old", True),
                        log_cb=self._log,
                        hw_encode=settings.get("logo_hw_encode", True))
                    if branded_path:
                        video_data["original_file"] = video_data["file"]
                        video_data["file"] = branded_path
                    else:
                        self._log("تعذر تجهيز بطاقة الشعار؛ أُجّل المقطع ولن يُرفع بلا شعار.")
                        fail_count += 1
                        self._cleanup_file(video_data)
                        self._handle_failure(failed_q, seen_ids, item,
                                             "تعذر تركيب بطاقة الشعار", settings)
                        self._requeue_unprocessed(failed_q, process_list[index:])
                        break

                # ─── تنظيف المقطع: faststart + إزالة البيانات الوصفية المسرّبة (v4.9) ───
                cleaned = finalize_video(video_data["file"], self._log)
                if cleaned and cleaned != video_data["file"]:
                    video_data["original_file"] = video_data.get("original_file") or video_data["file"]
                    video_data["file"] = cleaned

                # ─── حصة الرفع مشتركة بين كل الحسابات المرتبطة بمشروع API ───
                if not settings.get("dry_run") and not ctx["quota"].can_afford():
                    if watch_mode:
                        if not self._wait_for_quota_reset(ctx["quota"]):
                            # طُلب الإيقاف أثناء انتظار التصفير: لا مراجعة محتوى
                            # (قد تستغرق ساعة ونصف) ولا رفع؛ أعد العنصر وباقي
                            # القائمة ثم اخرج من الدورة.
                            self._cleanup_file(video_data, branded_path)
                            self._requeue_unprocessed(failed_q, process_list[index - 1:])
                            break
                    else:
                        self._log("اكتمل حد الرفع اليومي — أُوقف التشغيل اليدوي. فعّل المراقبة للاستئناف بعد إعادة الضبط.")
                        self._cleanup_file(video_data, branded_path)
                        self._requeue_unprocessed(failed_q, process_list[index - 1:])
                        break

                if settings.get("content_review_enabled"):
                    review_report, review_status = run_policy_review(
                        video_data, eff_tags, settings, self._log
                    )
                    if isinstance(review_report, dict):
                        video_data["content_safety_review"] = review_report
                    else:
                        video_data.pop("content_safety_review", None)
                    dry_run_review = settings.get("dry_run") and review_status == "dry_run_skipped"
                    review_passed = review_status == "clear" and isinstance(review_report, dict)
                    if not review_passed and not dry_run_review:
                        fail_count += 1
                        self._cleanup_file(video_data, branded_path)
                        self._policy_hold(
                            failed_q, item,
                            "content_safety_review_required", settings)
                        append_history({
                            "source_id": item["id"], "url": item["url"],
                            "page": item.get("page", ""), "title": video_data.get("title", ""),
                            "status": "content_safety_review_required",
                            "content_review_status": review_status,
                            "error": "لم يكتمل فحص سياسة المحتوى أو لم يجتز المراجعة.",
                        })
                        self._log("لم يُرفع الفيديو؛ أصلح سبب إيقاف بوابة الأمان ثم أعد فحصه.")
                        continue

                thumbnail_base_path = None
                thumbnail_path = None
                review_before_upload = bool(settings.get("review_before_upload", False))
                if settings.get("thumbnail_enabled", True):
                    if review_before_upload:
                        thumbnail_base_path, thumbnail_path = create_thumbnail_preview(
                            video_data["file"], video_data["title"], log_cb=self._log)
                    else:
                        thumbnail_path = generate_thumbnail(
                            video_data["file"], video_data["title"], log_cb=self._log)

                def cleanup_review_thumbnail():
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)

                item_privacy = settings.get("privacy", "private")
                publication_approved = False
                if review_before_upload:
                    suggested_title = str(video_data.get("title") or "")
                    if not suggested_title or video_data.get("title_missing"):
                        # تلميح بطاقة فيسبوك غالباً عنوان حقيقي؛ عرضه أفضل من
                        # حقل فارغ، مع رفض البدائل العامة.
                        hint = str(item.get("title_hint") or "").strip()
                        if hint:
                            candidate = _prepare_facebook_title(
                                hint, source_names, settings["remove_tags"],
                                settings.get("omit_source_page_name", True),
                                preserve_facebook_title,
                            )
                            if candidate and not is_generic_title(candidate):
                                suggested_title = candidate
                    review_payload = {
                        "title": suggested_title,
                        "description": video_data.get("desc", ""),
                        "title_missing": bool(video_data.get("title_missing")),
                        "privacy": item_privacy,
                        "duration": video_data.get("duration", 0),
                        "page": item.get("page", ""),
                        "scheduled": bool(settings.get("schedule_enabled")),
                        "thumbnail_path": thumbnail_path,
                        "thumbnail_base_path": thumbnail_base_path,
                        "tags": list(eff_tags),
                        "duplicate_matches": video_data.get("duplicate_matches", []),
                        "channel_index_warning": channel_index_warning,
                        "rights_record": rights_record,
                        "rights_manifest_warning": rights_manifest_warning,
                        "source_url": item.get("url", ""),
                        "content_review_enabled": bool(settings.get("content_review_enabled")),
                        "dry_run": bool(settings.get("dry_run")),
                        "content_safety_review": video_data.get("content_safety_review"),
                    }
                    try:
                        decision = wait_for_review_decision(self._uiq, self._stop, review_payload)
                    except Exception:
                        cleanup_review_thumbnail()
                        raise

                    action = decision.get("action")
                    if action == "approve":
                        # ما يكتبه المشغّل ويوافق عليه هو العنوان النهائي. تمريره
                        # مرة أخرى على مسار التحسين كان يحذف اسم الصفحة/كلمات
                        # الحشو من عنوان مقصود، وقد يعيده إلى «مقطع فيديو».
                        video_data["title"] = str(decision.get("title", "")).strip()
                        # لا نعيد تنظيف العنوان بعد أن وافق عليه المشغّل. يرفض
                        # upload_video المحارف غير الصالحة بدلاً من تغيير العنوان بصمت.
                        video_data["preserve_facebook_title"] = True
                        video_data["title_missing"] = False
                        video_data["desc"] = ensure_source_attribution(
                            decision["description"], source_page, source_url
                        )
                        item_privacy = (
                            "private" if settings.get("schedule_enabled")
                            else decision.get("privacy", item_privacy)
                        )
                        if "thumbnail_path" in decision:
                            thumbnail_path = decision["thumbnail_path"]
                        approved_rights = decision.get("rights_record") or rights_record
                        rights_errors = rights_record_errors(approved_rights, bool(duplicate_matches))
                        if rights_errors:
                            cleanup_review_thumbnail()
                            self._cleanup_file(video_data, branded_path)
                            self._policy_hold(
                                failed_q, item, "rights_review_required", settings)
                            append_history({"source_id": item["id"], "url": item["url"],
                                            "page": item.get("page", ""), "title": video_data.get("title", ""),
                                            "status": "rights_review_required", "error": " | ".join(rights_errors)})
                            self._log("لم يُرفع الفيديو: بيانات الحقوق أو الإضافة الأصلية غير مكتملة.")
                            continue
                        try:
                            if not dry_run:
                                save_rights_record(item["id"], approved_rights, rights_manifest_path)
                        except Exception as error:
                            logging.exception("تعذر حفظ سجل الحقوق قبل الرفع")
                            cleanup_review_thumbnail()
                            self._cleanup_file(video_data, branded_path)
                            self._requeue_unprocessed(failed_q, process_list[index - 1:])
                            self._log(f"لم يُرفع الفيديو لأن سجل الحقوق لم يُحفظ بأمان: {error}")
                            break
                        rights_record = approved_rights
                        self._log("تمت مراجعة الفيديو وحقوقه وحفظ سجل الحقوق قبل الرفع.")
                        if settings.get("content_review_enabled") and not settings.get("dry_run"):
                            final_caption = build_review_caption(video_data.get("desc", ""), eff_tags)
                            review_passed, review_status = validate_content_review(
                                video_data.get("content_safety_review"),
                                video_data.get("file", ""),
                                video_data.get("title", ""),
                                final_caption,
                            )
                            if not review_passed:
                                review_report, review_status = run_policy_review(
                                    video_data, eff_tags, settings, self._log
                                )
                                if isinstance(review_report, dict):
                                    video_data["content_safety_review"] = review_report
                                else:
                                    video_data.pop("content_safety_review", None)
                                review_passed = review_status == "clear" and isinstance(review_report, dict)
                            if not review_passed:
                                cleanup_review_thumbnail()
                                self._cleanup_file(video_data, branded_path)
                                fail_count += 1
                                self._policy_hold(
                                    failed_q, item, "content_safety_review_required", settings)
                                append_history({
                                    "source_id": item["id"], "url": item["url"],
                                    "page": item.get("page", ""), "title": video_data.get("title", ""),
                                    "status": "content_safety_review_required",
                                    "content_review_status": review_status,
                                    "error": "لم يجتز العنوان أو الوصف النهائي مراجعة سياسة المحتوى.",
                                })
                                self._log("أُوقف الرفع بعد تعديل البيانات؛ يلزم تقرير جديد مطابق للمحتوى النهائي.")
                                continue
                        publication_approved = True
                    elif action == "skip":
                        cleanup_review_thumbnail()
                        self._cleanup_file(video_data, branded_path)
                        if not dry_run:
                            save_seen_id(item["id"])
                            seen_ids.add(item["id"])
                            failed_q = remove_queue_item(failed_q, item["id"])
                            save_failed_queue(failed_q)
                        append_history({"source_id": item["id"], "url": item["url"],
                                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                                        "status": "skipped_manual", "error": "تخطّاه المستخدم في المراجعة"})
                        self._log("تخطّى المستخدم هذا الفيديو؛ لن يُرفع ولن يُعاد في الدورة التالية.")
                        self._uiq.put(("progress", int((index / total) * 100)))
                        continue
                    else:
                        cleanup_review_thumbnail()
                        self._cleanup_file(video_data, branded_path)
                        self._requeue_unprocessed(failed_q, process_list[index - 1:])
                        self._log("أُوقف الرفع قبل النشر؛ أُعيد العنصر إلى قائمة الانتظار.")
                        break

                publish_at = None
                if settings["schedule_enabled"]:
                    # Peek only: dry-runs/failures must not consume slots.
                    # The slot is committed after a confirmed upload.
                    publish_at = peek_publish_time(settings["min_delay"], settings["max_delay"])
                    self._log(f"مجدول للنشر: {publish_at.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC")

                self._log(f"رفع [{ctx['account']}]: {video_data['title'][:40]}...")
                playlist_id = resolve_playlist_id(item, pages, settings)
                upload_receipt_recorded = False
                upload_receipt_video_id = ""
                if settings.get("dry_run"):
                    self._log("DRY-RUN: توقف قبل رفع الفيديو — لن تُحتسب حصة ولن يُسجّل كمرفوع.")
                    result = "DRY_RUN"
                else:
                    def persist_upload_intent():
                        nonlocal failed_q
                        entry = {
                            **{k: v for k, v in item.items() if k != "retry"},
                            "upload_title": video_data.get("title", ""),
                            "upload_account": ctx.get("account", ""),
                            "upload_privacy": "private" if publish_at else item_privacy,
                            "scheduled_for": publish_at.isoformat() if publish_at else "",
                        }
                        failed_q = begin_upload_attempt(failed_q, entry)
                        save_failed_queue(failed_q)

                    def persist_upload_confirmation(youtube_video_id):
                        nonlocal failed_q, upload_receipt_recorded, upload_receipt_video_id
                        persist_upload_receipt(
                            item["id"], youtube_video_id,
                            account=ctx.get("account", ""), url=item["url"],
                            page=item.get("page", ""), title=video_data.get("title", ""),
                        )
                        upload_receipt_recorded = True
                        upload_receipt_video_id = youtube_video_id
                        uploaded_ids.add(item["id"])
                        try:
                            save_uploaded_id(item["id"])
                        except (OSError, RuntimeError, ValueError):
                            logging.exception("YouTube upload receipt saved; legacy uploaded-id sync failed")
                        history_saved = append_history({
                            "source_id": item["id"], "url": item["url"],
                            "page": item.get("page", ""), "title": video_data.get("title", ""),
                            "account": ctx.get("account", ""),
                            "caption": _source_caption_for_history(item, video_data),
                            "youtube_id": youtube_video_id, "status": "uploaded",
                        })
                        if not history_saved:
                            self._log("تأكد الرفع وحُفظ إيصال منع التكرار؛ تعذر تحديث history.jsonl فقط.")
                        failed_q = remove_queue_item(failed_q, item["id"])
                        try:
                            save_failed_queue(failed_q)
                        except (OSError, RuntimeError, ValueError):
                            logging.exception("YouTube upload receipt saved; queue cleanup will be recovered on next cycle")
                            self._log("تأكد الرفع وحُفظ الإيصال؛ تعذر تنظيف القائمة محلياً، وسيُسترد ذلك من الإيصال في الدورة التالية.")

                    try:
                        result = upload_video(
                            ctx["yt"], video_data, item_privacy, playlist_id,
                            eff_tags, settings["category"], publish_at, self._log,
                            quota_manager=ctx["quota"],
                            content_review_required=bool(settings.get("content_review_enabled")),
                            publication_approved=publication_approved,
                            allow_public_automation=bool(settings.get("allow_public_automation")),
                            before_upload=persist_upload_intent,
                            on_confirmed=persist_upload_confirmation,
                            stop_event=self._stop,
                        )
                    except Exception:
                        remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                        self._cleanup_file(video_data, branded_path)
                        raise
                known_results = {
                    "CHANNEL_LIMIT_ERROR", "QUOTA_ERROR", "DRY_RUN", AUTH_ERROR,
                    "INVALID_TITLE", "INVALID_DESCRIPTION", "INVALID_TAGS",
                    "CONTENT_SAFETY_BLOCKED", "PUBLICATION_APPROVAL_REQUIRED",
                    UPLOAD_NOT_STARTED, UPLOAD_RESULT_UNKNOWN, UPLOAD_REJECTED,
                }
                if upload_receipt_recorded and result != UPLOAD_REJECTED:
                    result = upload_receipt_video_id
                elif result is None or result is False:
                    result = UPLOAD_NOT_STARTED
                elif not isinstance(result, str):
                    result = UPLOAD_RESULT_UNKNOWN
                elif result not in known_results:
                    confirmed_id = extract_youtube_video_id(result)
                    if confirmed_id == result:
                        try:
                            persist_upload_confirmation(confirmed_id)
                        except Exception:
                            logging.exception("Valid-looking YouTube response could not be recorded safely")
                            self._log("أعاد YouTube معرّفاً صالحاً لكن تعذر حفظ إيصال منع التكرار؛ النتيجة غير مؤكدة ولن يُعاد الرفع تلقائياً.")
                            result = UPLOAD_RESULT_UNKNOWN
                        else:
                            result = confirmed_id
                    else:
                        self._log("أعاد upload_video نتيجة غير معروفة؛ لم تُعتبر نجاحاً ولم يُسجّل الفيديو كمرفوع.")
                        result = UPLOAD_RESULT_UNKNOWN
                self._uiq.put(("quota", {"used": ctx["quota"].used, "limit": ctx["quota"].daily_limit}))
                if result == AUTH_ERROR:
                    # Auth circuit breaker: abort the cycle, requeue the
                    # current + remaining items with no policy hold and
                    # no attempt counted. Their entries are already in
                    # failed_q; only revert this item's in-progress mark.
                    ctx["youtube_auth_required"] = True
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    _prior = item.get("last_error")
                    _entry = {k: v for k, v in item.items() if k != "retry"}
                    _entry["last_error"] = (
                        _prior if _prior and _prior not in (
                            "upload_in_progress", UPLOAD_RESULT_UNKNOWN)
                        else "مؤجل")
                    failed_q = upsert_queue_item(failed_q, _entry)
                    self._requeue_unprocessed(failed_q, process_list[index:])
                    save_failed_queue(failed_q)
                    self._log("فشل تفويض YouTube (401/403) — أُوقفت الدورة؛ أُعيدت العناصر دون احتساب محاولات. جدّد تسجيل الدخول ثم أعد التشغيل.\n")
                    break
                if result == "CHANNEL_LIMIT_ERROR":
                    ctx["channel_limit_reached"] = True
                    failed_q = remove_queue_item(failed_q, item["id"])
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    self._handle_failure(failed_q, seen_ids, item, "وصلت القناة إلى حد الرفع اليومي", settings, count_attempt=False)
                    self._requeue_unprocessed(failed_q, process_list[index:])
                    self._log("أُوقفت الدورة لحماية الحصة؛ أعد التشغيل بعد إعادة ضبط حد القناة في YouTube.\n")
                    break
                if result == "QUOTA_ERROR":
                    ctx["quota"].mark_exhausted()
                    failed_q = remove_queue_item(failed_q, item["id"])
                    self._uiq.put(("quota", {"used": ctx["quota"].used, "limit": ctx["quota"].daily_limit}))
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    self._handle_failure(failed_q, seen_ids, item, "رفض الحصة", settings, count_attempt=False)
                    if watch_mode:
                        if not self._wait_for_quota_reset(ctx["quota"]):
                            # طُلب الإيقاف أثناء انتظار التصفير: أعد باقي القائمة
                            # واخرج بدل متابعة العنصر التالي.
                            self._requeue_unprocessed(failed_q, process_list[index:])
                            break
                    else:
                        self._requeue_unprocessed(failed_q, process_list[index:])
                        break
                    continue

                if result == "DRY_RUN":
                    dry_count += 1
                    # Fresh items are requeued too (status preserved, no
                    # attempt increment); retry items already sit in
                    # failed_q with their original status.
                    self._requeue_unprocessed(failed_q, [item])
                    save_failed_queue(failed_q)
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    append_history({"source_id": item["id"], "url": item["url"],
                                    "page": item.get("page", ""), "title": video_data["title"],
                                    "status": "dry_run", "error": "وضع المحاكاة — لم يُرفع"})
                elif result in {"INVALID_TITLE", "INVALID_DESCRIPTION", "INVALID_TAGS"}:
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    failure_status, failure_text = {
                        "INVALID_TITLE": ("invalid_title", "راجع العنوان النهائي واختصره أو صحح محتواه."),
                        "INVALID_DESCRIPTION": ("invalid_description", "اختصر الوصف إلى حد YouTube ثم أعد مراجعته."),
                        "INVALID_TAGS": ("invalid_tags", "راجع الوسوم واجعلها ضمن حد YouTube."),
                    }[result]
                    failed_q = upsert_queue_item(remove_queue_item(failed_q, item["id"]), {
                        **item,
                        "last_error": failure_status,
                        "failed_at": item.get("failed_at") or time.time(),
                        "upload_error": failure_text,
                    })
                    save_failed_queue(failed_q)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "status": failure_status,
                        "error": f"{failure_text} لم يُرسل طلب YouTube.",
                    })
                    self._log(f"{failure_text} حُفظ العنصر للمراجعة ولم يُرسل إلى YouTube.")
                elif result == "CONTENT_SAFETY_BLOCKED":
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    self._policy_hold(
                        failed_q, item, "content_safety_review_required", settings)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "status": "content_safety_review_required",
                        "error": "تغيّر الملف أو بيانات النشر بعد المراجعة النهائية.",
                    })
                    self._log("رفض فحص المطابقة الأخير الرفع؛ عُلّق العنصر لإعادة المراجعة.")
                elif result == "PUBLICATION_APPROVAL_REQUIRED":
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    self._policy_hold(
                        failed_q, item, "publication_approval_required", settings)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "status": "publication_approval_required",
                    })
                    self._log("أُوقف النشر العام أو المجدول؛ يلزم اعتماد بشري أو تفعيل السماح الآلي صراحةً.")
                elif result == UPLOAD_NOT_STARTED:
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    if self._stop.is_set():
                        self._requeue_unprocessed(failed_q, process_list[index - 1:])
                        self._log("أُوقف التشغيل قبل إرسال طلب الرفع؛ حُفظ العنصر للدورة التالية دون احتساب محاولة فاشلة.")
                        break
                    fail_count += 1
                    failed_q = remove_queue_item(failed_q, item["id"])
                    self._handle_failure(failed_q, seen_ids, item, "لم يبدأ طلب الرفع", settings)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "account": ctx.get("account", ""),
                        "status": UPLOAD_NOT_STARTED,
                    })
                    self._log("لم يبدأ إرسال الفيديو؛ أُعيد إلى قائمة المحاولة الآمنة.")
                elif result == UPLOAD_RESULT_UNKNOWN:
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    if not any(entry.get("id") == item["id"] for entry in failed_q):
                        failed_q = begin_upload_attempt(failed_q, {
                            **item,
                            "upload_title": video_data.get("title", ""),
                            "upload_account": ctx.get("account", ""),
                        })
                    try:
                        failed_q = mark_upload_result_unknown(
                            failed_q,
                            item["id"],
                            "تعذّر تأكيد نتيجة جلسة الرفع بعد انقطاع الاتصال.",
                        )
                    except Exception:
                        logging.exception("تعذر تعليم نتيجة الرفع كغير مؤكدة")
                        failed_q = upsert_queue_item(failed_q, {
                            **item,
                            "last_error": UPLOAD_RESULT_UNKNOWN,
                            "unknown_since": time.time(),
                            "upload_title": video_data.get("title", ""),
                            "upload_account": ctx.get("account", ""),
                        })
                    save_failed_queue(failed_q)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "account": ctx.get("account", ""),
                        "status": UPLOAD_RESULT_UNKNOWN,
                        "error": "تحقق من YouTube Studio قبل اعتماد إعادة المحاولة.",
                    })
                    self._log("نتيجة الرفع غير مؤكدة؛ أُوقفت الإعادة الآلية وسُجّل العنصر للمطابقة اليدوية منعاً لرفع نسخة مكررة.")
                elif result == UPLOAD_REJECTED:
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    failed_q = upsert_queue_item(remove_queue_item(failed_q, item["id"]), {
                        **item,
                        "last_error": UPLOAD_REJECTED,
                        "failed_at": item.get("failed_at") or time.time(),
                        "upload_error": "رفض YouTube الطلب؛ أصلح سبب الرفض قبل تحرير العنصر.",
                        "upload_title": video_data.get("title", ""),
                        "upload_account": ctx.get("account", ""),
                    })
                    save_failed_queue(failed_q)
                    append_history({
                        "source_id": item["id"], "url": item["url"],
                        "page": item.get("page", ""), "title": video_data.get("title", ""),
                        "account": ctx.get("account", ""),
                        "status": UPLOAD_REJECTED,
                        "error": "رفض YouTube الطلب؛ لن يُعاد تلقائياً.",
                    })
                    self._log("رفض YouTube الطلب؛ لم يُسجّل كمرفوع ولم يُعد تلقائياً. أصلح سبب الرفض ثم حرّر العنصر يدوياً.")

                elif result:
                    self._uiq.put(("quota", {"used": ctx["quota"].used, "limit": ctx["quota"].daily_limit}))
                    if item["id"] not in uploaded_ids:
                        save_uploaded_id(item["id"])
                        uploaded_ids.add(item["id"])
                    failed_q = remove_queue_item(failed_q, item["id"])
                    save_failed_queue(failed_q)
                    if publish_at is not None:
                        try:
                            commit_publish_time(publish_at)
                        except Exception:
                            logging.exception("تعذر حفظ خانة الجدولة بعد رفع مؤكد")
                    up_count += 1
                    bump_daily_uploads(self.stats)
                    remember_content(
                        video_data["title"], video_data.get("source_sha256"),
                        video_data.get("frame_fingerprint"), result, video_data.get("duration")
                    )
                    if not upload_receipt_recorded:
                        append_history({"source_id": item["id"], "url": item["url"],
                                        "page": item.get("page", ""), "title": video_data["title"],
                                        "account": ctx["account"],
                                        "caption": _source_caption_for_history(item, video_data),
                                        "youtube_id": result, "status": "uploaded"})
                    send_telegram(settings,
                                  f"رُفع فيديو جديد إلى قناتك\n{video_data['title']}\nhttps://youtu.be/{result}",
                                  self._log)
                    if settings.get("thumbnail_enabled", True) and thumbnail_path:
                        try:
                            upload_thumbnail(ctx["yt"], result, thumbnail_path, self._log)
                        except Exception as error:
                            logging.warning("تعذر رفع الصورة المصغرة الاختيارية: %s", error)
                            self._log("تعذر رفع الصورة المصغرة؛ اكتمل رفع الفيديو.")
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    if settings.get("shorts_cut_enabled") and not settings.get("dry_run") and not self._stop.is_set():
                        self._make_shorts_from(
                            ctx, settings, item, video_data, uploaded_ids,
                            publish_at=publish_at, failed_q=failed_q
                        )
                    if settings["delete_after_upload"]:
                        self._cleanup_file(video_data, branded_path)
                    if (ctx.get("youtube_auth_required")
                            or ctx.get("channel_limit_reached")
                            or ctx.get("quota_exhausted")):
                        # Shorts tripped a breaker after this item's main
                        # upload succeeded: the next item must not be
                        # downloaded or attempted. Remaining items stay
                        # queued with no attempt counted; _worker stops
                        # watch mode on the auth/channel flags.
                        if (ctx.get("quota_exhausted")
                                and not ctx.get("youtube_auth_required")
                                and not ctx.get("channel_limit_reached")
                                and watch_mode):
                            if self._wait_for_quota_reset(ctx["quota"]):
                                ctx["quota_exhausted"] = False
                            else:
                                self._requeue_unprocessed(
                                    failed_q, process_list[index:])
                                save_failed_queue(failed_q)
                                break
                        else:
                            self._requeue_unprocessed(
                                failed_q, process_list[index:])
                            save_failed_queue(failed_q)
                            self._log("أُوقفت الدورة بعد فشل Shorts (تفويض/حصة/حد قناة)؛ أُعيدت العناصر المتبقية دون احتساب محاولات.")
                            break
                else:
                    fail_count += 1
                    remove_thumbnail_preview(thumbnail_base_path, thumbnail_path)
                    self._cleanup_file(video_data, branded_path)
                    self._handle_failure(failed_q, seen_ids, item, "فشل الرفع", settings)

                self._uiq.put(("progress", int((index / total) * 100)))
                if index < total and not self._stop.is_set():
                    self._stop.wait(settings["between_videos"])

            except Exception as error:
                logging.exception("خطأ غير متوقع أثناء معالجة عنصر")
                safe_error = redact_sensitive_text(str(error))[:200]
                if isinstance(error, StopRequested) or self._stop.is_set() \
                        and not upload_receipt_recorded:
                    self._log(f"أُوقف العمل: {safe_error} — حُفظت العناصر المتبقية.")
                    self._requeue_unprocessed(failed_q, process_list[index - 1:])
                    save_failed_queue(failed_q)
                    break
                if upload_receipt_recorded or item["id"] in uploaded_ids:
                    # Upload already confirmed: never requeue/count it.
                    failed_q = remove_queue_item(failed_q, item["id"])
                    save_failed_queue(failed_q)
                    self._log(f"خطأ بعد تأكيد الرفع: {safe_error} — الفيديو مرفوع ولن يُعاد.")
                    continue
                if _is_auth_failure(error):
                    ctx["youtube_auth_required"] = True
                    fail_count += 1
                    _prior = item.get("last_error")
                    _entry = {k: v for k, v in item.items() if k != "retry"}
                    _entry["last_error"] = (
                        _prior if _prior and _prior not in (
                            "upload_in_progress", UPLOAD_RESULT_UNKNOWN)
                        else "مؤجل")
                    failed_q = upsert_queue_item(failed_q, _entry)
                    self._requeue_unprocessed(failed_q, process_list[index:])
                    save_failed_queue(failed_q)
                    self._log(f"فشل تفويض YouTube: {safe_error} — أُوقفت الدورة؛ أُعيدت العناصر دون احتساب محاولات.")
                    break
                _queued = next(
                    (e for e in failed_q if e.get("id") == item["id"]), None)
                if _queued is not None and _queued.get("last_error") in (
                        "upload_in_progress", UPLOAD_RESULT_UNKNOWN):
                    # Upload may have reached YouTube: mark unknown for
                    # manual reconciliation, do not count/retry blindly.
                    fail_count += 1
                    try:
                        failed_q = mark_upload_result_unknown(
                            failed_q, item["id"],
                            f"خطأ غير متوقع بعد بدء الرفع: {safe_error}")
                    except Exception:
                        logging.exception("تعذر تعليم نتيجة الرفع كغير مؤكدة")
                    save_failed_queue(failed_q)
                    self._log(f"خطأ بعد بدء الرفع: {safe_error} — عُلّم العنصر للمطابقة اليدوية وتستمر الدورة.")
                    continue
                # Poison-pill guard: a generic per-item exception counts
                # an attempt (quarantined as abandoned at max_attempts)
                # and the cycle CONTINUES with the next item instead of
                # dying on the same item every cycle.
                fail_count += 1
                self._log(f"خطأ غير متوقع: {safe_error} — حُسبت محاولة وتستمر الدورة بالعنصر التالي.")
                try:
                    if isinstance(video_data, dict):
                        self._cleanup_file(video_data, branded_path)
                except Exception:
                    pass
                try:
                    self._handle_failure(
                        failed_q, seen_ids, item,
                        f"unexpected_error: {type(error).__name__}: {safe_error}"[:300],
                        settings)
                except Exception:
                    logging.exception("تعذر حفظ فشل العنصر؛ أُوقفت الدورة")
                    self._requeue_unprocessed(
                        failed_q, process_list[index:])
                    try:
                        save_failed_queue(failed_q)
                    except Exception:
                        logging.exception("تعذر حفظ قائمة الانتظار")
                    break
                continue
        save_failed_queue(failed_q)
        _alert_threshold = settings.get("queue_alert_threshold", 200)
        if _alert_threshold and len(failed_q) > _alert_threshold:
            self._log(
                f"⚠️ تنبيه حجم القائمة: {len(failed_q)} عنصراً معلّقاً يتجاوز "
                f"الحد {_alert_threshold} — راجع قائمة الانتظار أو ارفع الحد "
                "SETTINGS.QUEUE_ALERT_THRESHOLD (0 للإطفاء)."
            )
        if up_count:
            collect_video_stats(ctx["yt"], self._log)
        send_cycle_summary(
            ctx, settings,
            {"up_count": up_count, "fail_count": fail_count,
             "pending": len(failed_q), "dry_count": dry_count,
             "elapsed": max(0, int(time.time() - cycle_started)),
             "dry_run": dry_count > 0},
            self._log,
        )
        record_bridge_cycle_report(
            ctx, settings,
            {"up_count": up_count, "fail_count": fail_count,
             "pending": len(failed_q), "dry_count": dry_count},
            cycle_started,
        )
        self._safe_quit_driver(driver)
        return up_count, fail_count

    @staticmethod
    def _safe_quit_driver(driver):
        if driver is None:
            return
        try:
            driver.quit()
        except Exception:
            pass

    def _rescue_title_via_driver(self, driver, url):
        """طبقة الإنقاذ الأخيرة: يستخدم الجلسة المسجلة نفسها لفتح صفحة الفيديو
        وقراءة العنوان من DOM بدل الاعتماد على طلبات HTTP مجهولة تحجبها فيسبوك.
        يعيد نصاً خاماً (قد يكون فارغاً) ولا يرفع أي استثناء."""
        if driver is None:
            return ""
        try:
            driver.get(url)
            time.sleep(4)
            og = driver.execute_script(
                "var m=document.querySelector('meta[property=\"og:title\"]');"
                "return m ? (m.content || '') : '';"
            ) or ""
            doc_title = str(driver.title or "")
            main_text = driver.execute_script(
                "var m=document.querySelector('div[role=\"main\"]');"
                "return m ? (m.innerText || '') : '';"
            ) or ""
            try:
                driver.get("about:blank")
            except Exception:
                pass
            candidates = [og, doc_title.split("|")[0], pick_caption_line(main_text)]
            for candidate in candidates:
                cleaned = sanitize_public_text(str(candidate or ""), keep_newlines=False).strip()
                if cleaned and not is_generic_title(cleaned):
                    return cleaned
            return ""
        except Exception as error:
            logging.info("تعذر إنقاذ العنوان عبر الجلسة المسجلة: %s", redact_sensitive_text(str(error)))
            try:
                driver.get("about:blank")
            except Exception:
                pass
            return ""

    def _make_shorts_from(self, ctx, settings, item, video_data, uploaded_ids, publish_at=None, failed_q=None):
        if self._stop.is_set():
            return
        if settings.get("dry_run"):
            self._log("وضع المحاكاة: لن تُنشأ أو تُرفع نسخة Shorts.")
            return
        review_enabled = bool(settings.get("review_before_upload"))
        allow_public_automation = bool(settings.get("allow_public_automation"))
        rights_manifest_path = settings.get("rights_manifest_file") or RIGHTS_MANIFEST_FILE
        clip = None
        thumbnail_base_path = None
        thumbnail_path = None
        thumbnail_upload_path = None
        shorts_source_id = f"{item['id']}_shorts"

        def record(status, error="", **details):
            try:
                saved = append_history({
                    "source_id": shorts_source_id,
                    "url": redact_sensitive_text(str(item.get("url", ""))),
                    "page": item.get("page", ""),
                    "title": str(details.pop("title", video_data.get("title", "")))[:100],
                    "status": status,
                    "note": "shorts-cut",
                    "error": redact_sensitive_text(str(error)) if error else "",
                    **details,
                })
            except Exception as save_error:
                self._log(f"تعذر حفظ history.jsonl بعد {status}: {redact_sensitive_text(str(save_error))}.")
                return False
            if saved is False:
                self._log("تعذر حفظ سجل نتيجة Shorts؛ تحقق من history.jsonl. لا تُعد الرفع قبل مراجعة إيصال upload_receipts.json.")
            return saved

        try:
            try:
                rights_record = get_rights_record(item["id"], rights_manifest_path)
            except Exception as error:
                self._log(f"تعذر قراءة سجل حقوق Shorts: {redact_sensitive_text(str(error))}؛ أصلح rights_manifest.json قبل المتابعة.")
                record("rights_review_required", str(error))
                return
            rights_errors = rights_record_errors(
                rights_record, bool(video_data.get("duplicate_matches"))
            )
            if not review_enabled:
                automatic_errors = automatic_rights_preflight_errors(settings)
                if automatic_errors or rights_errors:
                    reason = "؛ ".join(automatic_errors + rights_errors)
                    self._log(f"أُوقفت نسخة Shorts قبل الرفع بسبب بوابة الحقوق: {reason}. فعّل المراجعة اليدوية أو استكمل إقراراً صادقاً وسجل حقوق صالحاً.")
                    record("rights_review_required", reason)
                    return
            publication_errors = validate_publication_controls(
                settings.get("privacy", "private"),
                bool(settings.get("schedule_enabled")),
                review_enabled,
                allow_public_automation,
            )
            if publication_errors:
                reason = "؛ ".join(publication_errors)
                self._log("لم تُرفع نسخة Shorts: " + reason + " عالج الإعداد ثم أعد المحاولة.")
                record("publication_approval_required", reason)
                return
            duration = float(video_data.get("duration") or 0)
            if duration < SHORTS_MIN_SOURCE:
                self._log(f"تُخطى Shorts: مدة المصدر {duration:.1f} ثانية أقل من الحد {SHORTS_MIN_SOURCE}؛ لا يلزم إجراء.")
                return
            source = video_data.get("file")
            if not source or not os.path.isfile(source):
                reason = "ملف المصدر غير موجود. أعد تنزيل المقطع وتحقق من مساحة القرص والصلاحيات."
                self._log(reason)
                record("media_validation_failed", reason)
                return
            rms = _audio_rms_per_second(source)
            if rms is None:
                reason = (
                    "تعذر تحليل صوت المصدر عبر ffmpeg؛ لم تُنشأ نسخة Shorts. "
                    "راجع errors.log وFFmpeg ثم أعد المحاولة."
                )
                self._log(reason)
                record("shorts_audio_analysis_failed", reason)
                return
            segment = find_hot_segment(rms, source_duration=duration)
            if not segment:
                self._log("تُخطى Shorts: لم يُكتشف مقطع صوتي صالح للقص؛ راجع الصوت أو ffmpeg.")
                record("shorts_cut_skipped", "لم يُعثر على مقطع صالح للقص.")
                return
            start, span = segment
            self._log(f"قصّ نسخة Shorts من الثانية {start} ({span} ثانية)…")
            clip = cut_shorts_clip(source, start, span, log_cb=self._log)
            if not clip:
                reason = "تعذر قص النسخة القصيرة؛ تحقق من ffmpeg ومساحة القرص وصلاحيات مجلد الفيديوهات."
                self._log(reason)
                record("shorts_cut_failed", reason)
                return
            media_ok, media_info = validate_media(
                clip, self._log, expected_duration=span
            )
            if not media_ok:
                cause = media_info.get("cause", "فشل فحص ملف Shorts.")
                action = media_info.get("action", "أعد إنشاء المقطع بعد إصلاح الملف المصدر.")
                self._log(f"رُفضت نسخة Shorts بعد فحص الوسائط: {cause} الإجراء: {action}")
                record("media_validation_failed", f"{cause} {action}")
                return
            preserve_facebook_title = bool(
                settings.get(
                    "preserve_facebook_title",
                    video_data.get("preserve_facebook_title", True),
                )
            )
            source_title = str(video_data.get("title", ""))
            clip_title = (
                preserve_source_title(source_title)
                if preserve_facebook_title
                else normalize_youtube_title(source_title + " #Shorts")
            )
            clip_data = dict(
                video_data,
                file=clip,
                title=clip_title,
                preserve_facebook_title=preserve_facebook_title,
            )
            clip_data.pop("content_safety_review", None)
            clip_data["duration"] = media_info.get("duration", span)
            clip_data["thumbnail"] = None
            configured_tags = settings.get("tags") or []
            if isinstance(configured_tags, str):
                configured_tags = [configured_tags]
            shorts_tags = normalize_youtube_tags(
                list(dict.fromkeys(list(configured_tags) + ["Shorts"])), self._log
            )
            review_report = None
            if settings.get("content_review_enabled"):
                review_report, review_status = run_policy_review(
                    clip_data, shorts_tags, settings, self._log
                )
                if review_status != "clear" or not isinstance(review_report, dict):
                    reason = f"بوابة أمان المحتوى لم تُرجع حالة clear (الحالة: {review_status}). أصلح أداة المراجعة أو راجع المقطع يدوياً."
                    self._log(reason)
                    record(
                        "content_safety_review_required",
                        reason,
                        content_review_status=review_status,
                        title=clip_data["title"],
                    )
                    return
                clip_data["content_safety_review"] = review_report
            selected_privacy = settings.get("privacy", "private")
            publication_approved = False
            thumbnail_upload_path = None
            if review_enabled:
                if settings.get("thumbnail_enabled", True):
                    thumbnail_base_path, thumbnail_path = create_thumbnail_preview(
                        clip, clip_data["title"], self._log
                    )
                review_payload = {
                    "title": clip_data["title"],
                    "description": clip_data.get("desc", ""),
                    "privacy": selected_privacy,
                    "duration": clip_data.get("duration", span),
                    "page": item.get("page", ""),
                    "scheduled": bool(settings.get("schedule_enabled")),
                    "thumbnail_path": thumbnail_path,
                    "thumbnail_base_path": thumbnail_base_path,
                    "tags": list(shorts_tags),
                    "duplicate_matches": video_data.get("duplicate_matches", []),
                    "channel_index_warning": "",
                    "rights_record": rights_record,
                    "rights_manifest_warning": "",
                    "source_url": item.get("url", ""),
                    "content_review_enabled": bool(settings.get("content_review_enabled")),
                    "dry_run": False,
                    "content_safety_review": review_report,
                }
                decision = wait_for_review_decision(self._uiq, self._stop, review_payload)
                if decision.get("action") != "approve":
                    self._log("تُخطى رفع Shorts؛ لم يمنح المشغل موافقة صريحة.")
                    record("operator_skipped", "لم يوافق المشغل على رفع Shorts.")
                    return
                decided_title = str(decision.get("title", ""))
                clip_data["title"] = decided_title.strip()
                clip_data["preserve_facebook_title"] = True
                clip_data["desc"] = ensure_source_attribution(
                    str(decision.get("description", "")).strip(),
                    video_data.get("source_page") or item.get("page", ""),
                    video_data.get("source_url") or item.get("url", ""),
                )
                selected_privacy = decision.get("privacy", "private")
                thumbnail_upload_path = decision.get("thumbnail_path")
                clip_data["thumbnail"] = thumbnail_upload_path
                rights_record = decision.get("rights_record")
                rights_errors = rights_record_errors(
                    rights_record, bool(video_data.get("duplicate_matches"))
                )
                if rights_errors:
                    reason = "؛ ".join(rights_errors)
                    self._log("لم تُرفع Shorts؛ بقيت نقاط حقوق غير مكتملة: " + reason)
                    record("rights_review_required", reason, title=clip_data["title"])
                    return
                clip_data["rights_record"] = rights_record
                publication_approved = True
                if settings.get("content_review_enabled"):
                    review_report, review_status = run_policy_review(
                        clip_data, shorts_tags, settings, self._log
                    )
                    if review_status != "clear" or not isinstance(review_report, dict):
                        reason = f"التعديل النهائي لم يجتز مراجعة المحتوى (الحالة: {review_status}). راجع العنوان والوصف وأعد الفحص."
                        self._log(reason)
                        record(
                            "content_safety_review_required",
                            reason,
                            content_review_status=review_status,
                            title=clip_data["title"],
                        )
                        return
                    clip_data["content_safety_review"] = review_report
            elif rights_errors:
                reason = "؛ ".join(rights_errors)
                self._log("لم تُرفع Shorts؛ سجل الحقوق غير صالح: " + reason)
                record("rights_review_required", reason, title=clip_data["title"])
                return
            if not review_enabled and settings.get("thumbnail_enabled", True):
                thumbnail_upload_path = generate_thumbnail(
                    clip, clip_data["title"], log_cb=self._log
                )
                clip_data["thumbnail"] = thumbnail_upload_path
                if not thumbnail_upload_path:
                    self._log("ستُرفع Shorts دون صورة مصغّرة مخصصة؛ تعذر توليدها.")
            publication_errors = validate_publication_controls(
                selected_privacy,
                bool(settings.get("schedule_enabled")),
                publication_approved,
                allow_public_automation,
            )
            if publication_errors:
                reason = "؛ ".join(publication_errors)
                self._log("لم تُرفع Shorts قبل اجتياز بوابة النشر: " + reason)
                record("publication_approval_required", reason, title=clip_data["title"])
                return
            if not clip_data["title"] or len(clip_data["title"]) > 100:
                reason = "عنوان Shorts فارغ أو يتجاوز 100 حرف؛ عدّله في نافذة المراجعة ثم أعد المحاولة."
                self._log(reason)
                record("invalid_title", reason, title=clip_data["title"])
                return
            if len(clip_data.get("desc", "")) > YOUTUBE_DESCRIPTION_MAX:
                reason = f"وصف Shorts يتجاوز {YOUTUBE_DESCRIPTION_MAX} حرفاً؛ اختصره قبل الرفع."
                self._log(reason)
                record("invalid_description", reason, title=clip_data["title"])
                return
            # يُحفظ تحت معرّف Shorts المستقل، وبعد اجتياز كل البوابات: كان
            # يُكتب تحت معرّف الأصل فيستبدل إقرار فيديو منشور، وقبل رفض محتمل.
            if rights_record is not None:
                try:
                    save_rights_record(shorts_source_id, rights_record, rights_manifest_path)
                except Exception as error:
                    reason = (
                        f"تعذر حفظ إقرار حقوق Shorts: {redact_sensitive_text(str(error))}. "
                        "تحقق من صلاحيات rights_manifest.json؛ لم يبدأ الرفع."
                    )
                    self._log(reason)
                    record("rights_record_save_failed", reason, title=clip_data["title"])
                    return
            # أثر قبل الإرسال: لو انقطع التشغيل بين آخر جزء والإيصال يبقى
            # الفيديو على YouTube بلا سجل. الرفع الرئيسي يكتب نية في
            # failed_queue، أما هنا فمعرّف "_shorts" لا يصلح مصدراً للكشط،
            # لذلك نسجّل النية في الأرشيف لتصبح قابلة للاكتشاف.
            record(
                "shorts_upload_started",
                "",
                title=clip_data["title"],
                account=ctx.get("account", ""),
                note="بدأ إرسال Shorts؛ إن لم يصل إيصال فراجع YouTube Studio قبل أي إعادة.",
            )
            upload_receipt_recorded = False

            def persist_short_receipt(youtube_id):
                nonlocal upload_receipt_recorded
                persist_upload_receipt(
                    shorts_source_id,
                    youtube_id,
                    account=ctx.get("account", ""),
                    url=redact_sensitive_text(str(item.get("url", ""))),
                    page=item.get("page", ""),
                    title=clip_data["title"],
                )
                save_uploaded_id(shorts_source_id)
                upload_receipt_recorded = True

            def persist_shorts_intent():
                """نية رفع قبل أول جزء: انقطاع بين آخر جزء والإيصال يترك فيديو بلا أثر.

                Threaded through the cycle's live failed_q when given, so
                the marker and the unprocessed remainder are saved
                together and the cycle's final save cannot erase it.
                """
                marker = {
                    **{k: v for k, v in item.items() if k != "retry"},
                    "id": shorts_source_id,
                    "shorts_of": item.get("id", ""),
                    "upload_title": clip_data.get("title", ""),
                    "upload_account": ctx.get("account", ""),
                }
                if failed_q is not None:
                    failed_q[:] = begin_upload_attempt(failed_q, marker)
                    save_failed_queue(failed_q)
                else:
                    queue = load_failed_queue()
                    save_failed_queue(begin_upload_attempt(queue, marker))

            result = upload_video(
                ctx["yt"], clip_data, selected_privacy, None,
                shorts_tags, settings.get("category", "22"),
                publish_at if settings.get("schedule_enabled") else None,
                self._log,
                quota_manager=ctx["quota"],
                content_review_required=bool(settings.get("content_review_enabled")),
                publication_approved=publication_approved,
                allow_public_automation=allow_public_automation,
                before_upload=persist_shorts_intent,
                on_confirmed=persist_short_receipt,
                stop_event=self._stop,
            )
            self._uiq.put(("quota", {
                "used": ctx["quota"].used,
                "limit": ctx["quota"].daily_limit,
            }))
            if result == UPLOAD_NOT_STARTED:
                _clear_shorts_marker(shorts_source_id, failed_q)
            if result == AUTH_ERROR:
                # Definitive: YouTube refused credentials, nothing was
                # published; the intent marker must not linger.
                _clear_shorts_marker(shorts_source_id, failed_q)
                ctx["youtube_auth_required"] = True
                reason = "فشل تفويض YouTube أثناء رفع Shorts؛ جدّد تسجيل الدخول."
                self._log(reason)
                record("auth_error", reason, title=clip_data["title"])
                return
            if result == "QUOTA_ERROR":
                ctx["quota"].mark_exhausted()
                # Flag for the item loop: without it the next item was
                # downloaded and attempted against an exhausted quota.
                ctx["quota_exhausted"] = True
                reason = "نفدت حصة YouTube أثناء رفع Shorts؛ انتظر التجديد اليومي ولا تكرر الرفع الآن."
                self._log(reason)
                record("quota_exhausted", reason, title=clip_data["title"])
                return
            if result == "CHANNEL_LIMIT_ERROR":
                _clear_shorts_marker(shorts_source_id, failed_q)
                ctx["channel_limit_reached"] = True
                reason = "وصلت القناة إلى حد الرفع اليومي أثناء رفع Shorts؛ أعد التشغيل بعد تجدد الحد."
                self._log(reason)
                record("channel_limit", reason, title=clip_data["title"])
                return
            confirmed_id = extract_youtube_video_id(str(result or ""))
            if confirmed_id:
                uploaded_ids.add(shorts_source_id)
                bump_daily_uploads(self.stats)
                if not upload_receipt_recorded:
                    try:
                        persist_short_receipt(confirmed_id)
                    except Exception as error:
                        try:
                            save_uploaded_id(shorts_source_id)
                        except (OSError, RuntimeError, ValueError):
                            logging.exception("تعذر حفظ معرّف Shorts المؤكد محلياً")
                        reason = (
                            f"YouTube أكد Shorts بالمعرّف {confirmed_id}، لكن تعذر حفظ الإيصال: "
                            f"{redact_sensitive_text(str(error))}. لا تُعد الرفع؛ طابق الفيديو يدوياً في القناة."
                        )
                        self._log(reason)
                        record(
                            "upload_confirmed_receipt_failed",
                            reason,
                            title=clip_data["title"],
                            youtube_id=confirmed_id,
                        )
                        return
                history_saved = record(
                    "uploaded",
                    title=clip_data["title"],
                    account=ctx.get("account", ""),
                    youtube_id=confirmed_id,
                )
                _clear_shorts_marker(shorts_source_id, failed_q)
                if history_saved is False:
                    self._log("تأكد رفع Shorts وحُفظ إيصال YouTube، لكن تعذر تحديث سجل history.jsonl. لا تُعد الرفع؛ طابق الإيصال يدوياً.")
                send_telegram(
                    settings,
                    f"نُشرت نسخة Shorts إضافية\nhttps://youtu.be/{confirmed_id}",
                    self._log,
                )
                if settings.get("thumbnail_enabled", True) and thumbnail_upload_path:
                    try:
                        upload_thumbnail(ctx["yt"], confirmed_id, thumbnail_upload_path, self._log)
                    except Exception as error:
                        safe_error = redact_sensitive_text(str(error))
                        logging.warning("تعذر رفع صورة Shorts المصغّرة: %s", safe_error)
                        self._log(f"تعذر رفع صورة Shorts المصغّرة: {safe_error}؛ اكتمل رفع الفيديو.")
                return
            status_messages = {
                UPLOAD_RESULT_UNKNOWN: (
                    "نتيجة رفع Shorts غير مؤكدة؛ ابحث يدوياً في YouTube وطابق upload_receipts.json قبل أي إعادة محاولة.",
                    "upload_result_unknown",
                ),
                UPLOAD_NOT_STARTED: (
                    "لم يبدأ رفع Shorts. أصلح السبب المسجل ثم شغّل مراجعة جديدة.",
                    "upload_not_started",
                ),
                UPLOAD_REJECTED: (
                    "رفض YouTube رفع Shorts. راجع رسالة API والخصوصية والقيود قبل إعادة المحاولة.",
                    "upload_rejected",
                ),
                "CONTENT_SAFETY_BLOCKED": (
                    "أوقفت بوابة أمان المحتوى رفع Shorts؛ أصلح تقرير المراجعة قبل المتابعة.",
                    "content_safety_review_required",
                ),
                "PUBLICATION_APPROVAL_REQUIRED": (
                    "لم يجتز Shorts بوابة موافقة النشر؛ راجع الخصوصية والموافقة قبل المتابعة.",
                    "publication_approval_required",
                ),
                "INVALID_TITLE": (
                    "عنوان Shorts غير صالح؛ اختصره إلى 100 حرف أو أقل ثم راجعه.",
                    "invalid_title",
                ),
                "INVALID_DESCRIPTION": (
                    f"وصف Shorts غير صالح؛ اختصره إلى {YOUTUBE_DESCRIPTION_MAX} حرفاً أو أقل.",
                    "invalid_description",
                ),
            }
            if result in (
                    UPLOAD_REJECTED, "CONTENT_SAFETY_BLOCKED",
                    "PUBLICATION_APPROVAL_REQUIRED", "INVALID_TITLE",
                    "INVALID_DESCRIPTION", "INVALID_TAGS"):
                # Definitive refusal: clear the intent marker. Unknown /
                # quota results keep it for manual reconciliation.
                _clear_shorts_marker(shorts_source_id, failed_q)
            message, status = status_messages.get(
                str(result),
                (f"تعذر رفع Shorts (النتيجة: {redact_sensitive_text(str(result))}). راجع السجل قبل أي إعادة محاولة.", "upload_failed"),
            )
            self._log(message)
            record(status, message, title=clip_data["title"], upload_result=redact_sensitive_text(str(result)))
        except PipelineFailure as error:
            message = f"فشلت معالجة Shorts ({error.code}): {redact_sensitive_text(error.cause)} الإجراء: {redact_sensitive_text(error.action)}"
            self._log(message)
            record("shorts_pipeline_failed", message, error_code=error.code)
        except Exception as error:
            if _is_definitive_youtube_auth_failure(error):
                ctx["youtube_auth_required"] = True
            message = f"فشلت معالجة Shorts: {redact_sensitive_text(str(error))}. راجع الخطأ المحلي وأصلح سببه؛ لا تُعد رفع نتيجة غير مؤكدة."
            logging.exception("Unexpected Shorts processing failure")
            self._log(message)
            record("shorts_pipeline_failed", message)
        finally:
            if clip:
                self._cleanup_file({"file": clip})
            remove_thumbnail_preview(thumbnail_base_path, thumbnail_path, thumbnail_upload_path)

    def _ai_metadata(self, item, video_data, settings):
        """يولّد بيانات AI مرة واحدة لكل مصدر وسياق صوتي."""
        state = load_state()
        cache = state.get("ai_cache", {})
        transcript = str(video_data.get("transcript") or "").strip()
        transcript_hash = hashlib.sha256(transcript.encode("utf-8")).hexdigest() if transcript else ""
        hint = "\n".join(top_performing_titles(3, min_views=100))
        # بصمة كل مدخلات المطالبة: عنوان أو أسلوب أو نموذج متغيّر يجب أن
        # يعيد التوليد بدل إعادة استخدام وصف/وسوم الجيل الأول. وإصدار
        # المطالبة ضمنها حتى لا تُعاد بيانات وُلدت قبل قواعد «محتوى أصلي
        # على يوتيوب» (4.49.39) حرفياً.
        prompt_inputs = [
            str(video_data.get("title", "")),
            str(video_data.get("desc", "")),
            str(settings.get("ai_model", GEMINI_MODELS[0])),
            str(settings.get("ai_style", "احترافي متوازن")),
            "1" if settings.get("preserve_facebook_title", True) else "0",
            hint,
        ]
        prompt_fingerprint = hashlib.sha256(
            "\n".join([METADATA_PROMPT_VERSION, *prompt_inputs]).encode("utf-8")
        ).hexdigest()
        legacy_fingerprint = hashlib.sha256(
            "\n".join(prompt_inputs).encode("utf-8")
        ).hexdigest()
        cached = cache.get(item["id"])
        if (
            isinstance(cached, dict)
            and cached.get("_transcript_hash", "") == transcript_hash
            and cached.get("_prompt_hash", "") == prompt_fingerprint
        ):
            self._log("بيانات AI من الذاكرة (سبق توليدها لهذا المقطع)")
            return cached
        # إدخال مخزّن من إصدار مطالبة أقدم (البصمة القديمة بلا إصدار تطابق
        # والتفريغ نفسه): لا يُعاد توليده، لكن يُجرَّد من إشارات المصدر
        # عند قراءته حتى لا يصل وصف/وسم يذكر فيسبوك أو الصفحة إلى YouTube.
        # أي اختلاف آخر (تفريغ أو عنوان أو أسلوب) يسقط إلى إعادة التوليد.
        if (
            isinstance(cached, dict)
            and cached.get("_transcript_hash", "") == transcript_hash
            and cached.get("_prompt_hash", "") == legacy_fingerprint
        ):
            stale = dict(cached)
            stale["description"] = ai_client.clean_generated_description(
                stale.get("description"), page_names=item.get("page", ""))
            stale["tags"] = ai_client.clean_generated_tags(
                stale.get("tags"), page_names=item.get("page", ""))
            if stale.get("title"):
                stale["title"] = normalize_generated_title(
                    ai_client.clean_generated_title_text(
                        stale.get("title"), page_names=item.get("page", "")))
            return stale
        meta = ai_generate_metadata(
            video_data.get("title", ""), video_data.get("desc", ""),
            item.get("page", ""), video_data.get("duration", 0),
            settings.get("ai_model", GEMINI_MODELS[0]),
            settings.get("ai_style", "احترافي متوازن"), self._log,
            performance_hint=hint, transcript_text=transcript,
            preserve_title=bool(settings.get("preserve_facebook_title", True)))
        if meta:
            stored_meta = {**meta, "_transcript_hash": transcript_hash,
                           "_prompt_hash": prompt_fingerprint}
            cache[item["id"]] = stored_meta
            while len(cache) > 1500:
                cache.pop(next(iter(cache)))
            state["ai_cache"] = cache
            try:
                save_state(state)
            except Exception:
                logging.exception("تعذر حفظ ذاكرة بيانات AI؛ تستمر الدورة")
            if meta.get("title"):
                self._log(f"AI اقترح عنواناً: {meta['title'][:60]}")
            else:
                self._log("AI حسّن الوصف والوسوم؛ تم الحفاظ على عنوان المصدر.")
        return meta

    def _maybe_daily_summary(self, settings):
        """يرسل ملخص الأمس على Telegram مرة واحدة يومياً (عند أول دورة في اليوم الجديد)."""
        if not settings.get("tg_errors"):
            return
        state = load_state()
        today = pt_now().date().isoformat()
        if state.get("last_summary_date") == today:
            return
        state["last_summary_date"] = today
        save_state(state)
        daily = self.stats.get("daily", {})
        yesterday_count = daily.get("uploaded", 0) if daily.get("date") != today else 0
        send_telegram(
            settings,
            f"الملخص اليومي\n▫رُفع أمس: {yesterday_count} فيديو\n"
            f"▫الإجمالي الكلي: {self.stats.get('total_uploaded', 0)}\n"
            f"▫الفاشل الكلي: {self.stats.get('total_failed', 0)}\n"
            f"▫المراقبة تعمل (دورة #{self.stats.get('cycles', 0)})",
            self._log)

    def _policy_hold(self, failed_q, item, status, settings=None):
        """Create a policy hold with FULL item fields, saved immediately.

        The old minimal {id,url,page,attempts,last_error} entries erased
        title hints/duration/rights fields, and were only persisted at
        some later save — a crash in between lost the hold entirely.
        In dry-run no hold is created: the item keeps its prior status.
        """
        if settings is not None and settings.get("dry_run"):
            return False
        entry = {key: value for key, value in item.items() if key != "retry"}
        entry["last_error"] = status
        entry["failed_at"] = entry.get("failed_at") or time.time()
        failed_q[:] = upsert_queue_item(failed_q, entry)
        save_failed_queue(failed_q)
        return True

    def _handle_failure(self, failed_q, seen_ids, item, reason, settings, count_attempt=True, failure_details=None):
        if settings.get("dry_run"):
            # Dry-run is non-destructive: no attempt increment, no
            # abandonment, and the item's existing status is preserved
            # (a rights/duplicate hold must not be overwritten by a
            # simulated failure reason).
            entry = {**item,
                     "last_error": item.get("last_error") or reason,
                     "failed_at": item.get("failed_at") or time.time()}
            entry.pop("retry", None)
            failed_q[:] = upsert_queue_item(failed_q, entry)
            save_failed_queue(failed_q)
            return
        item["attempts"] = _non_negative_int(item.get("attempts"))
        if count_attempt:
            item["attempts"] += 1
        item["last_error"] = reason
        details = {}
        if failure_details is not None:
            details = {
                "failure_stage": str(failure_details.stage)[:100],
                "failure_cause": str(failure_details.cause)[:500],
                "next_action": str(failure_details.action)[:500],
            }
        if count_attempt and _non_negative_int(item.get("attempts")) >= int(settings["max_attempts"]):
            save_seen_id(item["id"])
            seen_ids.add(item["id"])
            # نسخة كاملة من العنصر: القالب القديم كان يمحو upload_title
            # وحقوق النشر و_budget_ ومؤشرات المراجعة عند أول فشل.
            entry = {
                **item,
                "attempts": item["attempts"],
                "last_error": "abandoned",
                "failure_reason": reason,
                "failed_at": time.time(),
                **details,
            }
            failed_q[:] = upsert_queue_item(failed_q, entry)
            append_history({"source_id": item["id"], "url": item["url"],
                            "page": item.get("page", ""), "status": "abandoned",
                            "error": f"{reason} — {item['attempts']} محاولات", **details})
            self._log(f"توقفت إعادة المحاولة تلقائياً بعد {item['attempts']} محاولات: {item['id']}؛ حرّره يدوياً بعد إصلاح السبب.")
        else:
            entry = {
                **item,
                "attempts": item["attempts"],
                "last_error": reason,
                # آخر فشل لا أول فشل: عنصر يُعاد كل دورة لا يجوز أن ينتهي
                # عمره في القائمة بينما العامل ما زال يحاوله.
                "failed_at": time.time(),
                **details,
            }
            failed_q[:] = upsert_queue_item(failed_q, entry)
            self._log(f"أُضيف لقائمة إعادة المحاولة (محاولة {item['attempts']}/{settings['max_attempts']})")
        save_failed_queue(failed_q)
    def _history_page_index(self):
        """فهرس source_id → اسم الصفحة من السجل؛ يعيد أسماء الصفحات للعناصر القديمة
        المحفوظة قبل إضافة حقل page، حتى لا يُرفع عنوان بلا اسم مصدر."""
        index = {}
        for record in _read_history():
            source_id = str(record.get("source_id") or "").strip()
            page = str(record.get("page") or "").strip()
            if source_id and page:
                index[source_id] = page
        return index

    def _requeue_unprocessed(self, failed_q, remaining):
        """يحفظ العناصر غير المعالجة لتلتقطها الدورة القادمة."""
        queued = {it["id"] for it in failed_q}
        for it in remaining:
            if it["id"] in queued:
                continue
            # نسخة كاملة: بناء مدخل من سبعة حقول كان يمحو upload_title وحقوق
            # النشر و_UPLOAD_RESULT_UNKNOWN التي تعتمد عليها حماية التكرار.
            entry = {key: value for key, value in it.items() if key != "retry"}
            entry["title_hint"] = str(entry.get("title_hint") or "")[:300]
            entry["failed_at"] = entry.get("failed_at") or time.time()
            if not str(entry.get("last_error") or "").strip():
                entry["last_error"] = "مؤجل"
            failed_q.append(entry)
            queued.add(it["id"])
        if remaining:
            self._log(f"أُجّل {len(remaining)} {_arabic_plural(len(remaining), 'عنصر', 'عناصر', 'عنصراً')} للدورة القادمة.")

    def _cleanup_file(self, video_data, branded_path=None):
        paths = {video_data.get("file", "")}
        if branded_path:
            paths.add(branded_path)
        if video_data.get("original_file"):
            paths.add(video_data["original_file"])
        root = os.path.realpath(VIDEO_DIRECTORY)
        for path in paths:
            if not path:
                continue
            candidate = os.path.abspath(os.fspath(path))
            if os.path.islink(candidate) or not os.path.basename(candidate).startswith("fb2yt-"):
                continue
            try:
                if os.path.commonpath((root, os.path.realpath(candidate))) != root:
                    continue
            except ValueError:
                continue
            try:
                os.unlink(candidate)
            except FileNotFoundError:
                continue
            except OSError as error:
                safe_error = redact_sensitive_text(error)
                logging.warning("تعذر تنظيف ملف ناتج محلي %s: %s", os.path.basename(candidate), safe_error)
                self._log(f"تعذر تنظيف ملف ناتج محلي {os.path.basename(candidate)}: {safe_error}")

    def _emit_page_status(self, page, found, new, status):
        self._uiq.put(("page_status", {
            "url": page["url"],
            "time": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            "found": found, "new": new, "status": status,
        }))

    def _countdown_wait(self, seconds, label):
        """انتظار بعدّاد تنازلي مرئي مع استجابة فورية لزر الإيقاف."""
        for remaining in range(int(seconds), 0, -1):
            if self._stop.is_set():
                return
            mins, secs = divmod(remaining, 60)
            hours, mins = divmod(mins, 60)
            txt = f"{hours:02d}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"
            self._uiq.put(("countdown", f"{label}: {txt}"))
            time.sleep(1)
        self._uiq.put(("countdown", "يبدأ الفحص الآن…"))

    def _wait_for_facebook_cookie_refresh(self, settings, previous_fingerprint):
        self._uiq.put(("countdown", "المراقبة معلّقة بانتظار جلسة Facebook صالحة"))
        next_status = time.monotonic() + 60
        while not self._stop.wait(5):
            refresh_facebook_cookie_settings(settings)
            current_fingerprint = facebook_cookie_fingerprint(cookies_arg(settings))
            if (
                current_fingerprint
                and current_fingerprint[-1]
                and current_fingerprint != previous_fingerprint
            ):
                return True
            if time.monotonic() >= next_status:
                self._uiq.put(("countdown", "صدّر cookies.txt جديدة واضغط حفظ إعدادات Facebook"))
                next_status = time.monotonic() + 60
        return False

    def _wait_for_quota_reset(self, quota):
        """ينتظر تصفير الحصة؛ يعيد False إن طُلب الإيقاف أثناء الانتظار."""
        wait_s = quota.seconds_until_reset()
        self._log(f"حصة يوتيوب اليومية مستنفدة — استئناف تلقائي بعد التصفير "
                  f"(منتصف الليل بتوقيت المحيط الهادئ، بعد ~{wait_s // 3600} ساعة)")
        self._countdown_wait(wait_s, "تصفير الحصة بعد")
        if self._stop.is_set():
            return False
        quota._refresh()
        return True

    def _finish_worker(self, result):
        if self._closing:
            self._finish_close_when_idle()
            return
        self._watching = False
        self.start_once_btn.config(state="normal")
        self.watch_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.countdown_var.set("المراقبة متوقفة")
        self.stats_card.refresh()
        if result.get("fatal"):
            self.status_lbl.config(text="توقفت العملية؛ راجع السجل", fg=ERR)
            messagebox.showerror("تعذرت العملية", result["fatal"] + "\n\nراجع ملف errors.log للتفاصيل.")
        elif result.get("failed") or result.get("pending") or result.get("network_errors") or result.get("cycle_errors"):
            failed = int(result.get("failed", 0) or 0)
            network_errors = int(result.get("network_errors", 0) or 0)
            cycle_errors = int(result.get("cycle_errors", 0) or 0)
            pending = result.get("pending")
            pending_label = str(pending) if pending is not None else "غير معروف"
            self.status_lbl.config(
                text=f"اكتملت مع {failed} إخفاقات فعلية، و{network_errors} تعذرات شبكة، "
                     f"و{cycle_errors} أخطاء دورات، و{pending_label} عنصر قيد الانتظار/المراجعة؛ راجع السجل",
                fg=WARN,
            )
        else:
            self.status_lbl.config(text="اكتملت العملية", fg=SUCCESS)
        if not result.get("watch"):
            self.prog_var.set(100)
            self.pct_lbl.config(text="100%")

# ════════════════════════════════════════════════════
# UI SETTINGS PERSISTENCE — حفظ شامل لإعدادات الواجهة
# ════════════════════════════════════════════════════
# (القسم، المفتاح، القيمة الافتراضية)
UI_KEYS = [
    ("SETTINGS", "VIDEO_DIRECTORY", "videos/"),
    ("SETTINGS", "CLIENT_SECRETS_FILE", "client_secrets.json"),
    ("SETTINGS", "ACCOUNT", "account1"),
    ("SETTINGS", "PRIVACY", "private"),
    ("SETTINGS", "HEADLESS", "true"),
    ("SETTINGS", "DELETE_AFTER_UPLOAD", "true"),
    ("SETTINGS", "REMOVE_TAGS", "false"),
    ("SETTINGS", "BETWEEN_VIDEOS", "10"),
    ("SETTINGS", "DAILY_UPLOAD_LIMIT", str(DEFAULT_DAILY_UPLOAD_LIMIT)),
    ("SETTINGS", "MAX_ATTEMPTS", "3"),
    ("SETTINGS", "MIN_DISK_GB", "2"),
    ("SETTINGS", "DRY_RUN", "false"),
    ("SETTINGS", "DRY_RUN_LIMIT", "10"),
    ("SETTINGS", "SHORTS_FIRST", "true"),
    ("SETTINGS", "CHECK_FOR_UPDATES", "true"),
    ("WATCH", "INTERVAL_MINUTES", "10"),
    ("WATCH", "FAST_SCRAPE", "true"),
    ("WATCH", "AUTO_START", "false"),
    ("STUDIO", "TITLE_PREFIX", ""),
    ("STUDIO", "TITLE_SUFFIX", ""),
    ("STUDIO", "CATEGORY", "25"),
    ("STUDIO", "TITLE_OPTIMIZE", "true"),
    ("STUDIO", "PRESERVE_FACEBOOK_TITLE", "true"),
    ("STUDIO", "OMIT_SOURCE_PAGE_NAME_FROM_TITLE", "true"),
    ("STUDIO", "AUTO_SHORTS", "true"),
    ("STUDIO", "AUTO_HASHTAGS", "true"),
    ("STUDIO", "DEDUPE_CONTENT", "true"),
    ("STUDIO", "CREDIT_LINE", ""),
    ("STUDIO", "EXTRA_DESCRIPTION", ""),
    ("STUDIO", "TAGS", "Facebook,Reel,Shorts"),
    ("STUDIO", "LOGO_ENABLED", "false"),
    ("STUDIO", "LOGO_PATH", "logo.png"),
    ("STUDIO", "LOGO_POSITION", "أعلى اليمين"),
    ("STUDIO", "LOGO_SCALE", "8"),
    ("STUDIO", "LOGO_OPACITY", "100"),
    ("STUDIO", "LOGO_COVER_WIDTH", "20"),
    ("STUDIO", "LOGO_COVER_OLD", "true"),
    ("STUDIO", "LOGO_PLATE", "false"),
    ("STUDIO", "LOGO_SECONDARY", "false"),
    ("STUDIO", "LOGO_SECONDARY_COVER_OLD", "true"),
    ("STUDIO", "LOGO_HW_ENCODE", "true"),
    ("STUDIO", "PLAYLIST_ID", ""),
    ("STUDIO", "REVIEW_BEFORE_UPLOAD", "true"),
    ("STUDIO", "RIGHTS_AUTO_DRAFT", "true"),
    ("STUDIO", "RIGHTS_GATE_MODE", "strict"),
    ("STUDIO", "RIGHTS_GATE_MIGRATION", "strict-default-v3"),
    ("STUDIO", "RIGHTS_OPERATOR_BASIS", "owned"),
    ("STUDIO", "RIGHTS_OPERATOR_STATEMENT", DEFAULT_OPERATOR_RIGHTS_STATEMENT),
    ("STUDIO", "RIGHTS_OPERATOR_EVIDENCE", ""),
    ("STUDIO", "THUMBNAIL_ENABLED", "true"),
    ("STUDIO", "SHORTS_CUT", "false"),
    ("STUDIO", "MIN_DURATION", "0"),
    ("STUDIO", "MAX_DURATION", "0"),
    ("STUDIO", "SCHEDULE", "false"),
    ("STUDIO", "SCHEDULE_MIN", "20"),
    ("STUDIO", "SCHEDULE_MAX", "60"),
    ("STUDIO", "COOKIES_FILE", "cookies.txt"),
    ("STUDIO", "COOKIES_ENABLED", "false"),
    ("STUDIO", "TELEGRAM_TOKEN", ""),
    ("STUDIO", "TELEGRAM_CHAT_ID", ""),
    ("STUDIO", "TELEGRAM_ERRORS", "true"),
    ("STUDIO", "PG_SCROLL", "5"),
    ("STUDIO", "PG_LIMIT", "30"),
    ("AI", "ENABLED", "false"),
    ("AI", "MODEL", GEMINI_MODELS[0]),
    ("AI", "STYLE", "احترافي متوازن"),
    ("AI", "TRANSCRIBE_LOCAL", "false"),
    ("AI", "TRANSCRIPTION_MODEL", "base"),
    ("AI", "TRANSCRIPTION_DEVICE", "auto"),
    ("SAFETY", "ENABLED", "false"),
    ("SAFETY", "ALLOW_PUBLIC_AUTOMATION", "false"),

    ("SAFETY", "CUTTER_ROOT", ""),
    ("SAFETY", "CUTTER_PYTHON", ""),
    ("BRIDGE", "ENABLED", "false"),
    ("BRIDGE", "PORT", "8765"),
    ("BRIDGE", "TOKEN", ""),
    ("BRIDGE", "AUTOSTART", "false"),
]

def _ui_values_equal(left, right, key=None):
    """Canonical UI-value equality for dirty tracking.

    Boolean spellings (on/true/yes/1) and surrounding whitespace do not
    count as a user change, so a save does not rewrite (and potentially
    clobber an external edit to) a key the user never touched. Key-aware
    canonicalization covers the transforms _apply_ui_values performs
    (LOGO_PATH absolutized, TRANSCRIPTION_DEVICE lowercased,
    EXTRA_DESCRIPTION stripped, CATEGORY label↔id) so even a raw-disk
    baseline does not look dirty on the first save.
    """
    def canon(value):
        text = str(value if value is not None else "").strip()
        if key == ("STUDIO", "LOGO_PATH"):
            return os.path.normcase(_app_path(text)) if text else ""
        if key == ("STUDIO", "EXTRA_DESCRIPTION"):
            return "\n".join(
                line.rstrip() for line in text.replace("\r\n", "\n").split("\n")
            ).strip()
        if key == ("STUDIO", "CATEGORY"):
            return YT_CATEGORIES.get(text, text)
        lowered = text.lower()
        if lowered in ("1", "true", "yes", "on"):
            return "true"
        if lowered in ("0", "false", "no", "off"):
            return "false"
        if key in (("AI", "TRANSCRIPTION_DEVICE"), ("SETTINGS", "PRIVACY"),
                   ("STUDIO", "RIGHTS_GATE_MODE"),
                   ("STUDIO", "RIGHTS_OPERATOR_BASIS"),
                   ("AI", "TRANSCRIPTION_MODEL")):
            return lowered
        return text
    return canon(left) == canon(right)


def load_ui_values(config_path=None):
    """يقرأ إعدادات الواجهة من الملف المحلي أو يستعيد آخر نسخة احتياطية صالحة."""
    if config_path is None:
        config_path = os.path.join(APP_DIRECTORY, "config.ini")
    cfg, recovered_from = read_config(config_path)
    if recovered_from and os.path.abspath(recovered_from) != os.path.abspath(config_path):
        logging.warning("استُعيد config.ini من النسخة الاحتياطية %s", recovered_from.name)
    if migrate_legacy_rights_gate_config(cfg):
        _write_config_atomically(cfg, config_path)
    out = {}
    for section, key, default in UI_KEYS:
        try:
            out[(section, key)] = cfg.get(section, key)
        except (configparser.NoSectionError, configparser.NoOptionError):
            out[(section, key)] = default
    out[("SETTINGS", "DAILY_UPLOAD_LIMIT")] = str(_daily_upload_limit_from_config(cfg))
    return out

def save_ui_values(values, config_path=None):
    with _config_reload_lock:
        return _save_ui_values_locked(values, config_path)


def _save_ui_values_locked(values, config_path=None):
    """يتحقق من الإعدادات ثم يحفظها ذرياً مع إبقاء نسخة احتياطية محلية."""
    global config
    if config_path is None:
        config_path = os.path.join(APP_DIRECTORY, "config.ini")
    cfg, _ = read_config(config_path)
    # لقطة ما قبل الحفظ: قيمة تعدادية مجهولة موجودة أصلاً على القرص
    # وبقيت كما هي لا تمنع الحفظ (انظر settings_validation)؛ أي قيمة
    # مجهولة يكتبها هذا الحفظ فعلاً تختلف عن اللقطة فتُرفض.
    # configparser يصغّر أسماء الخيارات؛ اللقطة بمفاتيح كبيرة كالتحقق.
    preexisting = {
        (section.upper(), option.upper()): cfg.get(section, option)
        for section in cfg.sections() for option in cfg.options(section)
    }
    for (section, key), value in values.items():
        if not cfg.has_section(section):
            cfg.add_section(section)
        cfg.set(section, key, str(value))
    for section, key, default in UI_KEYS:
        if not cfg.has_option(section, key):
            if not cfg.has_section(section):
                cfg.add_section(section)
            cfg.set(section, key, str(default))
    if cfg.has_option("SETTINGS", "DAILY_QUOTA"):
        cfg.remove_option("SETTINGS", "DAILY_QUOTA")
    errors = validate_configuration(cfg, grandfathered_values=preexisting)
    if errors:
        raise ValueError("إعدادات غير صالحة:\n• " + "\n• ".join(errors))
    try:
        _write_config_atomically(cfg, config_path)
        if os.path.abspath(config_path) == os.path.abspath(CONFIG_FILE):
            config = cfg
        return True
    except OSError:
        logging.warning("تعذر حفظ config.ini؛ بقي الملف السابق دون استبدال.")
        return False


def _write_config_atomically(cfg, config_path):
    write_config_atomically(cfg, config_path)

# ════════════════════════════════════════════════════
# CLI MODE — تشغيل 24/7 بدون واجهة (للسيرفرات)
# ════════════════════════════════════════════════════
def build_cli_settings(cfg=None):
    """يبني إعدادات وضع --cli من config.ini مع افتراضيات الواجهة نفسها."""
    use_project_config = cfg is None
    cfg = cfg or config
    if migrate_legacy_rights_gate_config(cfg) and use_project_config:
        try:
            config_path = os.path.join(APP_DIRECTORY, "config.ini")
            _write_config_atomically(cfg, config_path)
            _harden_secret_file(config_path)
        except OSError as error:
            logging.warning("تعذر حفظ ترقية بوابة الحقوق: %s", error)
    try:
        content_review_enabled = cfg.getboolean("SAFETY", "ENABLED", fallback=False)
        content_review_config_error = False
    except ValueError:
        content_review_enabled = True
        content_review_config_error = True
    g = lambda section, key, fallback: cfg.get(section, key, fallback=fallback)
    def gi(section, key, fallback):
        try:
            return cfg.getint(section, key, fallback=fallback)
        except Exception:
            return fallback
    def gb(section, key, fallback):
        try:
            return cfg.getboolean(section, key, fallback=fallback)
        except Exception:
            return fallback
    try:
        min_disk_gb = float(g("SETTINGS", "MIN_DISK_GB", "2"))
        min_disk_config_error = not math.isfinite(min_disk_gb) or min_disk_gb < 0
    except (ValueError, OverflowError):
        min_disk_gb = 2.0
        min_disk_config_error = True
    if min_disk_config_error:
        min_disk_gb = 2.0
    accounts = load_accounts()
    return {
        "account": g("SETTINGS", "ACCOUNT", accounts[0] if accounts else "account1"),
        "video_directory": _app_path(
            g("SETTINGS", "VIDEO_DIRECTORY", "videos/").strip() or "videos/"),
        "client_secrets_file": _app_path(
            g("SETTINGS", "CLIENT_SECRETS_FILE", "client_secrets.json").strip()
            or "client_secrets.json"),
        "headless": True,
        "remove_tags": gb("SETTINGS", "REMOVE_TAGS", gb("STUDIO", "REMOVE_TAGS", False)),
        "extra_description": g("STUDIO", "EXTRA_DESCRIPTION", ""),
        "schedule_enabled": gb("STUDIO", "SCHEDULE", False),
        "min_delay": _bounded_int(gi("STUDIO", "SCHEDULE_MIN", 20), 20, 0, 10080),
        "max_delay": _bounded_int(gi("STUDIO", "SCHEDULE_MAX", 60), 60, 0, 10080),
        "privacy": g("SETTINGS", "PRIVACY", "private"),
        "tags": g("STUDIO", "TAGS", "Facebook,Reel,Shorts").split(","),
        "delete_after_upload": gb("SETTINGS", "DELETE_AFTER_UPLOAD", True),
        "between_videos": _bounded_int(gi("SETTINGS", "BETWEEN_VIDEOS", 10), 10, 0, 3600),
        "interval_minutes": _bounded_int(gi("WATCH", "INTERVAL_MINUTES", 10), 10, 1, 1440),
        "fast_scrape": gb("WATCH", "FAST_SCRAPE", True),
        "facebook_network_preflight": gb("WATCH", "NETWORK_PREFLIGHT", True),
        "daily_upload_limit": _daily_upload_limit_from_config(cfg),
        "max_attempts": _bounded_int(gi("SETTINGS", "MAX_ATTEMPTS", 3), 3, 1, 20),
        "failed_max_age_days": _bounded_int(gi("SETTINGS", "FAILED_MAX_AGE_DAYS", FAILED_QUEUE_MAX_AGE_DAYS), FAILED_QUEUE_MAX_AGE_DAYS, 0, 3650),
        "min_disk_gb": min_disk_gb,
        "min_disk_config_error": min_disk_config_error,
        "telegram_enabled": bool(g("STUDIO", "TELEGRAM_TOKEN", "").strip()),
        "tg_token": g("STUDIO", "TELEGRAM_TOKEN", ""),
        "tg_chat_id": g("STUDIO", "TELEGRAM_CHAT_ID", ""),
        "tg_errors": gb("STUDIO", "TELEGRAM_ERRORS", True),
        "cookies_enabled": gb("STUDIO", "COOKIES_ENABLED", False),
        "cookies_file": g("STUDIO", "COOKIES_FILE", "cookies.txt"),
        "dedupe_content": gb("STUDIO", "DEDUPE_CONTENT", True),
        "rights_manifest_file": _app_path(
            g("STUDIO", "RIGHTS_MANIFEST_FILE", "rights_manifest.json").strip()
            or "rights_manifest.json"
        ),
        "title_optimize": gb("STUDIO", "TITLE_OPTIMIZE", True),
        "preserve_facebook_title": gb("STUDIO", "PRESERVE_FACEBOOK_TITLE", True),
        "omit_source_page_name": gb("STUDIO", "OMIT_SOURCE_PAGE_NAME_FROM_TITLE", True),
        "auto_shorts": gb("STUDIO", "AUTO_SHORTS", True),
        "title_prefix": g("STUDIO", "TITLE_PREFIX", ""),
        "title_suffix": g("STUDIO", "TITLE_SUFFIX", ""),
        "auto_hashtags": gb("STUDIO", "AUTO_HASHTAGS", True),
        "credit_line": g("STUDIO", "CREDIT_LINE", ""),
        "logo_enabled": gb("STUDIO", "LOGO_ENABLED", False),
        "logo_path": _app_path(g("STUDIO", "LOGO_PATH", "logo.png").strip() or "logo.png"),
        "logo_position": g("STUDIO", "LOGO_POSITION", "أعلى اليمين"),
        "logo_scale": gi("STUDIO", "LOGO_SCALE", 8),
        "logo_opacity": gi("STUDIO", "LOGO_OPACITY", 100),
        "logo_cover_width": gi("STUDIO", "LOGO_COVER_WIDTH", 20),
        "logo_cover_old": gb("STUDIO", "LOGO_COVER_OLD", True),
        "logo_plate": gb("STUDIO", "LOGO_PLATE", False),
        "logo_secondary_enabled": gb("STUDIO", "LOGO_SECONDARY", False),
        "logo_secondary_cover_old": gb("STUDIO", "LOGO_SECONDARY_COVER_OLD", True),
        "logo_hw_encode": gb("STUDIO", "LOGO_HW_ENCODE", True),
        "playlist_id": g("STUDIO", "PLAYLIST_ID", ""),
        "review_before_upload": False,
        "rights_auto_draft": gb("STUDIO", "RIGHTS_AUTO_DRAFT", True),
        "rights_gate_mode": (g("STUDIO", "RIGHTS_GATE_MODE", "strict").strip() or "strict").lower(),
        "rights_operator_basis": g("STUDIO", "RIGHTS_OPERATOR_BASIS", "owned").strip().lower(),
        "rights_operator_statement": g("STUDIO", "RIGHTS_OPERATOR_STATEMENT", DEFAULT_OPERATOR_RIGHTS_STATEMENT).strip(),
        "rights_operator_evidence": g("STUDIO", "RIGHTS_OPERATOR_EVIDENCE", "").strip(),
        "thumbnail_enabled": gb("STUDIO", "THUMBNAIL_ENABLED", True),
        "shorts_cut_enabled": gb("STUDIO", "SHORTS_CUT", False),
        "min_duration": gi("STUDIO", "MIN_DURATION", 0),
        "max_duration": gi("STUDIO", "MAX_DURATION", 0),
        "category": g("STUDIO", "CATEGORY", "25"),
        "ai_enabled": gb("AI", "ENABLED", False),
        "ai_model": g("AI", "MODEL", GEMINI_MODELS[0]),
        "ai_style": g("AI", "STYLE", "احترافي متوازن"),
        "local_transcription_enabled": gb("AI", "TRANSCRIBE_LOCAL", False),
        "transcription_model": (
            g("AI", "TRANSCRIPTION_MODEL", "base").strip().lower()
            if g("AI", "TRANSCRIPTION_MODEL", "base").strip().lower() in TRANSCRIPTION_MODELS
            else "base"
        ),
        "transcription_device": (
            g("AI", "TRANSCRIPTION_DEVICE", "auto").strip().lower()
            if g("AI", "TRANSCRIPTION_DEVICE", "auto").strip().lower() in TRANSCRIPTION_DEVICES
            else "auto"
        ),
        "dry_run": gb("SETTINGS", "DRY_RUN", False),
        "dry_run_limit": gi("SETTINGS", "DRY_RUN_LIMIT", DEFAULT_DRY_RUN_LIMIT),
        "shorts_first": gb("SETTINGS", "SHORTS_FIRST", True),
        "queue_alert_threshold": _queue_alert_threshold(cfg),
        "content_review_enabled": content_review_enabled,
        "content_review_config_error": content_review_config_error,
        "cutter_root": g("SAFETY", "CUTTER_ROOT", "").strip(),
        "allow_public_automation": gb("SAFETY", "ALLOW_PUBLIC_AUTOMATION", False),

        "cutter_python": g("SAFETY", "CUTTER_PYTHON", "").strip(),
    }

class _CLIEventSink:
    def __init__(self):
        self.result = None

    def put(self, event):
        if isinstance(event, tuple) and len(event) == 2 and event[0] == "finished":
            self.result = event[1]


def _collect_cli_preflight(settings):
    """يجمع فحص الجاهزية كاملاً ويعيد (الرمز، التقرير، الأخطاء) بلا طباعة."""
    token_candidates = _youtube_token_paths(settings["account"])
    token_path = token_candidates[0]
    for candidate in token_candidates[:2]:
        if os.path.exists(candidate):
            token_path = candidate
            break
    code, report = run_automation_preflight(APP_DIRECTORY, token_path, SCOPES)
    errors = []
    if settings.get("min_disk_config_error"):
        errors.append("قيمة SETTINGS.MIN_DISK_GB غير صالحة؛ أدخل رقماً محدوداً يساوي صفرًا أو أكبر.")
    # إعدادات config.ini كاملة (مدد، تصنيف، جدولة): وضع CLI كان يتجاوز
    # validate_configuration فيمرّر إعدادات مستحيلة — فيُسحب كل فيديو ثم
    # يُرفض بالفلتر وتُوسم معرفاته كمقروءة إلى الأبد. الفحص هنا يغطي
    # --preflight والتشغيل الكامل معاً لأن run_cli يمرّ من هنا.
    for error in validate_configuration(config):
        if error not in errors:
            errors.append(error)
    try:
        pages = load_pages()
    except RuntimeError as error:
        errors.append(f"{error} شغّل --repair-state لعزل ملفات الحالة التالفة.")
        pages = []
    if not any(page.get("enabled", True) for page in pages):
        errors.append("لا توجد صفحات Facebook مفعّلة في pages.json.")
    if settings.get("content_review_config_error") and not settings.get("dry_run"):
        errors.append("قيمة SAFETY.ENABLED غير صالحة؛ استخدم true أو false.")
    errors.extend(cli_rights_preflight_errors(settings))

    errors.extend(validate_content_review_settings(
        settings.get("content_review_enabled") and not settings.get("dry_run"),
        settings.get("cutter_root", ""),
        settings.get("cutter_python", ""),
    ))
    errors.extend(validate_publication_controls(
        settings.get("privacy", "private"),
        bool(settings.get("schedule_enabled")),
        False,
        bool(settings.get("allow_public_automation")),
        dry_run=bool(settings.get("dry_run")),
    ))
    if settings.get("ai_enabled"):
        health = gemini_keys_health_check()
        if health["total"]:
            report = (f"{report}\n[معلومة] مفاتيح Gemini — "
                      f"{health['valid']} صالح، {health['dead']} ميت، "
                      f"{health['exhausted']} مستنفد، {health['unknown']} غير مؤكد "
                      f"(من {health['total']})")
        else:
            report = f"{report}\n[تحذير] مفاتيح Gemini — لا توجد مفاتيح؛ ستُستخدم العناوين الاحتياطية"
    if settings.get("local_transcription_enabled"):
        runtime = transcription_runtime_status()
        if runtime["available"]:
            report = (f"{report}\n[معلومة] التفريغ المحلي — الحزمة متاحة، "
                      f"النموذج {settings.get('transcription_model', 'base')}، "
                      f"الجهاز {settings.get('transcription_device', 'auto')}؛ "
                      "الأوزان تُنزّل عند أول استخدام.")
        else:
            report = (f"{report}\n[تحذير] التفريغ المحلي مفعّل لكن الحزمة غير "
                      f"متاحة؛ سيُتخطى التفريغ. {runtime['guidance']}")
    if errors:
        report = f"{report}\n\nإعدادات التشغيل الآلي:\n" + "\n".join(f"• {error}" for error in errors)
        code = 2
    return code, report, errors


def _run_cli_preflight(settings):
    code, report, _errors = _collect_cli_preflight(settings)
    print(report)
    logger = _configure_cli_logger()
    for line in report.splitlines():
        logger.info("%s", line)
    return code


def _configure_cli_logger():
    logger = logging.getLogger("fb_youtube_uploader.automation")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    log_path = os.path.abspath(os.path.join(APP_DIRECTORY, "automation.log"))
    if not any(getattr(handler, "baseFilename", None) == log_path for handler in logger.handlers):
        handler = SecureRotatingFileHandler(
            log_path, maxBytes=5_000_000, backupCount=5, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        logger.addHandler(secure_log_handler(handler))
    return logger


def run_cli(dry_run=False, once=False, preflight_only=False, dry_run_limit=None):
    """تشغيل فحص الجاهزية أو المراقبة المستمرة أو دورة واحدة دون واجهة."""
    try:
        settings = build_cli_settings()
    except RuntimeError as error:
        # accounts.json تالف (أو غيره من ملفات الحالة): خطأ نظيف يشير إلى
        # --repair-state بدل تتبّع استثناء غير معالَج.
        print(f"{error} شغّل --repair-state لعزل ملفات الحالة التالفة.")
        return 2
    if dry_run:
        settings["dry_run"] = True
    if dry_run_limit is not None:
        settings["dry_run_limit"] = dry_run_limit
    if preflight_only:
        return _run_cli_preflight(settings)
    shim = object.__new__(App)
    shim._stop = threading.Event()
    shim._uiq = _CLIEventSink()
    shim._logq = queue.Queue()
    shim.stats = load_stats()
    cli_logger = _configure_cli_logger()

    shim._log = _make_console_logger(cli_logger)

    if settings.get("content_review_config_error") and not settings.get("dry_run"):
        print("قيمة SAFETY.ENABLED غير صالحة؛ استخدم true أو false قبل تشغيل الرفع.")
        return 2
    review_errors = validate_content_review_settings(
        settings.get("content_review_enabled") and not settings.get("dry_run"),
        settings.get("cutter_root", ""),
        settings.get("cutter_python", ""),
    )
    if review_errors:
        print("إعداد بوابة مراجعة المحتوى غير صالح:")
        for error in review_errors:
            print(f"• {error}")
        return 2
    publication_errors = validate_publication_controls(
        settings.get("privacy", "private"),
        bool(settings.get("schedule_enabled")),
        False,
        bool(settings.get("allow_public_automation")),
        dry_run=bool(settings.get("dry_run")),
    )
    if publication_errors:
        print("إعدادات النشر العام أو الجدولة غير آمنة لوضع CLI:")
        for error in publication_errors:
            print(f"• {error}")
        return 2
    try:
        pages = [p for p in load_pages() if p.get("enabled", True)]
    except RuntimeError as error:
        print(f"{error} شغّل --repair-state لعزل ملفات الحالة التالفة.")
        return 2
    if not pages:
        print("لا توجد صفحات مفعّلة في pages.json")
        return 1
    preflight_code = _run_cli_preflight(settings)
    if preflight_code:
        print("أُوقف التشغيل قبل الرفع لأن فحص الجاهزية لم يجتز.")
        return preflight_code
    settings["cli_mode"] = True
    bridge_server, bridge_error = sync_bridge_server()
    if bridge_error:
        print(f"تنبيه: لم يبدأ جسر التقارير: {bridge_error}")
    elif bridge_server is not None:
        print(f" جسر التقارير يعمل على 127.0.0.1:{bridge_server.port}")
    print("═══════════════════════════════════════════")
    print(f" FB → YouTube v{__version__} PRO — وضع سطر الأوامر")
    mode = "تشغيل مرة واحدة" if once else f"المراقبة كل {settings['interval_minutes']} دقيقة"
    print(f" الصفحات: {len(pages)} | الوضع: {mode}")
    print(f" الحساب: {settings['account']} | كوكيز: {'مفعّلة' if settings['cookies_enabled'] else 'غير مفعّلة'}")
    if settings.get("dry_run"):
        limit = dry_run_limit_from_settings(settings)
        print(" وضع المحاكاة (DRY-RUN): كل شيء يعمل بدون رفع فعلي إلى YouTube"
              + (f" — حد العناصر: {limit}" if limit else " — بلا حد عناصر"))
    print(" للإيقاف: Ctrl+C")
    print("═══════════════════════════════════════════")
    interrupted = False
    try:
        App._worker(shim, pages, settings, watch_mode=not once)
    except KeyboardInterrupt:
        print("\nأُوقف بواسطة المستخدم (Ctrl+C)")
        shim._stop.set()
        interrupted = True
    finally:
        stop_bridge_server()
    return automation_exit_code(shim._uiq.result, interrupted=interrupted)


def run_bridge_autostart_cli(action):
    """--bridge-autostart on/off: تسجيل تشغيل الجسر عند تسجيل الدخول.

    on يشترط جسراً مفعّلاً برمز قوي في الإعدادات (التشغيل التلقائي لا
    يفعّل جسراً معطّلاً) ويحفظ BRIDGE.AUTOSTART في config.ini؛ off يحذف
    التسجيل ويحفظ الإطفاء.
    """
    settings = bridge_settings_from_config()
    if action == "on":
        errors = bridge_module.bridge_config_errors(
            settings["enabled"], settings["port"], settings["token"])
        if not settings["enabled"] or errors:
            print("فعّل الجسر أولاً في الواجهة مع رمز قوي، ثم فعّل التشغيل التلقائي.")
            for error in errors:
                print(f"• {error}")
            return 2
    ok, message = set_bridge_autostart(action == "on")
    if not ok:
        print(message)
        return 2
    cfg = config
    if not cfg.has_section("BRIDGE"):
        cfg.add_section("BRIDGE")
    cfg.set("BRIDGE", "AUTOSTART", "true" if action == "on" else "false")
    try:
        _write_config_atomically(cfg, CONFIG_FILE)
    except OSError as error:
        print(f"سُجّل التشغيل التلقائي لكن تعذر حفظ الإعداد: {error}")
        return 2
    print(message)
    return 0


def run_bridge_autostart_run_cli():
    """وضع مفتاح Run عند تسجيل الدخول: يحترم ENABLED وAUTOSTART معاً.

    تسجيل قديم باقٍ في Run بعد إطفاء الجسر أو التشغيل التلقائي يجب
    ألا يعيد تشغيل الجسر خلافاً للإعدادات: يخرج بهدوء (0) دون بدء
    أي خادم. عند تفعيلهما معاً يشغّل الجسر وحده كـ --bridge لكن بلا
    فرض تفعيل. يختلف عن --bridge اليدوي الذي يفرض التفعيل قصداً.
    """
    settings = bridge_settings_from_config()
    if not (settings["enabled"] and settings["autostart"]):
        print("تشغيل الجسر التلقائي معطّل في الإعدادات؛ لن يبدأ الجسر.")
        return 0
    return run_bridge_cli(force_enable=False)


def run_bridge_cli(force_enable=True):
    """تشغيل جسر التقارير وحده في المقدمة (للاختبار أو جهاز بلا واجهة).

    الوضع اليدوي (--bridge) يفرض التفعيل لكنه يحترم شرط الرمز: بلا
    رمز قوي في [BRIDGE] يرفض البدء. وضع التشغيل التلقائي يمرّر
    force_enable=False بعد فحص ENABLED+AUTOSTART. لا دورات تلقائية
    هنا؛ المحاكاة والفحص يأتيان عبر الجسر فقط.
    """
    server, error = sync_bridge_server(force_enable=force_enable)
    if error or server is None:
        print(f"تعذر بدء جسر التقارير: {error or 'إعدادات غير صالحة.'}")
        print("فعّل [BRIDGE] في config.ini وولّد رمزاً قوياً من الواجهة أولاً.")
        return 2
    print(f"جسر التقارير يعمل على 127.0.0.1:{server.port} — للإيقاف: Ctrl+C")
    print("اعرضه عبر: tailscale serve --bg http://127.0.0.1:"
          f"{server.port}")
    try:
        while server.running:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nأُوقف بواسطة المستخدم (Ctrl+C)")
    finally:
        stop_bridge_server()
    return 0

def _validate_receipts_store(value):
    """يطابق فحوص load_upload_receipts البنيوية حرفياً."""
    if not isinstance(value, dict):
        return False
    if value.get("schema_version") != 1 or not isinstance(value.get("receipts"), dict):
        return False
    for source_id, record in value["receipts"].items():
        if not isinstance(source_id, str) or not source_id.strip() or not isinstance(record, dict):
            return False
        if extract_youtube_video_id(str(record.get("youtube_id") or "")) is None:
            return False
        if record.get("source_id") != source_id:
            return False
    return True


def _validate_failed_queue(value):
    """يطابق فحوص load_failed_queue البنيوية حرفياً."""
    return isinstance(value, list) and all(
        isinstance(item, dict)
        and str(item.get("id") or "").strip()
        and str(item.get("url") or "").strip()
        for item in value
    )


def _validate_accounts(value):
    """يطابق فحوص load_accounts البنيوية حرفياً."""
    return isinstance(value, list) and all(
        isinstance(account, str) and account.strip() for account in value
    )


def _validate_rights_manifest(value):
    """يطابق فحوص content_safety._read_manifest_file البنيوية.

    load_rights_manifest نفسه لا يصلح مدقّقاً لكل مرشّح: يقبل مساراً
    لا قيمة، ويسقط تلقائياً إلى .bak عند تلف الأساسي، فيخفي تلف
    المرشّح نفسه عن _ledger_state.
    """
    return isinstance(value, dict) and isinstance(value.get("items"), dict)


def _validate_top_level(expected_type):
    def validator(value):
        return isinstance(value, expected_type)

    return validator


STATE_LEDGERS = (
    ("failed_queue.json", lambda: FAILED_QUEUE_FILE, list, _validate_failed_queue),
    ("upload_receipts.json", lambda: UPLOAD_RECEIPTS_FILE, dict, _validate_receipts_store),
    ("pages.json", lambda: PAGES_FILE, list, _validate_top_level(list)),
    ("accounts.json", lambda: ACCOUNTS_FILE, list, _validate_accounts),
    ("state.json", lambda: STATE_FILE, dict, _validate_top_level(dict)),
    ("channel_video_index.json", lambda: CHANNEL_INDEX_FILE, dict, _validate_top_level(dict)),
    ("rights_manifest.json", lambda: RIGHTS_MANIFEST_FILE, dict, _validate_rights_manifest),
)


def _ledger_state(path, expected_type, validator=None):
    """ok / backup_ok / corrupt / missing — بلا تعديل أي ملف."""
    if not os.path.exists(path):
        return "missing"
    check = validator or _validate_top_level(expected_type)
    for index, candidate in enumerate([path] + [f"{path}.bak{i}" for i in range(1, 4)]):
        try:
            with open(candidate, "r", encoding="utf-8") as source:
                value = json.load(source)
        except (OSError, ValueError):
            continue
        try:
            valid = bool(check(value))
        except Exception:
            continue
        if valid:
            return "ok" if index == 0 else "backup_ok"
    return "corrupt"


def repair_state_files(*, dry_run=False):
    """يعزل ملفات الحالة التالفة التي تمنع الإقلاع، مع الاحتفاظ بنسخة منها.

    التطبيق يتوقف عمداً عند تلف سجل حرج (منعاً لإعادة رفع مكررة)، لكن بلا
    مخرج كان المستخدم أمامه خيار واحد: حذف الملف يدوياً وفقدان سجل الإيصالات.
    """
    actions = []
    for name, path_getter, expected_type, validator in STATE_LEDGERS:
        path = os.fspath(path_getter())
        state = _ledger_state(path, expected_type, validator)
        if state == "corrupt":
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = f"{path}.corrupt-{stamp}"
            action = {"file": name, "action": "quarantine", "target": target}
            if not dry_run:
                try:
                    os.replace(path, target)
                except OSError as error:
                    action = {"file": name, "action": "failed", "error": str(error)}
            actions.append(action)
        elif state == "backup_ok":
            actions.append({"file": name, "action": "restore_from_backup"})
    return actions


def _repair_state_cli():
    actions = repair_state_files()
    if not actions:
        print("كل ملفات الحالة سليمة؛ لا شيء لعزله.")
        return 0
    failed = False
    for action in actions:
        if action["action"] == "quarantine":
            print(f"عُزل {action['file']} → {os.path.basename(action['target'])}")
            print("  راجع النسخة قبل الحذف؛ الملف الأصلي لم يعد موجوداً.")
        elif action["action"] == "restore_from_backup":
            print(f"سُيستعاد {action['file']} تلقائياً من نسخته الاحتياطية عند الإقلاع.")
        else:
            failed = True
            print(f"تعذر عزل {action['file']}: {action.get('error', '')}")
    if any(action["file"] == "upload_receipts.json" for action in actions):
        print(
            "تنبيه: عزل upload_receipts.json يُلغي سجل منع إعادة الرفع. "
            "لا ترفع مصدراً قديماً قبل مراجعة YouTube Studio."
        )
    if any(action["file"] == "rights_manifest.json" for action in actions):
        print(
            "تنبيه: عزل rights_manifest.json يُلغي سجل الحقوق. "
            "لا ترفع مصدراً قديماً قبل مراجعة النسخة المعزولة وإعادة إقرار الحقوق."
        )
    return 2 if failed else 0


def gui_main():
    root = tk.Tk()
    try:
        App(root)
    except Exception as error:
        logging.exception("تعذر بدء الواجهة")
        try:
            messagebox.showerror(
                "تعذر بدء التشغيل",
                f"{error}\n\nقد يكون أحد ملفات الحالة تالفاً. شغّل الأمر:\n"
                "python fb_youtube_uploader_v49_pro.py --repair-state\n"
                "ثم أعد فتح البرنامج. النسخة التالفة تُحفظ باسم .corrupt-* للمراجعة.",
                parent=root,
            )
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass
        return 2
    root.mainloop()
    return 0


# ════════════════════════════════════════════════════
# إعادة عنونة المرفوع بعناوين عدّادات/واجهة (4.49.52)
# ════════════════════════════════════════════════════
_CAPTION_KEYS = ("caption", "source_caption", "description", "desc",
                 "source_title", "original_title", "title_hint")


def _record_caption(record):
    """أول تسمية مصدر غير عامة محفوظة في سجل، أو فارغة."""
    for key in _CAPTION_KEYS:
        value = str(record.get(key) or "").strip()
        if value and not is_generic_title(value):
            return value
    return ""


def _history_paths(history_path=None):
    path = str(history_path or HISTORY_FILE)
    # Oldest backup first so latest record wins; rotation must not hide
    # unretitled counter uploads from the tool.
    return [f"{path}.bak{i}" for i in (3, 2, 1)] + [path]


def _clean_print(value, limit=300):
    text = redact_sensitive_text(str(value or ""))
    text = "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in text)
    return text[:limit]


def find_counter_title_uploads(history_path=None):
    """يمسح history.jsonl عن مرفوعات بعنوان عام/عدّاد.

    يعيد قائمة dicts: youtube_id, title, url, page, account, caption
    (من أي حقل تسمية محفوظ في السجل نفسه). أحدث سجل لكل youtube_id
    يفوز في العنوان والحالة، فإعادة عنونة مسجلة لاحقاً تخرج الفيديو
    من القائمة؛ لكن سجلاً مكرراً لاحقاً بلا تسمية لا يمحو تسمية
    سجل سابق للفيديو نفسه.
    """
    latest = {}
    captions = {}
    for path in _history_paths(history_path):
        try:
            source = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with source:
            for line in source:
                try:
                    record = json.loads(line)
                except (ValueError, TypeError, RecursionError):
                    continue
                if not isinstance(record, dict):
                    continue
                youtube_id = str(record.get("youtube_id") or "").strip()
                if not youtube_id or not re.fullmatch(r"[A-Za-z0-9_-]{3,20}", youtube_id):
                    continue
                if str(record.get("status") or "").strip().lower() not in ("uploaded", "retitled", "uploaded_reconciled"):
                    continue
                latest[youtube_id] = record
                caption = _record_caption(record)
                if caption:
                    captions[youtube_id] = caption
    found = []
    for youtube_id, record in latest.items():
        title = str(record.get("title") or "")
        if str(record.get("status")).strip().lower() == "retitled":
            continue
        if not is_generic_title(title):
            continue
        found.append({
            "youtube_id": youtube_id,
            "title": title,
            "url": str(record.get("url") or ""),
            "page": str(record.get("page") or ""),
            "account": str(record.get("account") or ""),
            "caption": captions.get(youtube_id, ""),
        })
    return found


def _retitle_candidate(item):
    """عنوان مقترح من التسمية المحفوظة فقط؛ فارغ إن لا تسمية صالحة.

    لا يُخترع عنوان أبداً: بلا تسمية مصدر محفوظة يُتخطى الفيديو.
    """
    caption = redact_sensitive_text(str(item.get("caption") or "")).strip()
    if not caption:
        return ""
    line = pick_caption_line(caption) or caption
    title = prepare_public_title(line, (item.get("page", ""),))
    if not title or is_generic_title(title):
        return ""
    return normalize_youtube_title(title)


def _validated_explicit_title(raw_title, page=""):
    """عنوان معتمد صراحة بعد نفس تحقق العناوين العامة؛ فارغ إن عام."""
    title = prepare_public_title(str(raw_title or "").strip(), (page,))
    if not title or is_generic_title(title):
        return ""
    return normalize_youtube_title(title)


def _load_retitle_titles_file(path):
    """يقرأ ملف عناوين معتمدة صراحة: JSON object {youtube_id: title}.

    أي خلل (ملف مفقود، JSON غير صالح، ليس object، عنوان غير نصي أو
    فارغ أو عام) يرفع ValueError برسالة نظيفة قبل لمس يوتيوب —
    العناوين التي قدّمها المستخدم ووافق عليها هي ما يجعل الأداة
    قابلة للتطبيق على المرفوعات القديمة بلا تسمية محفوظة.
    """
    try:
        if os.path.getsize(path) > 1_000_000:
            raise ValueError("ملف العناوين المعتمدة كبير جداً (الحد 1MB).")
        with open(path, encoding="utf-8-sig") as source:
            data = json.load(source)
    except OSError as error:
        raise ValueError(
            f"تعذر قراءة ملف العناوين المعتمدة: {error.strerror or error}"
        ) from None
    except (ValueError, UnicodeError) as error:
        raise ValueError(
            f"ملف العناوين المعتمدة ليس JSON صالحاً: {error}"
        ) from None
    if not isinstance(data, dict):
        raise ValueError(
            "ملف العناوين المعتمدة يجب أن يكون JSON object بصيغة "
            '{"youtube_id": "العنوان"} لا قائمة أو قيمة مفردة.'
        )
    titles = {}
    for youtube_id, raw_title in data.items():
        video_id = str(youtube_id or "").strip()
        if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{3,20}", video_id) \
                or video_id in titles or not isinstance(raw_title, str) \
                or not raw_title.strip():
            raise ValueError(
                "ملف العناوين المعتمدة يحتوي مدخلاً غير صالح "
                f"({youtube_id!r}): العنوان يجب أن يكون نصاً غير فارغ."
            )
        if not _validated_explicit_title(raw_title):
            raise ValueError(
                f"العنوان المعتمد للفيديو {video_id} عام/عدّاد "
                f"({raw_title.strip()!r})؛ لن يُطبَّق شيء. "
                "اكتب عنواناً حقيقياً أو احذف المدخل."
            )
        titles[video_id] = raw_title.strip()
    return titles


_read_confirmation = read_confirmation

# علامات فحص الوجود على يوتيوب في محاكاة إعادة العنونة (قراءة فقط).
_YOUTUBE_MARK_COUNTER = "موجود بعنوان عدّاد"
_YOUTUBE_MARK_MISSING = "محذوف أو غير موجود"
_YOUTUBE_MARK_GOOD = "عنوانه الحالي جيد"
_YOUTUBE_MARK_UNKNOWN = "غير مؤكد"


def _retitle_client_resolver(youtube):
    """يعيد دالة client_for(account) -> (client, error) مخزّنة لكل حساب.

    الحقن للاختبار: youtube قد يكون عميلاً واحداً، أو dict
    {account: client}، أو callable(account) يعيد عميلاً أو
    (client, error). بلا حقن يُبنى عميل حقيقي لكل حساب بلا تفاعل
    (allow_interactive=False) فلا يفتح متصفح تفويض أبداً.
    """
    clients = {}
    state = {"default_account": None}

    def client_for(account):
        key = str(account or "").strip()
        if not key and youtube is None:
            if state["default_account"] is None:
                settings = build_cli_settings(_reload_config_fresh())
                state["default_account"] = str(
                    settings.get("account") or "")
            key = state["default_account"]
        if key in clients:
            return clients[key]
        if isinstance(youtube, dict):
            client = youtube.get(key) or youtube.get("")
            result = (client, "" if client else
                      f"لا عميل يوتيوب للحساب {key or 'الافتراضي'}")
        elif callable(youtube):
            produced = youtube(key)
            if isinstance(produced, tuple):
                client = produced[0] if produced else None
                error = str(produced[1]) if len(produced) > 1 else ""
                result = (client, error)
            else:
                result = (produced, "" if produced else
                          f"لا عميل يوتيوب للحساب {key or 'الافتراضي'}")
        elif youtube is not None:
            result = (youtube, "")
        else:
            result = get_youtube(key, allow_interactive=False)
        clients[key] = result
        return result

    return client_for


def _check_counter_titles_on_youtube(items, youtube, print_fn):
    """فحص وجود قراءةً فقط: videos.list بدفعات 50 لكل حساب.

    يعيد {youtube_id: علامة}. أي تعذر (لا تفويض، خطأ شبكة/حصة)
    يجعل عناصر ذلك الحساب «غير مؤكد» مع ملاحظة عربية واضحة، ولا
    يُسقط القائمة أبداً — المحاكاة تبقى مفيدة من السجل وحده.
    لا تحديث ولا حذف: list فقط.
    """
    marks = {}
    client_for = _retitle_client_resolver(youtube)
    by_account = {}
    for item in items:
        by_account.setdefault(
            str(item.get("account") or "").strip(), []).append(item)
    for account, account_items in by_account.items():
        try:
            client, error = client_for(account)
        except Exception as exc:  # بناء العميل نفسه قد يفشل
            client, error = None, str(exc)
        if not client:
            for item in account_items:
                marks[item["youtube_id"]] = _YOUTUBE_MARK_UNKNOWN
            print_fn(
                "ملاحظة: تعذر فحص الوجود على يوتيوب"
                + (f" للحساب {account}" if account else "")
                + f" ({redact_sensitive_text(str(error or 'لا تفويض'))})؛"
                " القائمة من السجل فقط لهذه العناصر.")
            continue
        ids = [item["youtube_id"] for item in account_items]
        for start in range(0, len(ids), 50):
            chunk = ids[start:start + 50]
            try:
                response = client.videos().list(
                    part="snippet", id=",".join(chunk)).execute()
                found = {}
                if isinstance(response, dict):
                    for entry in response.get("items") or []:
                        if isinstance(entry, dict) and entry.get("id"):
                            snippet = entry.get("snippet") or {}
                            found[str(entry["id"])] = str(
                                snippet.get("title") or "")
            except Exception as exc:
                for video_id in chunk:
                    marks[video_id] = _YOUTUBE_MARK_UNKNOWN
                print_fn(
                    "ملاحظة: تعذر فحص الوجود على يوتيوب"
                    + (f" للحساب {account}" if account else "")
                    + f" ({redact_sensitive_text(str(exc))})؛"
                    " القائمة من السجل فقط لهذه العناصر.")
                for rest in ids[start + 50:]:
                    marks[rest] = _YOUTUBE_MARK_UNKNOWN
                break
            for video_id in chunk:
                if video_id not in found:
                    marks[video_id] = _YOUTUBE_MARK_MISSING
                elif not found[video_id].strip():
                    marks[video_id] = _YOUTUBE_MARK_UNKNOWN
                elif is_generic_title(found[video_id]):
                    marks[video_id] = _YOUTUBE_MARK_COUNTER
                else:
                    marks[video_id] = _YOUTUBE_MARK_GOOD
    return marks


def run_history_report(print_fn=print, history_path=None):
    """تقرير نظافة السجل: قراءة فقط، بلا أي تعديل على history.jsonl.

    أعداد حسب الحالة، مرفوعات بعناوين عدّادات ما تزال في السجل،
    تكرارات youtube_id، وأقدم/أحدث طابع زمني. سطور تالفة تُعدّ
    ولا تُسقط التقرير.
    """
    path = history_path or HISTORY_FILE
    if not os.path.exists(path):
        print_fn(f"لا ملف سجل بعد ({path})؛ لا شيء للإبلاغ عنه.")
        return 0
    total = malformed = 0
    status_counts = {}
    id_counts = {}
    # أحدث (حالة، عنوان) لكل youtube_id لعدّ عناوين العدّادات في
    # المرور نفسه، بنفس دلالات find_counter_title_uploads تماماً:
    # الحالات uploaded/retitled/uploaded_reconciled فقط، والأحدث
    # يفوز فإعادة عنونة لاحقة تُخرج الفيديو من العدّ.
    latest_counter = {}
    oldest = newest = None  # (datetime naive UTC, النص الأصلي)
    for candidate in _history_paths(path):
        try:
            source = open(candidate, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with source:
            for line in source:
                if not line.strip():
                    continue
                total += 1
                try:
                    record = json.loads(line)
                except (ValueError, TypeError, RecursionError):
                    malformed += 1
                    continue
                if not isinstance(record, dict):
                    malformed += 1
                    continue
                raw_status = record.get("status")
                status = (raw_status.strip() if isinstance(raw_status, str)
                          else "") or "(بلا حالة)"
                status = _clean_print(status, 80)
                status_counts[status] = status_counts.get(status, 0) + 1
                raw_id = record.get("youtube_id")
                youtube_id = raw_id.strip() if isinstance(raw_id, str) else ""
                if youtube_id and re.fullmatch(
                        r"[A-Za-z0-9_-]{3,20}", youtube_id):
                    id_counts[youtube_id] = id_counts.get(youtube_id, 0) + 1
                counter_id = str(record.get("youtube_id") or "").strip()
                counter_status = str(
                    record.get("status") or "").strip().lower()
                if counter_id and re.fullmatch(
                        r"[A-Za-z0-9_-]{3,20}", counter_id) \
                        and counter_status in (
                            "uploaded", "retitled",
                            "uploaded_reconciled"):
                    latest_counter[counter_id] = (
                        counter_status,
                        str(record.get("title") or ""))
                raw_ts = record.get("ts")
                raw_ts = raw_ts.strip() if isinstance(raw_ts, str) else ""
                if raw_ts:
                    try:
                        parsed = datetime.fromisoformat(
                            raw_ts.replace("Z", "+00:00"))
                    except ValueError:
                        parsed = None
                    if parsed is not None:
                        if parsed.tzinfo is not None:
                            parsed = parsed.astimezone(
                                timezone.utc).replace(tzinfo=None)
                        if oldest is None or parsed < oldest[0]:
                            oldest = (parsed, raw_ts)
                        if newest is None or parsed > newest[0]:
                            newest = (parsed, raw_ts)
    counter = sum(
        1 for counter_status, title in latest_counter.values()
        if counter_status != "retitled" and is_generic_title(title))
    duplicates = {vid: count for vid, count in id_counts.items()
                  if count > 1}
    extra = sum(count - 1 for count in duplicates.values())
    print_fn(f"تقرير السجل ({_clean_print(path, 200)}) — قراءة فقط:")
    print_fn(f"- إجمالي السطور: {total}"
             + (f" (منها {malformed} تالفة)" if malformed else ""))
    for status in sorted(status_counts)[:50]:
        print_fn(f"- الحالة {status}: {status_counts[status]}")
    print_fn(f"- مرفوعات بعناوين عدّادات/واجهة ما تزال في السجل: {counter}")
    print_fn(f"- معرفات يوتيوب مكررة: {len(duplicates)}"
             f" ({extra} سجلاً زائداً)")
    if duplicates:
        shown = sorted(duplicates)[:10]
        print_fn("  أمثلة: " + "، ".join(
            f"{_clean_print(vid, 32)}×{duplicates[vid]}" for vid in shown)
            + ("…" if len(duplicates) > len(shown) else ""))
    print_fn(f"- أقدم سجل: {_clean_print(oldest[1], 80) if oldest else '—'}")
    print_fn(f"- أحدث سجل: {_clean_print(newest[1], 80) if newest else '—'}")
    return 0


def run_retitle_counter_titles(apply=False, youtube=None, input_fn=None,
                               print_fn=print, history_path=None,
                               titles_file=None, youtube_check=True):
    """قائمة دقيقة بالمرفوع بعناوين عدّادات؛ التطبيق بتأكيد صريح فقط.

    الافتراضي محاكاة عرض فقط. في المحاكاة يُفحص الوجود على يوتيوب
    قراءةً فقط (videos.list بدفعات 50) إن توفر التفويض، فيُعلَّم كل
    عنصر: موجود بعنوان عدّاد/محذوف أو غير موجود/عنوانه الحالي جيد،
    مع أعداد ملخصة؛ --no-youtube-check يتخطى الفحص، وتعذّر التفويض
    يتراجع بملاحظة عربية ولا يُسقط القائمة. --apply وحده لا يكفي:
    يلزم تأكيد تفاعلي
    بكتابة «نعم» بعد عرض القائمة والعناوين المقترحة ومصدر كل عنوان.
    العنوان الجديد من تسمية المصدر المحفوظة، أو من عنوان معتمد
    صراحة في ملف --retitle-titles-file (يمر بنفس التحقق)؛ بلا أيٍّ
    منهما يُتخطى مع السبب ولا يُخترع عنوان أبداً.

    قبل أي تحديث يُجلب العنوان الحالي من يوتيوب: إن لم يكن عاماً
    يُتخطى الفيديو فلا يُستبدل عنوان جيد أبداً. لكل حساب عميله.
    رمز الخروج صفر فقط إن نجح كل قابل للتطبيق (أو محاكاة/لا شيء)؛
    أي فشل أو تخطٍّ لعنوان حالي جيد أو تعذر تسجيل يجعله غير صفر.
    """
    explicit_titles = {}
    if titles_file:
        try:
            explicit_titles = _load_retitle_titles_file(titles_file)
        except ValueError as error:
            print_fn(f"خطأ: {error}")
            return 2
    items = find_counter_title_uploads(history_path)
    if not items:
        print_fn("لا فيديوهات مرفوعة بعناوين عدّادات/واجهة في السجل.")
        return 0
    plan = []
    for item in items:
        raw_explicit = explicit_titles.get(item["youtube_id"])
        if raw_explicit is not None:
            candidate = _validated_explicit_title(
                raw_explicit, item.get("page", ""))
            if not candidate:
                print_fn(
                    f"خطأ: العنوان المعتمد للفيديو {item['youtube_id']} "
                    "صار عاماً بعد تجريد إشارات المصدر؛ لن يُطبَّق شيء.")
                return 2
            origin = "عنوان معتمد صراحة من ملف العناوين"
        else:
            candidate = _retitle_candidate(item)
            origin = "من تسمية المصدر المحفوظة" if candidate else ""
        plan.append((item, candidate, origin))
    marks = {}
    if not apply and youtube_check:
        marks = _check_counter_titles_on_youtube(items, youtube, print_fn)
    for item, candidate, origin in plan:
        account = f" | الحساب: {_clean_print(item['account'], 80)}" if item["account"] else ""
        mark = marks.get(item["youtube_id"])
        print_fn(f"- {item['youtube_id']} | الحالي: {item['title']!r} | "
                 f"المصدر: {_clean_print(item['url'], 200) or '—'}{account} | "
                 + (f"المقترح ({origin}): {candidate}" if candidate
                    else "يُتخطى: لا تسمية مصدر محفوظة ولا عنوان معتمد")
                 + (f" | يوتيوب: {mark}" if mark else ""))
    unmatched = sorted(set(explicit_titles)
                       - {item["youtube_id"] for item in items})
    if unmatched:
        print_fn("تحذير: عناوين معتمدة لمعرفات غير موجودة في قائمة "
                 f"العدّادات (لن تُطبَّق): {', '.join(unmatched)}")
    actionable = [(item, c, origin) for item, c, origin in plan if c]
    if not apply:
        summary = ""
        if marks:
            counts = {mark: list(marks.values()).count(mark) for mark in (
                _YOUTUBE_MARK_COUNTER, _YOUTUBE_MARK_MISSING,
                _YOUTUBE_MARK_GOOD, _YOUTUBE_MARK_UNKNOWN)}
            summary = (" فحص يوتيوب: "
                       f"{counts[_YOUTUBE_MARK_COUNTER]} موجود بعنوان عدّاد، "
                       f"{counts[_YOUTUBE_MARK_MISSING]} محذوف أو غير موجود، "
                       f"{counts[_YOUTUBE_MARK_GOOD]} عنوانه الحالي جيد"
                       + (f"، {counts[_YOUTUBE_MARK_UNKNOWN]} غير مؤكد"
                          if counts[_YOUTUBE_MARK_UNKNOWN] else "")
                       + ".")
        elif not youtube_check:
            summary = " (بلا فحص يوتيوب)."
        print_fn(f"محاكاة فقط: {len(actionable)} قابلاً لإعادة العنونة من "
                 f"{len(items)}.{summary} أعد التشغيل مع --apply للتطبيق.")
        return 0
    if not actionable:
        print_fn("لا شيء قابلاً للتطبيق.")
        return 0
    try:
        answer = (input_fn or _read_confirmation)(
            f"سيُعاد عنونة {len(actionable)} فيديو على يوتيوب فعلياً "
            f"(كلفة تقريبية {len(actionable) * 51} وحدة حصة). "
            "اكتب «نعم» أو yes للتأكيد: ")
    except (EOFError, KeyboardInterrupt):
        print_fn("أُلغي — لم يُغيَّر شيء.")
        return 0
    if str(answer or "").strip().lower() not in ("نعم", "yes"):
        print_fn("أُلغي — لم يُغيَّر شيء.")
        return 0

    client_for = _retitle_client_resolver(youtube)

    done = failed = skipped_good = unrecorded = 0
    for item, candidate, origin in actionable:
        try:
            client, error = client_for(item.get("account", ""))
            if not client:
                raise RuntimeError(error or "تعذر ربط يوتيوب")
            current = client.videos().list(
                part="snippet", id=item["youtube_id"]).execute()
            found_items = current.get("items") \
                if isinstance(current, dict) else None
            if not found_items:
                failed += 1
                print_fn(f"فشل {item['youtube_id']}: لم يُعثر على الفيديو "
                         "على يوتيوب (قائمة النتائج فارغة)؛ لم يُغيَّر شيء.")
                continue
            entry = found_items[0] if isinstance(found_items[0], dict) else {}
            if str(entry.get("id") or "") != item["youtube_id"]:
                failed += 1
                print_fn(f"فشل {item['youtube_id']}: رد يوتيوب لفيديو مختلف؛ لم يُغيَّر شيء.")
                continue
            snippet = entry.get("snippet") or {}
            current_title = str(snippet.get("title") or "")
            if not current_title.strip():
                failed += 1
                print_fn(f"فشل {item['youtube_id']}: عنوان حالي مفقود في الرد؛ لم يُغيَّر شيء.")
                continue
            if not is_generic_title(current_title):
                skipped_good += 1
                print_fn(f"تُخطي {item['youtube_id']}: عنوانه الحالي على "
                         f"يوتيوب جيد أصلاً ({current_title!r})؛ "
                         "لن يُستبدل عنوان جيد.")
                continue
            # حقول snippet القابلة للكتابة فقط؛ لا صور مصغّرة ولا
            # حقول للقراءة فقط تُعاد إلى يوتيوب.
            new_snippet = {"title": candidate}
            for field in ("description", "tags", "categoryId",
                          "defaultLanguage", "defaultAudioLanguage"):
                if field in snippet and snippet[field] not in (None, ""):
                    value = snippet[field]
                    new_snippet[field] = list(value) \
                        if isinstance(value, list) else value
            if isinstance(new_snippet.get("tags"), str):
                new_snippet.pop("tags", None)
            client.videos().update(
                part="snippet",
                body={"id": item["youtube_id"], "snippet": new_snippet},
            ).execute()
        except Exception as error:
            failed += 1
            print_fn(f"فشل {item['youtube_id']}: "
                     f"{redact_sensitive_text(str(error))}")
            continue
        try:
            saved = append_history({
                "source_id": "", "url": item["url"], "page": item["page"],
                "title": candidate, "account": item["account"],
                "caption": item.get("caption", ""),
                "youtube_id": item["youtube_id"], "status": "retitled",
                "previous_title": item["title"],
                "title_origin": origin,
            })
        except Exception:
            saved = False
        if not saved:
            unrecorded += 1
            print_fn(f"تحذير {item['youtube_id']}: غُيّر العنوان على يوتيوب "
                     f"إلى {candidate!r} لكن تعذر تسجيل ذلك في "
                     "history.jsonl؛ تحقق يدوياً قبل أي إعادة تشغيل.")
            continue
        done += 1
        print_fn(f"أُعيدت عنونة {item['youtube_id']} ← {candidate}")
    print_fn(f"اكتمل: أُعيدت عنونة {done} من {len(actionable)}"
             + (f"، فشل {failed}" if failed else "")
             + (f"، تُخطي لعنوان حالي جيد {skipped_good}"
                if skipped_good else "")
             + (f"، غُيّر ولم يُسجَّل {unrecorded}" if unrecorded else "")
             + ".")
    return 0 if not (failed or skipped_good or unrecorded) else 1


def main(argv=None):
    # طرفية Windows افتراضياً cp1252: أعد التهيئة قبل أن يطبع argparse
    # --version/--help (العربية و"→" تُسقطان التطبيق بـ UnicodeEncodeError).
    reconfigure_std_streams_utf8()
    parser = argparse.ArgumentParser(
        prog="fb-youtube-uploader",
        description="أداة سطح مكتب لمراجعة ورفع الفيديوهات، مع وضع CLI اختياري.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"FB → YouTube Uploader v{__version__} PRO",
    )
    parser.add_argument("--cli", action="store_true", help="تشغيل وضع المراقبة في الطرفية")
    parser.add_argument("--once", action="store_true", help="معالجة دورة واحدة ثم التوقف؛ يتطلب --cli")

    parser.add_argument("--dry-run", action="store_true", help="محاكاة دون رفع؛ يتطلب --cli")
    parser.add_argument(
        "--dry-run-limit", type=int, default=None, metavar="N",
        help="حد عناصر المحاكاة (الافتراضي من SETTINGS.DRY_RUN_LIMIT = 10؛ 0 = بلا حد)",
    )
    parser.add_argument(
        "--bridge-autostart", choices=("on", "off"), default=None,
        help="تشغيل الجسر تلقائياً عند تسجيل الدخول إلى Windows (on/off)",
    )
    parser.add_argument("--preflight", action="store_true", help="فحص كل متطلبات التشغيل دون سحب أو رفع")
    parser.add_argument(
        "--bridge",
        action="store_true",
        help="تشغيل جسر التقارير المحلي وحده في المقدمة (يتطلب رمزاً قوياً في [BRIDGE])",
    )
    parser.add_argument(
        "--bridge-autostart-run",
        action="store_true",
        help=("وضع مفتاح Run عند تسجيل الدخول: يشغّل الجسر وحده فقط إن كان "
              "BRIDGE.ENABLED وBRIDGE.AUTOSTART مفعّلين معاً، وإلا يخرج بهدوء"),
    )
    parser.add_argument(
        "--retitle-counter-titles", action="store_true",
        help="عرض المرفوع بعناوين عدّادات/واجهة من السجل (محاكاة افتراضياً)",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="مع --retitle-counter-titles: تطبيق فعلي بعد تأكيد تفاعلي",
    )
    parser.add_argument(
        "--retitle-titles-file", default=None, metavar="PATH",
        help=("مع --retitle-counter-titles: ملف JSON بعناوين معتمدة صراحة "
              '{"youtube_id": "العنوان"} للمرفوعات بلا تسمية محفوظة'),
    )
    parser.add_argument(
        "--no-youtube-check", action="store_true",
        help=("مع محاكاة --retitle-counter-titles: تخطي فحص الوجود "
              "القراءة-فقط على يوتيوب والاكتفاء بقائمة السجل"),
    )
    parser.add_argument(
        "--history-report", action="store_true",
        help=("تقرير نظافة السجل قراءةً فقط: أعداد حسب الحالة، "
              "عناوين عدّادات متبقية، تكرارات، أقدم/أحدث سجل"),
    )
    parser.add_argument(
        "--repair-state",
        action="store_true",
        help="عزل ملفات الحالة التالفة (نسخة .corrupt-*) حتى تعمل الواجهة من جديد",
    )
    args = parser.parse_args(argv)
    if args.bridge_autostart and (args.bridge or args.bridge_autostart_run
                                  or args.cli or args.once or args.dry_run
                                  or args.preflight or args.repair_state
                                  or args.retitle_counter_titles):
        parser.error("--bridge-autostart cannot be combined with other modes")
    if args.bridge_autostart_run and (args.bridge or args.cli or args.once
                                      or args.dry_run or args.preflight
                                      or args.repair_state
                                      or args.retitle_counter_titles):
        parser.error("--bridge-autostart-run cannot be combined with other modes")
    if args.apply and not args.retitle_counter_titles:
        parser.error("--apply requires --retitle-counter-titles")
    if args.retitle_titles_file and not args.retitle_counter_titles:
        parser.error("--retitle-titles-file requires --retitle-counter-titles")
    if args.no_youtube_check and not args.retitle_counter_titles:
        parser.error("--no-youtube-check requires --retitle-counter-titles")
    if args.no_youtube_check and args.apply:
        parser.error("--no-youtube-check is for the dry-run listing; "
                     "--apply always checks the current title")
    if args.history_report and (
            args.cli or args.once or args.dry_run or args.preflight
            or args.bridge or args.bridge_autostart
            or args.bridge_autostart_run or args.repair_state
            or args.retitle_counter_titles):
        parser.error("--history-report cannot be combined with other modes")
    if args.retitle_counter_titles and (args.cli or args.once or args.preflight
                                        or args.bridge or args.repair_state
                                        or args.bridge_autostart
                                        or args.bridge_autostart_run
                                        or args.history_report):
        parser.error("--retitle-counter-titles cannot be combined with other modes")
    if args.dry_run_limit is not None and not args.dry_run:
        parser.error("--dry-run-limit requires --dry-run")
    if args.dry_run_limit is not None and args.dry_run_limit < 0:
        parser.error("--dry-run-limit must be 0 or greater")
    if args.bridge and (args.cli or args.once or args.dry_run or args.preflight or args.repair_state):
        parser.error("--bridge cannot be combined with --cli, --once, --dry-run, --preflight, or --repair-state")
    if args.repair_state and (args.cli or args.once or args.dry_run or args.preflight):
        parser.error("--repair-state cannot be combined with --cli, --once, --dry-run, or --preflight")
    if args.preflight and (args.cli or args.once or args.dry_run):
        parser.error("--preflight cannot be combined with --cli, --once, or --dry-run")
    if (args.dry_run or args.once) and not args.cli:
        parser.error("--dry-run and --once require --cli")
    if args.retitle_counter_titles:
        if not args.apply:
            return run_retitle_counter_titles(
                apply=False, titles_file=args.retitle_titles_file,
                youtube_check=not args.no_youtube_check)
        try:
            lock = AutomationRunLock(
                os.path.join(APP_DIRECTORY, ".automation.lock")).acquire()
        except AutomationAlreadyRunning:
            print("عملية أتمتة أخرى تعمل؛ أعد المحاولة بعد انتهائها.")
            return 2
        try:
            return run_retitle_counter_titles(
                apply=True, titles_file=args.retitle_titles_file,
                youtube_check=True)
        finally:
            lock.release()
    if args.history_report:
        return run_history_report()
    if args.bridge_autostart:
        return run_bridge_autostart_cli(args.bridge_autostart)
    if args.repair_state:
        return _repair_state_cli()
    if args.bridge_autostart_run:
        return run_bridge_autostart_run_cli()
    if args.bridge:
        return run_bridge_cli()
    if args.preflight:
        return run_cli(preflight_only=True)
    if args.cli:
        return run_cli(dry_run=args.dry_run, once=args.once,
                       dry_run_limit=args.dry_run_limit)
    return gui_main()


if __name__ == "__main__":
    os.chdir(APP_DIRECTORY)
    sys.exit(main())
