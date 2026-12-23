# -*- coding: utf-8 -*-
"""اختبارات 4.49.58: إصلاحات تدقيق config_store وbridge.

(H1) استرداد الإعدادات لا يُحيي رمز جسر أُلغي أو جسراً عُطّل صراحة
في ملف أساسي كامل، من نسخة احتياطية أقدم. (H3) نسخة احتياطية فارغة
أو ناقصة لا تُعتمد فوق نسخة أقدم صالحة. ملف config.ini بترميز
UTF-8 مع BOM يُقرأ. إيقاف الجسر يقطع اتصالات keep-alive الخاملة
فوراً. اتصال من عنوان غير loopback يُرفض عند القبول. وخطأ إعادة
تحميل الإعدادات في حالة الجسر يُنقّح من الأسرار قبل خروجه.
"""
from __future__ import annotations

import socket
import time
from unittest import mock

import pytest

import bridge
from config_store import ConfigRecoveryError, read_config, read_config_strict

TOKEN = "t" * 32
OLD_TOKEN = "o" * 32


def _full_config(*, enabled="true", token=OLD_TOKEN, include_bridge=True):
    text = (
        "[SETTINGS]\nVIDEO_DIRECTORY = videos/\n"
        "CLIENT_SECRETS_FILE = client_secrets.json\n"
        "[WATCH]\nINTERVAL_MINUTES = 10\n"
        "[STUDIO]\nREVIEW_BEFORE_UPLOAD = true\n"
        "[AI]\nENABLED = false\n"
        "[SAFETY]\nENABLED = false\n"
    )
    if include_bridge:
        text += (
            f"[BRIDGE]\nENABLED = {enabled}\nPORT = 8766\n"
            f"TOKEN = {token}\nAUTOSTART = false\n"
        )
    return text


def _write(tmp_path, primary=None, bak1=None, bak2=None, bak3=None):
    paths = {}
    for name, content in (
        ("config.ini", primary),
        ("config.ini.bak1", bak1),
        ("config.ini.bak2", bak2),
        ("config.ini.bak3", bak3),
    ):
        if content is None:
            continue
        path = tmp_path / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        paths[name] = path
    return tmp_path / "config.ini", paths


# ── H1: لا إحياء لرمز ملغى أو جسر معطّل ────────────────────────────────

def test_complete_primary_disabled_bridge_not_resurrected_from_backup(tmp_path):
    primary_text = _full_config(enabled="false", token="")
    config_path, _ = _write(
        tmp_path, primary=primary_text, bak1=_full_config(enabled="true", token=OLD_TOKEN))

    parser, source = read_config(config_path)

    assert source == config_path
    assert parser.getboolean("BRIDGE", "ENABLED") is False
    assert parser.get("BRIDGE", "TOKEN") == ""
    # الأساسي لم يُدهس بكتابة من النسخة الاحتياطية.
    assert config_path.read_text(encoding="utf-8") == primary_text


def test_complete_primary_without_bridge_section_not_resurrected(tmp_path):
    config_path, _ = _write(
        tmp_path,
        primary=_full_config(include_bridge=False),
        bak1=_full_config(enabled="true", token=OLD_TOKEN),
    )

    parser, source = read_config(config_path)

    assert source == config_path
    assert not parser.has_section("BRIDGE")


def test_explicit_disable_with_core_keys_wins_over_complete_backup(tmp_path):
    # ملف يدوي مختصر لكنه صريح: مفاتيح أساسية + ENABLED=false + TOKEN فارغ.
    primary = (
        "[SETTINGS]\nVIDEO_DIRECTORY = videos/\n"
        "CLIENT_SECRETS_FILE = client_secrets.json\n"
        "[BRIDGE]\nENABLED = false\nTOKEN =\n"
    )
    config_path, _ = _write(tmp_path, primary=primary, bak1=_full_config())

    parser, source = read_config(config_path)

    assert source == config_path
    assert parser.getboolean("BRIDGE", "ENABLED") is False
    assert parser.get("BRIDGE", "TOKEN") == ""


def test_rotated_token_in_complete_primary_wins_over_old_backup(tmp_path):
    config_path, _ = _write(
        tmp_path,
        primary=_full_config(enabled="true", token=TOKEN),
        bak1=_full_config(enabled="true", token=OLD_TOKEN),
    )

    parser, source = read_config(config_path)

    assert source == config_path
    assert parser.get("BRIDGE", "TOKEN") == TOKEN


def test_incomplete_primary_without_bridge_choice_still_recovers(tmp_path):
    # الحارس القديم باقٍ: أساسي مبتور بلا أي اختيار جسر صريح ونسخة
    # تحمل الرمز المفقود → استرداد.
    config_path, paths = _write(
        tmp_path, primary="[SETTINGS]\nFOO = bar\n", bak1=_full_config())

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak1"]
    assert parser.get("BRIDGE", "TOKEN") == OLD_TOKEN


# ── H3: نسخ احتياطية فارغة/ناقصة تُتخطى ───────────────────────────────

def test_empty_bak1_skipped_for_valid_bak2(tmp_path):
    config_path, paths = _write(
        tmp_path, primary="", bak1="", bak2=_full_config())

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak2"]
    assert parser.get("BRIDGE", "TOKEN") == OLD_TOKEN
    assert "[settings]" in config_path.read_text(encoding="utf-8").lower()


def test_missing_primary_empty_bak1_skipped_for_valid_bak2(tmp_path):
    config_path, paths = _write(tmp_path, bak1="  \n# تعليق فقط\n", bak2=_full_config())

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak2"]
    assert parser.get("SETTINGS", "VIDEO_DIRECTORY") == "videos/"


def test_invalid_backups_skipped_in_order_to_bak3(tmp_path):
    config_path, paths = _write(
        tmp_path,
        primary="[broken\n",
        bak1="# تعليقات فقط\n",
        bak2="[SETTINGS]\n",  # قسم بلا أي مفتاح: بقايا بتر
        bak3=_full_config(),
    )

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak3"]
    assert parser.get("BRIDGE", "TOKEN") == OLD_TOKEN


def test_truncated_bak1_does_not_beat_complete_bak2(tmp_path):
    config_path, paths = _write(
        tmp_path,
        primary="",
        bak1="[SETTINGS]\nFOO = bar\n",
        bak2=_full_config(),
    )

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak2"]
    assert parser.get("SETTINGS", "VIDEO_DIRECTORY") == "videos/"


def test_only_incomplete_backup_still_adopted(tmp_path):
    # توافق: نسخة وحيدة ناقصة لكن صالحة أفضل من لا شيء.
    config_path, paths = _write(
        tmp_path,
        primary="[broken\n",
        bak1="[SETTINGS]\nVIDEO_DIRECTORY = saved-videos\n",
    )

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak1"]
    assert parser.get("SETTINGS", "VIDEO_DIRECTORY") == "saved-videos"


def test_all_backups_invalid_raises(tmp_path):
    config_path, _ = _write(tmp_path, primary="", bak1="", bak2="# فقط\n")

    with pytest.raises(ConfigRecoveryError):
        read_config(config_path)


# ── UTF-8 BOM ──────────────────────────────────────────────────────────

def test_config_with_utf8_bom_loads(tmp_path):
    config_path, _ = _write(
        tmp_path,
        primary=b"\xef\xbb\xbf" + _full_config(enabled="false", token="").encode("utf-8"),
        bak1=_full_config(),
    )

    parser, source = read_config(config_path)

    assert source == config_path
    assert parser.get("SETTINGS", "VIDEO_DIRECTORY") == "videos/"
    assert parser.getboolean("BRIDGE", "ENABLED") is False


def test_config_strict_with_utf8_bom_loads(tmp_path):
    config_path, _ = _write(
        tmp_path, primary=b"\xef\xbb\xbf" + _full_config().encode("utf-8"))

    parser = read_config_strict(config_path)

    assert parser.get("SETTINGS", "VIDEO_DIRECTORY") == "videos/"
    assert parser.get("BRIDGE", "TOKEN") == OLD_TOKEN


def test_backup_with_utf8_bom_recovers(tmp_path):
    config_path, paths = _write(
        tmp_path,
        primary="",
        bak1=b"\xef\xbb\xbf" + _full_config().encode("utf-8"),
    )

    parser, source = read_config(config_path)

    assert source == paths["config.ini.bak1"]
    assert parser.get("BRIDGE", "TOKEN") == OLD_TOKEN


# ── الجسر: إيقاف يقطع keep-alive، وloopback، وتنقيح الحالة ────────────

def _make_server(tmp_path, status_provider=None, **kwargs):
    return bridge.BridgeServer(
        token=TOKEN,
        port=0,
        status_provider=status_provider or (lambda: {"app": "facbock.yo"}),
        preflight_runner=lambda: {"ok": True},
        dry_run_runner=lambda: (202, {"accepted": True}),
        reports_path=tmp_path / "bridge_reports.json",
        **kwargs,
    )


def _read_http_response(sock):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        assert chunk, "connection closed before response headers"
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":", 1)[1])
    while len(body) < length:
        chunk = sock.recv(4096)
        assert chunk, "connection closed mid-response"
        body += chunk
    return head, body[:length]


def test_bridge_stop_closes_idle_keep_alive_connection(tmp_path):
    # مهلة اتصال طويلة: الإغلاق يجب أن يأتي من stop() لا من المهلة.
    server = _make_server(tmp_path, connection_timeout=30).start()
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    try:
        sock.sendall(
            f"GET /status HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"X-Bridge-Token: {TOKEN}\r\n\r\n".encode("ascii"))
        head, _body = _read_http_response(sock)
        assert b" 200 " in head.split(b"\r\n")[0]

        started = time.monotonic()
        server.stop()
        assert time.monotonic() - started < 5
        assert not server.running

        # الاتصال الخامل أُغلق من جهة الخادم: EOF فوري، ولا طلب
        # جديد يُخدم على الاتصال نفسه بعد الإيقاف.
        sock.settimeout(2)
        assert sock.recv(4096) == b""
    finally:
        sock.close()
        server.stop()  # إيقاف ثانٍ آمن


@pytest.mark.parametrize("address,expected", [
    ("127.0.0.1", True),
    ("127.0.0.53", True),
    ("::1", True),
    ("::1%lo", True),
    ("192.168.1.10", False),
    ("10.0.0.5", False),
    ("203.0.113.9", False),
    ("0.0.0.0", False),
    ("::", False),
    ("localhost", False),
    ("", False),
    (None, False),
])
def test_is_loopback_peer(address, expected):
    assert bridge.is_loopback_peer(address) is expected


def test_non_loopback_peer_rejected_at_accept(tmp_path):
    server = _make_server(tmp_path)
    httpd = bridge._BridgeHTTPServer(
        ("127.0.0.1", 0), bridge._make_handler(server))
    try:
        request = mock.Mock()
        httpd.process_request(request, ("203.0.113.9", 12345))
        request.close.assert_called()
        assert not httpd._active_sockets
    finally:
        httpd.server_close()


def test_config_reload_error_redacted_in_status(tmp_path):
    canary = "CANARYSECRET123456"
    server = _make_server(tmp_path, status_provider=lambda: {
        "app": "facbock.yo",
        "config_reload_error": (
            f"TOKEN = {canary} Authorization: Bearer {canary} "
            f"api_key={canary} at C:\\Users\\x\\config.ini"
        ),
    })

    status, payload = server.handle(
        "GET", "/status", {"X-Bridge-Token": TOKEN}, b"")

    assert status == 200
    assert canary not in payload["config_reload_error"]
    assert "[REDACTED]" in payload["config_reload_error"]


def test_status_without_config_reload_error_unchanged(tmp_path):
    server = _make_server(tmp_path)
    status, payload = server.handle(
        "GET", "/status", {"X-Bridge-Token": TOKEN}, b"")
    assert status == 200
    assert "config_reload_error" not in payload

    empty = _make_server(
        tmp_path, status_provider=lambda: {"config_reload_error": ""})
    status, payload = empty.handle(
        "GET", "/status", {"X-Bridge-Token": TOKEN}, b"")
    assert status == 200
    assert payload["config_reload_error"] == ""
