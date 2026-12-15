"""اختبارات جسر التقارير والتحكم الآمن عبر Tailscale (4.49.46).

يثبت حدود الأمان: معطّل افتراضياً، رفض رمز ضعيف، 401 بلا رمز أو برمز
خاطئ، قفل بعد محاولات فاشلة، لا أسرار في الحمولات، المحاكاة قسرية
من جهة الخادم مهما قال جسم الطلب، 409 عند الانشغال، 404 لمسار مجهول،
وحفظ التقارير منقّحة ومحدودة العدد. منافذ مؤقتة وبلا شبكة خارجية.
"""
from __future__ import annotations

import configparser
import json
import urllib.error
import urllib.request

import pytest

import bridge
import fb_youtube_uploader_v49_pro as app
from settings_validation import validate_configuration

TOKEN = "test-token-" + "x" * 32
SECRET_MARKERS = ("cookies.txt", "client_secrets", "refresh_token", TOKEN)


def _status():
    return {
        "app": "facbock.yo",
        "version": "4.49.46",
        "cycle_running": False,
        "queue_size": 3,
        "dry_run": False,
        "rights_gate_mode": "strict",
        "review_before_upload": True,
        "totals": {"uploaded": 10, "failed": 2, "cycles": 5},
        "last_cycle": None,
    }


def _make_server(tmp_path, dry_run_runner=None, preflight_runner=None):
    return bridge.BridgeServer(
        token=TOKEN,
        port=0,
        status_provider=_status,
        preflight_runner=preflight_runner or (lambda: {"ok": True, "code": 0, "errors": []}),
        dry_run_runner=dry_run_runner or (lambda: (202, {"accepted": True, "dry_run": True})),
        reports_path=tmp_path / "bridge_reports.json",
    )


@pytest.fixture()
def server(tmp_path):
    srv = _make_server(tmp_path)
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


def _request(server, method, path, token=None, body=None, header="X-Bridge-Token"):
    url = f"http://127.0.0.1:{server.port}{path}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    if token is not None:
        if header == "Authorization":
            request.add_header("Authorization", f"Bearer {token}")
        else:
            request.add_header(header, token)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


# ── الإعدادات والبدء ─────────────────────────────────────────────────────

def test_bridge_disabled_by_default():
    cfg = configparser.ConfigParser(interpolation=None)
    settings = app.bridge_settings_from_config(cfg)
    assert settings == {"enabled": False, "port": bridge.DEFAULT_PORT, "token": ""}
    assert ("BRIDGE", "ENABLED", "false") in app.UI_KEYS
    assert ("BRIDGE", "TOKEN", "") in app.UI_KEYS


def test_bridge_refuses_weak_token(tmp_path):
    with pytest.raises(ValueError):
        bridge.BridgeServer(
            token="short", port=0, status_provider=_status,
            preflight_runner=lambda: {}, dry_run_runner=lambda: (202, {}),
            reports_path=tmp_path / "r.json",
        )
    with pytest.raises(ValueError):
        bridge.BridgeServer(
            token="", port=0, status_provider=_status,
            preflight_runner=lambda: {}, dry_run_runner=lambda: (202, {}),
            reports_path=tmp_path / "r.json",
        )
    assert bridge.bridge_config_errors(True, 8765, "short")
    assert bridge.bridge_config_errors(True, 8765, TOKEN) == []
    assert bridge.bridge_config_errors(False, 8765, "") == []
    assert bridge.bridge_config_errors(True, 80, TOKEN)
    assert len(bridge.generate_token()) >= bridge.MIN_TOKEN_LENGTH


def test_validate_configuration_rejects_enabled_bridge_without_token():
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(
        "[SETTINGS]\nVIDEO_DIRECTORY = videos/\nCLIENT_SECRETS_FILE = s.json\n"
        "[BRIDGE]\nENABLED = true\nPORT = 8765\nTOKEN = short\n"
    )
    errors = validate_configuration(cfg)
    assert any("BRIDGE.TOKEN" in error for error in errors)
    cfg.set("BRIDGE", "TOKEN", TOKEN)
    errors = validate_configuration(cfg)
    assert not any("BRIDGE" in error for error in errors)


# ── المصادقة والتوجيه ────────────────────────────────────────────────────

def test_status_requires_token(server):
    status, payload = _request(server, "GET", "/status")
    assert status == 401
    assert payload == {"error": "unauthorized"}
    status, _ = _request(server, "GET", "/status", token="wrong-token-" + "y" * 32)
    assert status == 401
    status, payload = _request(server, "GET", "/status", token=TOKEN)
    assert status == 200
    assert payload["version"] == "4.49.46"
    assert payload["bridge"]["running"] is True
    assert payload["bridge"]["port"] == server.port
    status, _ = _request(server, "GET", "/status", token=TOKEN, header="Authorization")
    assert status == 200


def test_status_payload_has_no_secrets(server):
    status, payload = _request(server, "GET", "/status", token=TOKEN)
    assert status == 200
    blob = json.dumps(payload, ensure_ascii=False)
    for marker in SECRET_MARKERS:
        assert marker not in blob


def test_unknown_path_404_and_wrong_method_405(server):
    status, _ = _request(server, "GET", "/upload", token=TOKEN)
    assert status == 404
    status, _ = _request(server, "POST", "/status", token=TOKEN, body={})
    assert status == 405
    status, _ = _request(server, "DELETE", "/reports", token=TOKEN)
    assert status == 405
    # لا توجد نقطة رفع حي أو كتابة إعدادات مهما كان الأسلوب
    for path in ("/actions/upload", "/actions/live", "/config", "/files"):
        status, _ = _request(server, "POST", path, token=TOKEN, body={})
        assert status == 404


def test_auth_lockout_after_repeated_failures(server):
    for _ in range(bridge._AUTH_FAILURE_LIMIT):
        status, _ = _request(server, "GET", "/status", token="bad-" + "z" * 32)
        assert status in (401, 429)
    status, payload = _request(server, "GET", "/status", token=TOKEN)
    assert status == 429
    assert payload == {"error": "locked_out"}


# ── التقارير ─────────────────────────────────────────────────────────────

def test_reports_latest_empty_then_recorded(server, tmp_path):
    status, payload = _request(server, "GET", "/reports/latest", token=TOKEN)
    assert status == 404
    assert payload == {"error": "no_reports"}

    report = {
        "started_at": "2026-12-15T16:00:00+00:00",
        "finished_at": "2026-12-15T16:05:00+00:00",
        "dry_run": True,
        "counts": {"uploaded": 0, "failed": 1, "pending": 2, "dry_run": 3},
        "quota": {"used": 1600, "limit": 10000},
        "videos": [{
            "title": "هدف رائع",
            "status": "dry_run",
            "page": "الوطنية TV",
            "youtube_url": "https://youtu.be/abc123XYZ09",
            "error": "token=supersecretvalue1234567890 في cookies.txt",
        }],
        "errors": ["Authorization: Bearer abcdefghijklmnopqrstuvwxyz"],
    }
    assert bridge.record_cycle_report(tmp_path / "bridge_reports.json", report)

    status, payload = _request(server, "GET", "/reports/latest", token=TOKEN)
    assert status == 200
    saved = payload["report"]
    assert saved["counts"] == {"uploaded": 0, "failed": 1, "pending": 2, "dry_run": 3}
    assert saved["videos"][0]["title"] == "هدف رائع"
    assert saved["videos"][0]["youtube_url"] == "https://youtu.be/abc123XYZ09"
    blob = json.dumps(saved, ensure_ascii=False)
    assert "supersecretvalue1234567890" not in blob
    assert "abcdefghijklmnopqrstuvwxyz" not in blob
    assert "[REDACTED]" in blob

    status, payload = _request(server, "GET", "/reports?limit=5", token=TOKEN)
    assert status == 200
    assert len(payload["reports"]) == 1
    status, _ = _request(server, "GET", "/reports?limit=abc", token=TOKEN)
    assert status == 400


def test_report_store_caps_and_survives_corruption(tmp_path):
    path = tmp_path / "bridge_reports.json"
    for index in range(bridge.MAX_REPORTS + 5):
        assert bridge.record_cycle_report(path, {
            "finished_at": f"2026-12-15T16:{index:02d}:00+00:00",
            "counts": {"uploaded": index},
            "videos": [{"title": f"فيديو {index}", "status": "uploaded"}] * 150,
        })
    reports = bridge.load_cycle_reports(path)
    assert len(reports) == bridge.MAX_REPORTS
    assert reports[0]["counts"]["uploaded"] == bridge.MAX_REPORTS + 4
    assert len(reports[0]["videos"]) == bridge.MAX_REPORT_VIDEOS

    path.write_text("{تالف", encoding="utf-8")
    assert bridge.load_cycle_reports(path) == []
    assert bridge.record_cycle_report(path, {"counts": {"uploaded": 1}})
    assert bridge.load_cycle_reports(path)[0]["counts"]["uploaded"] == 1


# ── الإجراءات ────────────────────────────────────────────────────────────

def test_preflight_action(server):
    status, payload = _request(server, "POST", "/actions/preflight", token=TOKEN, body={})
    assert status == 200
    assert payload["ok"] is True


def test_dry_run_action_ignores_body(tmp_path):
    seen = {}

    def runner():
        seen["called"] = True
        return 202, {"accepted": True, "dry_run": True}

    srv = _make_server(tmp_path, dry_run_runner=runner)
    srv.start()
    try:
        status, payload = _request(
            srv, "POST", "/actions/dry-run", token=TOKEN,
            body={"dry_run": False, "rights_gate_mode": "off", "config": {"x": 1}},
        )
    finally:
        srv.stop()
    assert status == 202
    assert payload["dry_run"] is True
    assert seen["called"] is True


def test_dry_run_busy_returns_409(tmp_path):
    srv = _make_server(
        tmp_path,
        dry_run_runner=lambda: (409, {"error": "cycle_already_running"}),
    )
    srv.start()
    try:
        status, payload = _request(srv, "POST", "/actions/dry-run", token=TOKEN, body={})
    finally:
        srv.stop()
    assert status == 409
    assert payload["error"] == "cycle_already_running"


def test_main_dry_run_action_forces_dry_run(monkeypatch):
    """إجراء الجسر في التطبيق يفرض DRY_RUN ويبقي بوابة الحقوق كما هي."""
    captured = {}

    monkeypatch.setattr(app, "build_cli_settings", lambda: {
        "dry_run": False,
        "review_before_upload": True,
        "rights_gate_mode": "strict",
        "account": "account1",
    })
    monkeypatch.setattr(app, "load_pages", lambda: [{"enabled": True, "url": "x"}])
    monkeypatch.setattr(app, "load_stats", lambda: {})
    monkeypatch.setattr(app, "_configure_cli_logger", lambda: __import__("logging").getLogger("t"))

    def fake_worker(shim, pages, settings, watch_mode):
        captured["settings"] = dict(settings)
        captured["watch_mode"] = watch_mode

    monkeypatch.setattr(app.App, "_worker", staticmethod(fake_worker))

    status, payload = app._bridge_dry_run_action()
    assert status == 202
    assert payload["dry_run"] is True
    # انتظر خيط المحاكاة حتى ينتهي ويلتقط الإعدادات
    for _ in range(100):
        if "settings" in captured and not app._bridge_dry_run_active:
            break
        __import__("time").sleep(0.05)
    assert captured["settings"]["dry_run"] is True
    assert captured["settings"]["review_before_upload"] is False
    assert captured["settings"]["rights_gate_mode"] == "strict"
    assert captured["watch_mode"] is False


def test_main_dry_run_action_busy_when_gui_worker_running():
    status, payload = app._bridge_dry_run_action(is_busy_cb=lambda: True)
    assert status == 409
    assert payload["error"] == "cycle_already_running"
