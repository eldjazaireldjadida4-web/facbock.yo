"""bridge.py — واجهة محلية آمنة للتقارير والتحكم المحدود (4.49.47).

خادم JSON صغير بالمكتبة القياسية فقط، يستمع على 127.0.0.1 حصراً افتراضياً
ليقف خلف ``tailscale serve`` الذي يقدّمه عبر HTTPS على اسم MagicDNS.
لا يستورد الملف الرئيسي إطلاقاً: الحالة والإجراءات تأتي عبر callbacks
يمرّرها التطبيق، فتبقى الوحدة قابلة للاختبار وحدها ولا تكسر عقد
استيراد الاختبارات.

حدود الأمان (مقصودة ولا تُوسَّع دون قرار صريح):
- لا بدء بلا رمز قوي (24 محرفاً فأكثر، ASCII قابل للطباعة بلا مسافات)؛
  الرمز يُفحص في كل طلب بمقارنة ثابتة الزمن على بايتات UTF-8، ولا
  يُسجَّل في السجلات أبداً.
- لا نقطة رفع حي، ولا كتابة إعدادات، ولا تحكم ببوابة الحقوق، ولا قراءة
  أو كتابة ملفات، ولا تنفيذ أوامر. الإجراء الوحيد المؤثر هو دورة محاكاة
  (dry-run) قسرية من جهة الخادم وفحص جاهزية للقراءة.
- التقارير تُنقّح من الأسرار قبل الحفظ والتقديم، وعددها وحجمها محدودان.
- محاولات رمز خاطئة متكررة تُخنق مؤقتاً (429 للمحاولات الخاطئة فقط)؛
  طلب بالرمز الصحيح لا يُقفل أبداً بسبب محاولات غيره (تدقيق 4.49.46، M1).
- لكل اتصال مهلة زمنية وعدد الخيوط محدود، فالاتصالات البطيئة قبل
  المصادقة لا تستنزف الخادم (M2). جسم HTTP شاذ (طول مفرط/سالب/غير رقمي
  أو ترميز مجزأ) يُرفض ويُغلق الاتصال فلا تُفسَّر بقاياه طلباً تالياً (M3).
- بين كل دورتي محاكاة عبر الجسر فترة تهدئة؛ المحاكاة ليست بلا آثار
  (تنزيل وتجهيز وحصص وقوائم) وإن لم ترفع شيئاً (M4).
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import math
import os
import re
import secrets
import socket
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from file_security import restrict_file_permissions
from safe_logging import redact_sensitive_text

DEFAULT_PORT = 8765
MIN_TOKEN_LENGTH = 24
MAX_REPORTS = 20
MAX_REPORT_VIDEOS = 100
MAX_BODY_BYTES = 16 * 1024
# فترة تهدئة بين دورتي محاكاة عبر الجسر: المحاكاة تنزّل وتجهّز وتستهلك
# حصص Gemini وتعدّل قوائم الانتظار والمشاهدة وإن لم ترفع شيئاً (M4).
DRY_RUN_COOLDOWN_SECONDS = 600
# مهلة لكل اتصال: طلب جزئي متعثر (slow-loris) يُقطع بعدها (M2).
CONNECTION_TIMEOUT_SECONDS = 10.0
_MAX_CONNECTIONS = 32
_AUTH_FAILURE_LIMIT = 5
_AUTH_LOCKOUT_SECONDS = 60.0
_MAX_TEXT = 500
_CONTENT_LENGTH_RE = re.compile(r"^[0-9]+$")

_ROUTES = {
    "/status": {"GET"},
    "/reports": {"GET"},
    "/reports/latest": {"GET"},
    "/actions/preflight": {"POST"},
    "/actions/dry-run": {"POST"},
}


def generate_token() -> str:
    """رمز عشوائي تشفيرياً (43 محرفاً) يُعرض مرة واحدة عند التوليد."""
    return secrets.token_urlsafe(32)


def token_charset_ok(token: object) -> bool:
    """الرمز صالح فقط إن كان ASCII قابلاً للطباعة بلا مسافات أو تحكم.

    رمز عربي مكتوب يدوياً كان يعطّل الجسر (مقارنة نصية غير ASCII ترفع
    TypeError في hmac)؛ الآن يُرفض عند الحفظ برسالة واضحة بدل خادم مكسور.
    """
    text = str(token or "")
    return bool(text) and all(0x21 <= ord(char) <= 0x7E for char in text)


def is_loopback_peer(address: object) -> bool:
    """عنوان الطرف المتصل عنوان loopback فعلاً (127.0.0.0/8 أو ::1).

    دفاع في العمق (تدقيق 4.49.58): الخادم يرتبط بـ127.0.0.1 أصلاً
    وطلبات tailscale serve تبدو منه، لكن أي اتصال يصل من عنوان غير
    محلي — ربط خاطئ أو وسيط غير متوقع — يُرفض عند القبول بدل خدمته.
    اسم مضيف أو قيمة غير قابلة للتحليل ليست loopback.
    """
    host = str(address or "").strip()
    if "%" in host:  # معرّف منطقة IPv6 مثل ::1%lo
        host = host.split("%", 1)[0]
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def bridge_config_errors(enabled: bool, port: object, token: object) -> list[str]:
    """أخطاء إعداد الجسر بصيغة عربية واضحة؛ فارغة يعني صالحاً للبدء."""
    errors: list[str] = []
    try:
        port_value = int(port)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        errors.append("BRIDGE.PORT يجب أن يكون عدداً صحيحاً.")
        port_value = -1
    if port_value != -1 and not 1024 <= port_value <= 65535:
        errors.append("BRIDGE.PORT خارج النطاق المسموح (1024–65535).")
    token_text = str(token or "").strip()
    if enabled and len(token_text) < MIN_TOKEN_LENGTH:
        errors.append(
            f"BRIDGE.TOKEN قصير أو فارغ؛ ولّد رمزاً من الواجهة "
            f"({MIN_TOKEN_LENGTH} محرفاً فأكثر) قبل تفعيل الجسر."
        )
    elif enabled and not token_charset_ok(token_text):
        errors.append(
            "BRIDGE.TOKEN يجب أن يكون بأحرف لاتينية وأرقام ورموز ASCII "
            "فقط وبلا مسافات؛ ولّد رمزاً من الواجهة بدل كتابته يدوياً."
        )
    return errors


# ── تنقيح التقارير وحفظها ────────────────────────────────────────────────

_PATH_RE = re.compile(r"(?:[A-Za-z]:\\[^\s\"']+|(?<![\w:/])/(?:[^\s\"'/]+/)+[^\s\"']*)")


def _sanitize_text(value: object, limit: int = _MAX_TEXT) -> str:
    text = redact_sensitive_text(str(value or ""))
    text = _PATH_RE.sub("[path]", text)
    return text[:limit]


def sanitize_cycle_report(report: object) -> dict:
    """ينقّح تقرير دورة قبل حفظه أو تقديمه: نصوص منقّحة ومحدودة الطول،
    بلا مسارات ملفات ولا أسرار، وقائمة فيديوهات محدودة العدد."""
    source = report if isinstance(report, dict) else {}
    counts = source.get("counts") if isinstance(source.get("counts"), dict) else {}
    clean_counts = {}
    for key in ("uploaded", "failed", "pending", "dry_run"):
        try:
            clean_counts[key] = max(0, int(counts.get(key, 0) or 0))
        except (TypeError, ValueError):
            clean_counts[key] = 0
    videos = []
    raw_videos = source.get("videos")
    if isinstance(raw_videos, list):
        for entry in raw_videos[:MAX_REPORT_VIDEOS]:
            if not isinstance(entry, dict):
                continue
            video = {
                "title": _sanitize_text(entry.get("title")),
                "status": _sanitize_text(entry.get("status"), 80),
                "page": _sanitize_text(entry.get("page"), 120),
            }
            youtube_url = _sanitize_text(entry.get("youtube_url"), 200)
            if youtube_url.startswith("https://youtu.be/"):
                video["youtube_url"] = youtube_url
            error = _sanitize_text(entry.get("error"))
            if error:
                video["error"] = error
            videos.append(video)
    errors = []
    raw_errors = source.get("errors")
    if isinstance(raw_errors, list):
        errors = [_sanitize_text(item) for item in raw_errors[:20] if str(item or "").strip()]
    quota = source.get("quota") if isinstance(source.get("quota"), dict) else {}
    clean_quota = {}
    for key in ("used", "limit"):
        try:
            clean_quota[key] = max(0, int(quota.get(key, 0) or 0))
        except (TypeError, ValueError):
            clean_quota[key] = 0
    return {
        "started_at": _sanitize_text(source.get("started_at"), 40),
        "finished_at": _sanitize_text(source.get("finished_at"), 40),
        "dry_run": bool(source.get("dry_run")),
        "counts": clean_counts,
        "quota": clean_quota,
        "videos": videos,
        "errors": errors,
    }


def load_cycle_reports(path: str | os.PathLike[str], limit: int = MAX_REPORTS) -> list[dict]:
    """يقرأ تقارير الدورات المحفوظة (الأحدث أولاً)؛ أي تلف يعني قائمة فارغة."""
    try:
        with open(path, encoding="utf-8") as source:
            payload = json.load(source)
    except (OSError, ValueError):
        return []
    reports = payload.get("reports") if isinstance(payload, dict) else None
    if not isinstance(reports, list):
        return []
    cleaned = [sanitize_cycle_report(item) for item in reports if isinstance(item, dict)]
    return cleaned[: max(0, int(limit))]


def record_cycle_report(path: str | os.PathLike[str], report: dict,
                        max_reports: int = MAX_REPORTS) -> bool:
    """يحفظ تقرير دورة في المقدمة ويقليم القديم؛ كتابة ذرية بصلاحية مقيدة.

    أفضل جهد: يعيد False عند أي فشل بدل رفع استثناء يكسر الدورة.
    """
    target = Path(path)
    try:
        reports = [sanitize_cycle_report(report)] + load_cycle_reports(target, max_reports)
        payload = {"schema_version": 1, "reports": reports[:max_reports]}
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
        )
        temp_path = Path(temporary)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
                json.dump(payload, output, ensure_ascii=False, indent=1)
                output.flush()
                os.fsync(output.fileno())
            restrict_file_permissions(temp_path)
            os.replace(temp_path, target)
            restrict_file_permissions(target)
        except Exception:
            try:
                temp_path.unlink()
            except OSError:
                pass
            raise
        return True
    except Exception:
        logging.exception("تعذر حفظ تقرير دورة الجسر")
        return False


# ── الخادم ───────────────────────────────────────────────────────────────

class BridgeServer:
    """خادم الجسر في خيط daemon؛ البدء يرفض رمزاً ضعيفاً أو منفذاً باطلاً."""

    def __init__(self, *, token: str, port: int = DEFAULT_PORT,
                 status_provider, preflight_runner, dry_run_runner,
                 reports_path: str | os.PathLike[str],
                 host: str = "127.0.0.1", log_cb=None,
                 dry_run_cooldown_seconds: float = DRY_RUN_COOLDOWN_SECONDS,
                 token_provider=None,
                 connection_timeout: float = CONNECTION_TIMEOUT_SECONDS):
        token = str(token or "").strip()
        if len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"رمز الجسر قصير أو فارغ؛ يلزم {MIN_TOKEN_LENGTH} محرفاً فأكثر."
            )
        if not token_charset_ok(token):
            raise ValueError(
                "رمز الجسر يجب أن يكون بأحرف لاتينية وأرقام ورموز ASCII "
                "فقط وبلا مسافات؛ ولّد رمزاً من الواجهة."
            )
        port = int(port)
        if not 0 <= port <= 65535:
            raise ValueError("منفذ الجسر خارج النطاق (0–65535).")
        self._token = token
        self._token_bytes = token.encode("utf-8")
        self._host = host
        self._requested_port = port
        self._status_provider = status_provider
        self._preflight_runner = preflight_runner
        self._dry_run_runner = dry_run_runner
        self._reports_path = reports_path
        self._log_cb = log_cb
        self._token_provider = token_provider
        self._last_preflight_at = 0.0
        self._preflight_lock = threading.Lock()
        self._dry_run_cooldown = max(0.0, float(dry_run_cooldown_seconds))
        self._connection_timeout = max(0.1, float(connection_timeout))
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._started_at: float | None = None
        self._auth_lock = threading.Lock()
        self._auth_failures = 0
        self._locked_until = 0.0
        self._dry_run_lock = threading.Lock()
        self._last_dry_run_at: float | None = None

    @property
    def running(self) -> bool:
        return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    @property
    def port(self) -> int:
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return self._requested_port

    @property
    def host(self) -> str:
        return self._host

    def uptime_seconds(self) -> int:
        if self._started_at is None:
            return 0
        return max(0, int(time.monotonic() - self._started_at))

    def start(self) -> "BridgeServer":
        if self.running:
            return self
        handler = _make_handler(self)
        httpd = _BridgeHTTPServer((self._host, self._requested_port), handler)
        self._httpd = httpd
        self._started_at = time.monotonic()
        self._thread = threading.Thread(
            target=httpd.serve_forever, kwargs={"poll_interval": 0.2},
            daemon=True, name="facbock-bridge",
        )
        self._thread.start()
        self._log(f"جسر التقارير يعمل على {self._host}:{self.port} (محلي فقط؛ "
                  "يُعرض عبر tailscale serve).")
        return self

    def stop(self) -> None:
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                # server_close يقطع أيضاً اتصالات keep-alive القائمة
                # (انظر _BridgeHTTPServer) فلا تبقى حيّة بعد الإيقاف
                # ولا تخدم طلباً جديداً على الاتصال نفسه.
                httpd.server_close()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._started_at = None

    def _log(self, message: str) -> None:
        logging.info("%s", message)
        if self._log_cb is not None:
            try:
                self._log_cb(message)
            except Exception:
                pass

    def _check_auth(self, presented: str) -> int:
        """0 = مقبول، 401 = رمز خاطئ، 429 = خنق محاولات خاطئة متكررة.

        صحة الرمز تُفحص أولاً (M1): طلب بالرمز الصحيح ينجح دائماً ولا
        يقفله فشل غيره — كل طلبات tailscale serve تبدو من 127.0.0.1 فلا
        هوية مصدر يعتمد عليها. الخنق يطال المحاولات الخاطئة وحدها:
        بعد حدّ الفشل تعود 429 طوال نافذة القفل، والتخمين يبقى مخنوقاً.
        المقارنة على بايتات UTF-8 فلا يرفع رمز مقدَّم غير لاتيني خطأً.
        """
        presented_bytes = str(presented or "").encode("utf-8", "surrogateescape")
        current = self._token_bytes
        if self._token_provider is not None:
            try:
                provided = self._token_provider()
            except Exception:
                provided = None
            # Rotation/disable in config revokes immediately, even in
            # the separate autostart process.
            current = str(provided or "").encode("utf-8")
        if presented_bytes and current and hmac.compare_digest(presented_bytes, current):
            with self._auth_lock:
                self._auth_failures = 0
                self._locked_until = 0.0
            return 0
        now = time.monotonic()
        with self._auth_lock:
            if now < self._locked_until:
                return 429
            self._auth_failures += 1
            if self._auth_failures >= _AUTH_FAILURE_LIMIT:
                self._locked_until = now + _AUTH_LOCKOUT_SECONDS
                self._auth_failures = 0
                self._log("جسر التقارير: خنق مؤقت لمحاولات الرمز الخاطئة المتكررة.")
                return 429
            return 401

    def _dry_run_retry_after(self) -> int:
        """ثواني الانتظار المتبقية قبل محاكاة جسر جديدة؛ 0 يعني مسموحة."""
        if self._last_dry_run_at is None or self._dry_run_cooldown <= 0:
            return 0
        remaining = self._dry_run_cooldown - (time.monotonic() - self._last_dry_run_at)
        return max(0, math.ceil(remaining))

    def handle(self, method: str, raw_path: str, headers, body: bytes) -> tuple[int, dict]:
        """يوجّه طلباً واحداً ويعيد (رمز الحالة، حمولة JSON). قابل للاختبار مباشرة."""
        parsed = urlsplit(raw_path or "/")
        path = parsed.path.rstrip("/") or "/"
        allowed = _ROUTES.get(path)
        if allowed is None:
            return 404, {"error": "not_found"}
        if method not in allowed:
            return 405, {"error": "method_not_allowed"}
        presented = ""
        auth_header = headers.get("Authorization", "") if headers is not None else ""
        if auth_header.lower().startswith("bearer "):
            presented = auth_header[7:].strip()
        if not presented and headers is not None:
            presented = (headers.get("X-Bridge-Token", "") or "").strip()
        auth_result = self._check_auth(presented)
        if auth_result == 429:
            return 429, {"error": "locked_out"}
        if auth_result != 0:
            return 401, {"error": "unauthorized"}
        try:
            if path == "/status":
                payload = dict(self._status_provider() or {})
                if "config_reload_error" in payload:
                    # خطأ إعادة تحميل الإعدادات قد يضمّن سطراً من
                    # config.ini أو مساراً؛ يُنقّح هنا أيضاً ولو نقّحه
                    # المنتج، فلا يخرج سرّ عبر الحالة (4.49.58).
                    payload["config_reload_error"] = _sanitize_text(
                        payload.get("config_reload_error"))
                payload["bridge"] = {
                    "running": True,
                    "uptime_seconds": self.uptime_seconds(),
                    "port": self.port,
                    "dry_run_cooldown_seconds": int(self._dry_run_cooldown),
                    "dry_run_retry_after_seconds": self._dry_run_retry_after(),
                }
                return 200, payload
            if path == "/reports/latest":
                reports = load_cycle_reports(self._reports_path, 1)
                if not reports:
                    return 404, {"error": "no_reports"}
                return 200, {"report": reports[0]}
            if path == "/reports":
                limit = MAX_REPORTS
                raw_limit = parse_qs(parsed.query).get("limit", [None])[0]
                if raw_limit is not None:
                    try:
                        limit = max(1, min(MAX_REPORTS, int(raw_limit)))
                    except (TypeError, ValueError):
                        return 400, {"error": "invalid_limit"}
                return 200, {"reports": load_cycle_reports(self._reports_path, limit)}
            if path == "/actions/preflight":
                with self._preflight_lock:
                    now = time.monotonic()
                    if now - self._last_preflight_at < 30:
                        return 429, {"error": "preflight_cooldown",
                                     "retry_after_seconds": int(30 - (now - self._last_preflight_at)) + 1}
                    self._last_preflight_at = now
                return 200, dict(self._preflight_runner() or {})
            if path == "/actions/dry-run":
                # جسم الطلب يُتجاهل قصداً: لا يستطيع تعطيل المحاكاة أو
                # تغيير بوابة الحقوق أو أي إعداد. فترة التهدئة (M4) لأن
                # المحاكاة ليست بلا آثار: تنزيل وتجهيز وحصص وقوائم.
                # عقد المشغّل أنه غير حاجب (يعيد الحالة فوراً ويعمل في
                # خيطه)، لذا فحص التهدئة والنداء والتسجيل ذرّية تحت القفل.
                with self._dry_run_lock:
                    retry_after = self._dry_run_retry_after()
                    if retry_after > 0:
                        return 429, {
                            "error": "dry_run_cooldown",
                            "retry_after_seconds": retry_after,
                        }
                    status, payload = self._dry_run_runner()
                    if int(status) == 202:
                        self._last_dry_run_at = time.monotonic()
                    return int(status), dict(payload or {})
        except Exception:
            logging.exception("خطأ داخلي في جسر التقارير (%s %s)", method, path)
            return 500, {"error": "internal"}
        return 404, {"error": "not_found"}


class _BridgeHTTPServer(ThreadingHTTPServer):
    """خادم بخيوط محدودة العدد: اتصالات زائدة تُغلق فوراً بدل خيوط بلا حد (M2).

    يتتبع المقابس النشطة أيضاً: إغلاق الخادم وحده (server_close)
    يغلق مقبس الاستماع فقط ويترك اتصالات keep-alive الخاملة حيّة
    حتى مهلة الاتصال — بل قابلة لطلب جديد بعد stop(). عند الإغلاق
    تُقطع كل المقابس النشطة فتنتهي خيوطها فوراً (تدقيق 4.49.58).
    واتصال من عنوان غير loopback يُرفض عند القبول (دفاع في العمق).
    """

    daemon_threads = True
    block_on_close = False

    def __init__(self, *args, max_connections: int = _MAX_CONNECTIONS, **kwargs):
        self._slots = threading.BoundedSemaphore(max_connections)
        self._active_sockets: set = set()
        self._active_lock = threading.Lock()
        self._closing = False
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        peer = client_address[0] if client_address else ""
        if not is_loopback_peer(peer):
            logging.info("جسر التقارير: رُفض اتصال من عنوان غير محلي %s.", peer or "?")
            self.shutdown_request(request)
            return
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self._active_lock:
            closing = self._closing
            if not closing:
                self._active_sockets.add(request)
        if closing:
            self._slots.release()
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            with self._active_lock:
                self._active_sockets.discard(request)
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._active_lock:
                self._active_sockets.discard(request)
            self._slots.release()

    def close_active_connections(self) -> None:
        """يقطع كل اتصال قائم (keep-alive خامل أو طلب جارٍ) فوراً."""
        with self._active_lock:
            self._closing = True
            sockets = list(self._active_sockets)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def server_close(self) -> None:
        self.close_active_connections()
        super().server_close()

    def handle_error(self, request, client_address):
        # مهلة اتصال بطيء أو قطع مفاجئ من العميل حدث عادي هنا؛ لا
        # نطبع تتبعاً ولا نكشف تفاصيل، فقط سطر سجل هادئ.
        logging.info("جسر التقارير: أُغلق اتصال من %s (مهلة أو قطع).",
                     client_address[0] if client_address else "?")


def _make_handler(server: BridgeServer):
    class BridgeHandler(BaseHTTPRequestHandler):
        server_version = ""
        sys_version = ""
        protocol_version = "HTTP/1.1"
        # مهلة المقبس: طلب جزئي متعثر قبل المصادقة يُقطع بدل احتجاز
        # خيط إلى الأبد (M2). تنطبق أيضاً على خمول keep-alive.
        timeout = server._connection_timeout

        def log_message(self, format, *args):  # noqa: A002 - توقيع المكتبة
            pass  # التسجيل يتم عبر _respond بلا رمز ولا استعلام

        def _dispatch(self, method: str) -> tuple[int, dict, bool]:
            """يقرأ الجسم بصرامة ويوجّه؛ الثالث True يعني أغلق الاتصال.

            أي جسم شاذ (M3) — ترميز مجزأ، طول مفقود الصيغة/سالب/مكرر
            متعارض/مفرط، أو جسم ناقص — يُرفض ويُغلق الاتصال فلا تُفسَّر
            بايتات متبقية طلباً تالياً على الاتصال نفسه.
            """
            if self.headers.get("Transfer-Encoding") is not None:
                return 400, {"error": "unsupported_transfer_encoding"}, True
            raw_lengths = self.headers.get_all("Content-Length") or []
            if len({value.strip() for value in raw_lengths}) > 1:
                return 400, {"error": "invalid_content_length"}, True
            raw_length = raw_lengths[0].strip() if raw_lengths else "0"
            if not _CONTENT_LENGTH_RE.match(raw_length):
                return 400, {"error": "invalid_content_length"}, True
            length = int(raw_length)
            if length > MAX_BODY_BYTES:
                return 413, {"error": "body_too_large"}, True
            body = b""
            if length > 0:
                try:
                    body = self.rfile.read(length)
                except OSError:
                    body = b""
                if len(body) < length:
                    return 400, {"error": "incomplete_body"}, True
            status, payload = server.handle(method, self.path, self.headers, body)
            return status, payload, False

        def _respond(self, method: str) -> None:
            peer = self.client_address[0] if self.client_address else ""
            if not is_loopback_peer(peer):
                # دفاع في العمق: القبول يرفض غير المحلي أصلاً، لكن
                # المعالج لا يخدم طلباً من عنوان غير loopback مهما
                # وصل إليه (تدقيق 4.49.58).
                status, payload, close = 403, {"error": "forbidden"}, True
            else:
                status, payload, close = self._dispatch(method)
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                if close:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, OSError):
                close = True
            if close:
                self.close_connection = True
                self._drain_before_close()
            clean_path = urlsplit(self.path or "/").path.rstrip("/") or "/"
            if clean_path not in _ROUTES:
                clean_path = "/<unknown>"
            server._log(f"جسر التقارير: {method} {clean_path} ← {status}")

        def _drain_before_close(self) -> None:
            """يغلق جهة الكتابة ويصرّف بقايا الإدخال بحدّ صارم قبل الإغلاق.

            إغلاق مقبس فيه بايتات غير مقروءة يرسل RST قد يدمّر رد الخطأ
            قبل أن يقرأه وكيل Tailscale؛ التصريف المحدود (ثانية و256KB
            كحد أقصى) يجعل الإغلاق نظيفاً دون احتجاز الخيط.
            """
            try:
                self.connection.shutdown(socket.SHUT_WR)
            except OSError:
                return
            deadline = time.monotonic() + 1.0
            drained = 0
            try:
                self.connection.settimeout(0.25)
                while drained <= 256 * 1024 and time.monotonic() < deadline:
                    chunk = self.connection.recv(4096)
                    if not chunk:
                        break
                    drained += len(chunk)
            except OSError:
                pass

        def do_GET(self):
            self._respond("GET")

        def do_POST(self):
            self._respond("POST")

        def do_PUT(self):
            self._respond("PUT")

        def do_DELETE(self):
            self._respond("DELETE")

        def do_PATCH(self):
            self._respond("PATCH")

    return BridgeHandler


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
