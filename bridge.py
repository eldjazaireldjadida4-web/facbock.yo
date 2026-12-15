"""bridge.py — واجهة محلية آمنة للتقارير والتحكم المحدود (4.49.46).

خادم JSON صغير بالمكتبة القياسية فقط، يستمع على 127.0.0.1 حصراً افتراضياً
ليقف خلف ``tailscale serve`` الذي يقدّمه عبر HTTPS على اسم MagicDNS.
لا يستورد الملف الرئيسي إطلاقاً: الحالة والإجراءات تأتي عبر callbacks
يمرّرها التطبيق، فتبقى الوحدة قابلة للاختبار وحدها ولا تكسر عقد
استيراد الاختبارات.

حدود الأمان (مقصودة ولا تُوسَّع دون قرار صريح):
- لا بدء بلا رمز قوي (24 محرفاً فأكثر)؛ الرمز يُفحص في كل طلب بمقارنة
  ثابتة الزمن، ولا يُسجَّل في السجلات أبداً.
- لا نقطة رفع حي، ولا كتابة إعدادات، ولا تحكم ببوابة الحقوق، ولا قراءة
  أو كتابة ملفات، ولا تنفيذ أوامر. الإجراء الوحيد المؤثر هو دورة محاكاة
  (dry-run) قسرية من جهة الخادم وفحص جاهزية للقراءة.
- التقارير تُنقّح من الأسرار قبل الحفظ والتقديم، وعددها وحجمها محدودان.
- محاولات رمز خاطئة متكررة تُقفل الواجهة مؤقتاً.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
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
_AUTH_FAILURE_LIMIT = 5
_AUTH_LOCKOUT_SECONDS = 60.0
_MAX_TEXT = 500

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
    if enabled and len(str(token or "").strip()) < MIN_TOKEN_LENGTH:
        errors.append(
            f"BRIDGE.TOKEN قصير أو فارغ؛ ولّد رمزاً من الواجهة "
            f"({MIN_TOKEN_LENGTH} محرفاً فأكثر) قبل تفعيل الجسر."
        )
    return errors


# ── تنقيح التقارير وحفظها ────────────────────────────────────────────────

def _sanitize_text(value: object, limit: int = _MAX_TEXT) -> str:
    return redact_sensitive_text(str(value or ""))[:limit]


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
                 host: str = "127.0.0.1", log_cb=None):
        token = str(token or "").strip()
        if len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"رمز الجسر قصير أو فارغ؛ يلزم {MIN_TOKEN_LENGTH} محرفاً فأكثر."
            )
        port = int(port)
        if not 0 <= port <= 65535:
            raise ValueError("منفذ الجسر خارج النطاق (0–65535).")
        self._token = token
        self._host = host
        self._requested_port = port
        self._status_provider = status_provider
        self._preflight_runner = preflight_runner
        self._dry_run_runner = dry_run_runner
        self._reports_path = reports_path
        self._log_cb = log_cb
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._started_at: float | None = None
        self._auth_lock = threading.Lock()
        self._auth_failures = 0
        self._locked_until = 0.0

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
        httpd = ThreadingHTTPServer((self._host, self._requested_port), handler)
        httpd.daemon_threads = True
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
        """0 = مقبول، 401 = رمز خاطئ، 429 = قفل مؤقت بعد محاولات فاشلة."""
        now = time.monotonic()
        with self._auth_lock:
            if now < self._locked_until:
                return 429
            if presented and hmac.compare_digest(presented, self._token):
                self._auth_failures = 0
                return 0
            self._auth_failures += 1
            if self._auth_failures >= _AUTH_FAILURE_LIMIT:
                self._locked_until = now + _AUTH_LOCKOUT_SECONDS
                self._auth_failures = 0
                self._log("جسر التقارير: قفل مؤقت بعد محاولات رمز فاشلة متكررة.")
                return 429
            return 401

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
                payload["bridge"] = {
                    "running": True,
                    "uptime_seconds": self.uptime_seconds(),
                    "port": self.port,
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
                return 200, dict(self._preflight_runner() or {})
            if path == "/actions/dry-run":
                # جسم الطلب يُتجاهل قصداً: لا يستطيع تعطيل المحاكاة أو
                # تغيير بوابة الحقوق أو أي إعداد.
                status, payload = self._dry_run_runner()
                return int(status), dict(payload or {})
        except Exception:
            logging.exception("خطأ داخلي في جسر التقارير (%s %s)", method, path)
            return 500, {"error": "internal"}
        return 404, {"error": "not_found"}


def _make_handler(server: BridgeServer):
    class BridgeHandler(BaseHTTPRequestHandler):
        server_version = ""
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # noqa: A002 - توقيع المكتبة
            pass  # التسجيل يتم عبر _respond بلا رمز ولا استعلام

        def _respond(self, method: str) -> None:
            body = b""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length > MAX_BODY_BYTES:
                status, payload = 413, {"error": "body_too_large"}
            else:
                if length > 0:
                    try:
                        body = self.rfile.read(length)
                    except OSError:
                        body = b""
                status, payload = server.handle(method, self.path, self.headers, body)
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            clean_path = urlsplit(self.path or "/").path
            server._log(f"جسر التقارير: {method} {clean_path} ← {status}")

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
