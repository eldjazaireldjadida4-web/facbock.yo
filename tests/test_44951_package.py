# -*- coding: utf-8 -*-
"""اختبارات حزمة 4.49.51: صحة مفاتيح Gemini، القصيرة أولاً، تقدم الجسر.

السياق الحي: مفتاح Gemini الأول ميت 401 منذ يومين واكتُشف وسط
الدورات، وفيديوهات طويلة حجبت القائمة، وحالة الجسر لم تُظهر تقدم
الدورة الجارية.
"""
from __future__ import annotations

import configparser
import io
import json
import queue
import threading
import urllib.error
from datetime import datetime, timedelta

import pytest

import ai_client
import fb_youtube_uploader_v49_pro as app
from settings_validation import validate_configuration

SECRET_KEY = "AIzaSyFAKESECRETKEYVALUE1234567890"


@pytest.fixture(autouse=True)
def _clear_dead():
    ai_client.clear_dead_keys()
    yield
    ai_client.clear_dead_keys()
    app._clear_cycle_progress()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _opener_by_key(mapping):
    def opener(req, timeout=None):
        key = req.headers.get("X-goog-api-key") or req.headers.get("x-goog-api-key")
        code = mapping[key]
        if code == 200:
            return _Resp(b'{"models": []}')
        raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO(b"{}"))
    return opener


# ─────────────────────── صحة مفاتيح Gemini ───────────────────────
def test_health_marks_dead_skips_and_never_leaks_key():
    keys = [{"key": SECRET_KEY}, {"key": "good-key"}, {"key": "quota-key"}]
    logs = []
    summary = ai_client.gemini_keys_health(
        keys, log_cb=logs.append,
        urlopen=_opener_by_key({SECRET_KEY: 401, "good-key": 200,
                                "quota-key": 429}))
    assert summary["total"] == 3
    assert (summary["valid"], summary["dead"], summary["exhausted"]) == (1, 1, 1)
    assert ai_client.key_is_dead(SECRET_KEY)
    # الميت يُتخطى في اختيار المفتاح المتاح
    idx, key = ai_client.ai_available_key(keys)
    assert key == "good-key" and idx == 1
    # لا قيمة مفتاح في السجلات ولا الملخص
    assert SECRET_KEY not in " ".join(logs)
    assert SECRET_KEY not in json.dumps(summary)
    assert any("#1" in log and "ميت" in log for log in logs)


def test_health_exhausted_not_checked_and_unknown_not_punished():
    future = (datetime.now() + timedelta(hours=3)).isoformat(timespec="seconds")
    keys = [{"key": "exhausted-key", "exhausted_until": future},
            {"key": "flaky-key"}]
    called = []

    def opener(req, timeout=None):
        called.append(req)
        raise urllib.error.URLError("down")

    summary = ai_client.gemini_keys_health(keys, urlopen=opener)
    assert summary["exhausted"] == 1 and summary["unknown"] == 1
    assert len(called) == 1  # المستنفد لا يُفحص شبكياً
    assert not ai_client.key_is_dead("flaky-key")


def test_generate_marks_invalid_key_dead_for_session(monkeypatch):
    store = {}

    def read_json(_path, default):
        return store.get("keys", default)

    def write_json(_path, value):
        store["keys"] = value

    store["keys"] = [{"key": SECRET_KEY}, {"key": "good-key"}]

    def fake_call(prompt, key, model, timeout=45, max_tokens=700):
        if key == SECRET_KEY:
            raise urllib.error.HTTPError(
                "u", 401, "err", {}, io.BytesIO(b'{"error": "API_KEY_INVALID"}'))
        return "ok"

    monkeypatch.setattr(ai_client, "_gemini_call", fake_call)
    logs = []
    text, _ = ai_client.gemini_generate(
        "p", "m", "keys.json", read_json, write_json, log_cb=logs.append)
    assert text == "ok"
    assert ai_client.key_is_dead(SECRET_KEY)
    assert SECRET_KEY not in " ".join(logs)


def test_preflight_reports_gemini_health_without_key(monkeypatch):
    monkeypatch.setattr(app, "run_automation_preflight",
                        lambda *_a, **_k: (0, "report"))
    monkeypatch.setattr(app, "load_pages", lambda: [{"enabled": True}])
    monkeypatch.setattr(app, "validate_configuration", lambda _c: [])
    monkeypatch.setattr(app, "cli_rights_preflight_errors", lambda _s: [])
    monkeypatch.setattr(app, "validate_content_review_settings",
                        lambda *_a: [])
    monkeypatch.setattr(app, "validate_publication_controls",
                        lambda *_a, **_k: [])
    monkeypatch.setattr(app, "gemini_keys_health_check", lambda **_k: {
        "total": 3, "valid": 1, "dead": 1, "exhausted": 1,
        "unknown": 0, "statuses": ["dead", "valid", "exhausted"]})
    settings = app.build_cli_settings(configparser.ConfigParser(interpolation=None))
    settings["ai_enabled"] = True
    _code, report, _errors = app._collect_cli_preflight(settings)
    assert "مفاتيح Gemini" in report
    assert "1 صالح" in report and "1 ميت" in report and "1 مستنفد" in report
    assert SECRET_KEY not in report


# ─────────────────────── القصيرة أولاً ───────────────────────
def test_sort_shorts_first_known_then_unknown_stable():
    items = [
        {"id": "a", "duration": 600},
        {"id": "b"},
        {"id": "c", "duration": 30},
        {"id": "d", "duration": "bad"},
        {"id": "e", "duration": 30},
        {"id": "f", "duration": 0},
    ]
    ordered = app.sort_shorts_first(items)
    assert [it["id"] for it in ordered] == ["c", "e", "a", "b", "d", "f"]
    assert len(ordered) == len(items)


def test_shorts_first_setting_default_and_validation():
    defaults = app.build_cli_settings(configparser.ConfigParser(interpolation=None))
    assert defaults["shorts_first"] is True
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"SETTINGS": {"SHORTS_FIRST": "false"}})
    assert app.build_cli_settings(cfg)["shorts_first"] is False
    bad = configparser.ConfigParser(interpolation=None)
    bad.read_dict({"SETTINGS": {"SHORTS_FIRST": "maybe"}})
    assert any("SHORTS_FIRST" in e for e in validate_configuration(bad))


def test_filter_new_reels_carries_known_duration():
    fresh = app.filter_new_reels(
        [{"url": "https://www.facebook.com/reel/111", "duration": 45},
         {"url": "https://www.facebook.com/reel/222"}],
        set(), set(), set())
    assert fresh[0]["duration"] == 45
    assert "duration" not in fresh[1]


FILE_CONSTANTS = (
    "STATE_FILE", "FAILED_QUEUE_FILE", "UPLOADED_IDS_FILE", "SEEN_IDS_FILE",
    "UPLOAD_RECEIPTS_FILE", "UPLOAD_RECEIPTS_ARCHIVE_FILE", "HISTORY_FILE",
    "RIGHTS_MANIFEST_FILE", "STATS_FILE", "PAGE_STATUS_FILE", "CHANNEL_INDEX_FILE",
    "AI_KEYS_FILE", "PAGES_FILE", "ACCOUNTS_FILE",
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for name in FILE_CONSTANTS:
        monkeypatch.setattr(app, name, str(tmp_path / f"{name.lower()}.json"),
                            raising=False)
    monkeypatch.setattr(app, "_RECEIPTS_COMPACTED", True)
    monkeypatch.setattr(app, "disk_free_gb", lambda: 100.0)
    monkeypatch.setattr(app, "collect_video_stats", lambda *_a, **_k: None)
    monkeypatch.setattr(app, "send_cycle_summary", lambda *_a, **_k: None)
    return tmp_path


def _worker():
    worker = app.App.__new__(app.App)
    worker._stop = threading.Event()
    worker._uiq = queue.Queue()
    worker.stats = {"total_uploaded": 0, "total_failed": 0,
                    "total_downloaded": 0, "daily": {}}
    worker.logs = []
    worker._log = lambda msg, **_kw: worker.logs.append(str(msg))
    worker._emit_page_status = lambda *_a, **_k: None
    worker._safe_quit_driver = lambda *_a, **_k: None
    worker._history_page_index = lambda: {}
    worker._make_shorts_from = lambda *_a, **_k: None
    worker._cleanup_file = lambda *_a, **_k: None
    return worker


def _settings(**over):
    settings = app.build_cli_settings(configparser.ConfigParser(interpolation=None))
    settings.update({
        "account": "acc", "fast_scrape": True,
        "facebook_network_preflight": False, "cookies_enabled": False,
        "dedupe_content": False, "review_before_upload": False,
        "content_review_enabled": False, "ai_enabled": False,
        "local_transcription_enabled": False, "thumbnail_enabled": False,
        "auto_shorts": False, "shorts_cut_enabled": False,
        "logo_enabled": False, "delete_after_upload": False,
        "schedule_enabled": False, "dry_run": True, "dry_run_limit": 0,
        "rights_gate_mode": "operator_confirmed",
        "rights_operator_basis": "owned",
        "rights_operator_statement": "أقر بأنني مالك المادة وأملك حق إعادة نشرها على قناتي.",
        "rights_operator_evidence": "https://example.test/evidence",
        "min_duration": 0, "max_duration": 0, "between_videos": 0,
        "title_optimize": False, "preserve_facebook_title": True,
    })
    settings.update(over)
    return settings


class _Quota:
    used = 0
    daily_limit = 6

    def can_afford(self, *_a, **_k):
        return True

    def register(self, *_a, **_k):
        self.used += 1

    def mark_exhausted(self):
        self.used = self.daily_limit


def test_cycle_processes_shorts_first_and_all_items(monkeypatch, sandbox):
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"video-bytes")
    downloads = []
    # قائمة إعادة بمدد معروفة: طويل، قصير، مجهول
    app.save_failed_queue([
        {"id": "1", "url": "https://www.facebook.com/reel/1",
         "duration": 900, "attempts": 0, "page": "P"},
        {"id": "2", "url": "https://www.facebook.com/reel/2",
         "duration": 20, "attempts": 0, "page": "P"},
        {"id": "3", "url": "https://www.facebook.com/reel/3",
         "attempts": 0, "page": "P"},
    ])
    monkeypatch.setattr(app, "scrape_links_fast", lambda *_a, **_k: [])

    def fake_download(url, page, *_args, **_kwargs):
        downloads.append(url)
        return {"file": str(clip), "title": f"عنوان واضح {url[-1]}",
                "desc": "d", "duration": 60, "source_page": page,
                "source_url": url, "title_generic": False}

    monkeypatch.setattr(app, "download_video", fake_download)
    monkeypatch.setattr(app, "validate_media", lambda *_a, **_k: (True, {}))
    monkeypatch.setattr(app, "finalize_video", lambda path, _log=None: path)
    worker = _worker()
    pages = [{"url": "https://www.facebook.com/SomePage", "name": "SomePage",
              "limit": 10, "scroll": 2}]
    app.App._run_cycle(worker, {"yt": object(), "quota": _Quota(),
                                "account": "acc"}, pages, _settings(), False)
    assert [u[-1] for u in downloads] == ["2", "1", "3"]


# ─────────────────────── تقدم الجسر الحي ───────────────────────
def test_status_progress_payload_redacted_and_cycle_running(monkeypatch):
    monkeypatch.setattr(app, "load_failed_queue", lambda: [])
    monkeypatch.setattr(app, "load_stats", lambda: {})
    app._set_cycle_progress(phase="processing", index=3, total=10,
                            started=True)
    app._set_cycle_progress(last_log=f"مفتاح {SECRET_KEY} تسرب؟ token=abc123")
    payload = app._bridge_status_payload()
    assert payload["cycle_running"] is True
    progress = payload["progress"]
    assert progress["phase"] == "processing"
    assert progress["index"] == 3 and progress["total"] == 10
    assert progress["started_at"]
    assert SECRET_KEY not in json.dumps(payload)
    app._clear_cycle_progress()
    payload = app._bridge_status_payload()
    assert payload["progress"] is None
    assert payload["cycle_running"] is False
