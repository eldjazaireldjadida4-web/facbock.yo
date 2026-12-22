# -*- coding: utf-8 -*-
"""اختبارات 4.49.56: إصلاحات تدقيق الأخطاء الشامل."""
from __future__ import annotations

import io
import json
import sys
import urllib.error

import ai_client
import bridge as bridge_module
import fb_youtube_uploader_v49_pro as app
import media_processing
from config_store import read_config
from console_encoding import read_confirmation
from safe_logging import redact_sensitive_text


def test_confirmation_truncated_line_cancels(monkeypatch):
    raw = b"yes" + b" " * 5000 + b"actually-no\n"
    monkeypatch.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(raw)})())
    assert read_confirmation("? ") == ""


def test_redaction_new_secret_forms():
    canary = "CANARYSECRET123456"
    samples = [
        f"Authorization: Token {canary}",
        f"Cookie: xs=a; datr={canary}; sb={canary}",
        f"https://x.test/?oh={canary}&sig={canary}",
        f"password is {canary}",
        f'api_key: "my {canary} value"',
        "AQ." + canary + "a" * 20,
        "github_pat_" + canary + "a" * 20,
    ]
    for sample in samples:
        assert canary not in redact_sensitive_text(sample), sample


def test_empty_or_truncated_config_recovers_backup(tmp_path):
    cfg = tmp_path / "config.ini"
    (tmp_path / "config.ini.bak1").write_text(
        "[SETTINGS]\n[BRIDGE]\nTOKEN = abcdefghijklmnopqrstuvwx\n", encoding="utf-8")
    for primary in ("", "[SETTINGS]\nFOO = bar\n"):
        cfg.write_text(primary, encoding="utf-8")
        parser, source = read_config(cfg)
        assert source.name == "config.ini.bak1"
        assert parser.get("BRIDGE", "TOKEN").startswith("abcd")


def test_bridge_token_rotation_revokes_immediately(tmp_path):
    current = {"token": "a" * 32}
    server = bridge_module.BridgeServer(
        token="a" * 32, port=0, status_provider=lambda: {},
        preflight_runner=lambda: {}, dry_run_runner=lambda: (202, {}),
        reports_path=tmp_path / "r.json",
        token_provider=lambda: current["token"])
    headers = {"X-Bridge-Token": "a" * 32}
    assert server.handle("GET", "/status", headers, b"")[0] == 200
    current["token"] = "b" * 32
    assert server.handle("GET", "/status", headers, b"")[0] == 401
    current["token"] = ""
    assert server.handle("GET", "/status", {"X-Bridge-Token": "b" * 32}, b"")[0] == 401


def test_bridge_preflight_cooldown(tmp_path):
    calls = []
    server = bridge_module.BridgeServer(
        token="a" * 32, port=0, status_provider=lambda: {},
        preflight_runner=lambda: calls.append(1) or {"ok": True},
        dry_run_runner=lambda: (202, {}), reports_path=tmp_path / "r.json")
    headers = {"X-Bridge-Token": "a" * 32}
    assert server.handle("POST", "/actions/preflight", headers, b"")[0] == 200
    assert server.handle("POST", "/actions/preflight", headers, b"")[0] == 429
    assert len(calls) == 1


def _http_error(code, body):
    return urllib.error.HTTPError(
        "https://x", code, "err", {}, io.BytesIO(body.encode()))


def test_gemini_403_permission_not_dead_exhausted_not_dead():
    def opener(body):
        def _open(req, timeout=5):
            raise _http_error(403, body)
        return _open
    assert ai_client.check_gemini_key(
        "k", urlopen=opener('{"error":{"status":"PERMISSION_DENIED"}}')) == "unknown"
    assert ai_client.check_gemini_key(
        "k", urlopen=opener('{"error":{"status":"RESOURCE_EXHAUSTED"}}')) == "exhausted"
    assert ai_client.check_gemini_key(
        "k", urlopen=opener('{"error":{"message":"API key not valid"}}')) == "dead"


def test_nvenc_circuit_breaker_and_duration_guard():
    media_processing._NVENC_FAILURES.clear()
    media_processing._NVENC_CACHE["ffmpeg-x"] = (True, 0)
    for _ in range(3):
        media_processing.note_nvenc_result("ffmpeg-x", False)
    assert media_processing.nvenc_available("ffmpeg-x") is False
    assert media_processing.durations_match(0, 0) is False
    assert media_processing.durations_match(0, 5) is True
    media_processing._NVENC_FAILURES.clear()
    media_processing._NVENC_CACHE.clear()


def test_history_invalid_utf8_and_backups(tmp_path):
    path = tmp_path / "history.jsonl"
    record = {"youtube_id": "aaa111", "title": "480K", "status": "uploaded",
              "caption": "عنوان حقيقي كامل للفيديو"}
    (tmp_path / "history.jsonl.bak1").write_bytes(
        (json.dumps(record, ensure_ascii=False) + "\n").encode())
    path.write_bytes(b"\xff\xfe broken\n" + ("[" * 5000 + "\n").encode())
    found = app.find_counter_title_uploads(str(path))
    assert [f["youtube_id"] for f in found] == ["aaa111"]
    out = []
    assert app.run_history_report(print_fn=out.append, history_path=str(path)) == 0


def test_shorts_first_aging():
    import time
    old = {"id": "old", "duration": 900, "failed_at": time.time() - 90000}
    fresh = {"id": "new", "duration": 20}
    assert [i["id"] for i in app.sort_shorts_first([fresh, old])] == ["old", "new"]


def test_dry_run_failure_not_destructive(monkeypatch):
    saved = []
    monkeypatch.setattr(app, "save_failed_queue", lambda q: saved.append(list(q)))
    shim = object.__new__(app.App)
    shim._log = lambda *a, **k: None
    failed_q = []
    item = {"id": "x1", "url": "u", "attempts": 2}
    app.App._handle_failure(shim, failed_q, set(), item, "boom",
                            {"dry_run": True, "max_attempts": 3})
    assert failed_q[0]["attempts"] == 2
    assert failed_q[0]["last_error"] == "boom"
