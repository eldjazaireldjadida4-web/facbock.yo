"""Regression tests for the 4.49.58 audit fixes (main/pipeline scope)."""
from __future__ import annotations

import configparser
import json
import math
import os
import queue
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import fb_youtube_uploader_v49_pro as app
import upload_pipeline as pipe


FILE_CONSTANTS = (
    "STATE_FILE", "FAILED_QUEUE_FILE", "UPLOADED_IDS_FILE", "SEEN_IDS_FILE",
    "UPLOAD_RECEIPTS_FILE", "UPLOAD_RECEIPTS_ARCHIVE_FILE", "HISTORY_FILE",
    "RIGHTS_MANIFEST_FILE", "STATS_FILE", "PAGE_STATUS_FILE",
    "CHANNEL_INDEX_FILE", "AI_KEYS_FILE", "PAGES_FILE", "ACCOUNTS_FILE",
    "BRIDGE_REPORTS_FILE",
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
    monkeypatch.setattr(app, "send_telegram", lambda *_a, **_k: None)
    app._ID_SET_CACHE.clear()
    app._ID_SET_CACHE_STAMPS.clear()
    return tmp_path


def _settings(**overrides):
    settings = app.build_cli_settings(
        configparser.ConfigParser(interpolation=None))
    settings.update({
        "account": "acc", "fast_scrape": True,
        "facebook_network_preflight": False, "cookies_enabled": False,
        "dedupe_content": False, "review_before_upload": False,
        "content_review_enabled": False, "ai_enabled": False,
        "local_transcription_enabled": False, "thumbnail_enabled": False,
        "auto_shorts": False, "shorts_cut_enabled": False,
        "logo_enabled": False, "delete_after_upload": False,
        "schedule_enabled": False, "dry_run": False,
        "rights_gate_mode": "operator_confirmed",
        "rights_operator_basis": "owned",
        "rights_operator_statement":
            "أقر بأنني مالك المادة وأملك حق إعادة نشرها على قناتي.",
        "rights_operator_evidence": "https://example.test/evidence",
        "min_duration": 0, "max_duration": 0, "between_videos": 0,
        "title_optimize": False, "preserve_facebook_title": True,
        "max_attempts": 3,
        "rights_manifest_file": app.RIGHTS_MANIFEST_FILE,
    })
    settings.update(overrides)
    return settings


class _Quota:
    def __init__(self):
        self.used = 0
        self.daily_limit = 6

    def can_afford(self, *_a, **_k):
        return True

    def register(self, *_a, **_k):
        self.used += 1

    def mark_exhausted(self):
        self.used = self.daily_limit


def _worker():
    worker = app.App.__new__(app.App)
    worker._stop = threading.Event()
    worker._uiq = queue.Queue()
    worker._watching = False
    worker._thread = None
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


PAGES = [{"url": "https://www.facebook.com/SomePage", "name": "SomePage",
          "limit": 10, "scroll": 2}]


def _stub(monkeypatch, sandbox, links, download=None, upload=None):
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"video-bytes")
    monkeypatch.setattr(app, "scrape_links_fast", lambda *_a, **_k: links)

    def fake_download(url, page, *_a, **_k):
        return {"file": str(clip), "title": "عنوان تجريبي واضح",
                "desc": "وصف", "duration": 120, "source_page": page,
                "source_url": url, "title_generic": False}

    monkeypatch.setattr(app, "download_video", download or fake_download)
    monkeypatch.setattr(app, "validate_media", lambda *_a, **_k: (True, {}))
    monkeypatch.setattr(app, "finalize_video", lambda path, _log=None: path)

    counter = {"n": 0}

    def fake_upload(_yt, _data, *_a, **kwargs):
        counter["n"] += 1
        video_id = f"video{counter['n']:06d}"[:11]
        kwargs["before_upload"]()
        kwargs["on_confirmed"](video_id)
        return video_id

    monkeypatch.setattr(app, "upload_video", upload or fake_upload)
    return clip


def _run(worker, settings):
    return app.App._run_cycle(
        worker, {"yt": object(), "quota": _Quota(), "account": "acc"},
        PAGES, settings, False)


LINKS3 = [f"https://www.facebook.com/reel/{n}" for n in (111, 222, 333)]


# ── C1: mid-cycle save keeps remainder ────────────────────────────────
def test_c1_mid_cycle_save_keeps_unprocessed_remainder(monkeypatch, sandbox):
    snapshots = []
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")

    def download(url, page, *_a, **_k):
        snapshots.append([i["id"] for i in app.load_failed_queue()])
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    _stub(monkeypatch, sandbox, LINKS3, download=download)
    up, failed = _run(_worker(), _settings())
    assert (up, failed) == (3, 0)
    # At item 2's download, items 2+3 were still on disk; item 1 was
    # removed only after its confirmed upload.
    assert snapshots[0] == ["111", "222", "333"]
    assert snapshots[1] == ["222", "333"]
    assert snapshots[2] == ["333"]
    assert app.load_failed_queue() == []


def test_c1_failure_save_keeps_remainder(monkeypatch, sandbox):
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")
    calls = {"n": 0}

    def download(url, page, *_a, **_k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise app.PipelineFailure("تنزيل", "download_failed", "x", "y",
                                      retryable=True)
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    _stub(monkeypatch, sandbox, LINKS3, download=download)
    up, failed = _run(_worker(), _settings())
    assert up == 2 and failed == 1
    queued = app.load_failed_queue()
    assert [i["id"] for i in queued] == ["111"]
    assert queued[0]["attempts"] == 1


# ── H5 poison pill ────────────────────────────────────────────────────
def test_h5_generic_exception_counts_attempt_and_continues(
        monkeypatch, sandbox):
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")
    calls = {"n": 0}

    def download(url, page, *_a, **_k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("poison")
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    _stub(monkeypatch, sandbox, LINKS3[:2], download=download)
    up, failed = _run(_worker(), _settings())
    assert up == 1 and failed == 1
    queued = app.load_failed_queue()
    assert queued[0]["id"] == "111" and queued[0]["attempts"] == 1
    assert "unexpected_error" in queued[0]["last_error"]


def test_h5_poison_quarantined_at_max_attempts(monkeypatch, sandbox):
    def download(*_a, **_k):
        raise RuntimeError("always")

    _stub(monkeypatch, sandbox, LINKS3[:1], download=download)
    up, failed = _run(_worker(), _settings(max_attempts=1))
    assert (up, failed) == (0, 1)
    queued = app.load_failed_queue()
    assert queued[0]["last_error"] == "abandoned"
    assert "111" in app.load_seen_ids()


# ── H7 auth circuit breaker ───────────────────────────────────────────
def test_h7_auth_result_aborts_without_attempt_or_hold(monkeypatch, sandbox):
    app.save_failed_queue([{
        "id": "111", "url": LINKS3[0], "page": "P", "attempts": 1,
        "last_error": "temporary", "title_hint": "hint"}])
    downloads = []
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")

    def download(url, page, *_a, **_k):
        downloads.append(url)
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    def upload(_yt, _data, *_a, **kwargs):
        kwargs["before_upload"]()
        return app.AUTH_ERROR

    _stub(monkeypatch, sandbox, LINKS3, download=download, upload=upload)
    worker = _worker()
    up, failed = _run(worker, _settings())
    assert up == 0 and failed == 1
    assert len(downloads) == 1  # remaining items never attempted
    queued = {i["id"]: i for i in app.load_failed_queue()}
    assert set(queued) == {"111", "222", "333"}
    assert queued["111"]["attempts"] == 1  # not counted
    assert queued["111"]["last_error"] == "temporary"  # no policy hold


def test_h7_auth_exception_aborts_cycle(monkeypatch, sandbox):
    def download(*_a, **_k):
        raise RuntimeError("invalid_grant: token revoked")

    _stub(monkeypatch, sandbox, LINKS3, download=download)
    up, failed = _run(_worker(), _settings())
    assert (up, failed) == (0, 1)
    assert {i["id"] for i in app.load_failed_queue()} == {"111", "222", "333"}
    assert all(i.get("attempts", 0) == 0 for i in app.load_failed_queue())


def test_upload_pipeline_auth_status_is_auth_error(monkeypatch, tmp_path):
    from googleapiclient.errors import HttpError
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"v")

    class Resp:
        status = 401
        reason = "Unauthorized"

    body = json.dumps({"error": {"errors": [{"reason": "authError"}]}}).encode()

    class YT:
        def videos(self):
            return self

        def insert(self, **_kw):
            raise HttpError(Resp(), body)

    result = pipe.upload_video(
        YT(), {"file": str(clip), "title": "t", "desc": "d"}, retries=1)
    assert result == app.AUTH_ERROR


# ── H8 dry-run non-destructive ────────────────────────────────────────
def test_h8_dry_run_requeues_fresh_preserves_status_no_stats(
        monkeypatch, sandbox):
    app.save_failed_queue([{
        "id": "111", "url": LINKS3[0], "page": "P", "attempts": 2,
        "last_error": "rights_review_required",
        "failed_at": time.time() - 20 * 86400}])  # would be pruned live
    _stub(monkeypatch, sandbox, LINKS3[:2])
    worker = _worker()
    up, failed = _run(worker, _settings(
        dry_run=True, dry_run_limit=0, schedule_enabled=True))
    assert up == 0
    queued = {i["id"]: i for i in app.load_failed_queue()}
    # Old item not pruned, status/attempts preserved; fresh requeued.
    assert queued["111"]["last_error"] == "rights_review_required"
    assert queued["111"]["attempts"] == 2
    assert "222" in queued and queued["222"].get("attempts", 0) == 0
    assert worker.stats["total_downloaded"] == 0
    assert app.load_seen_ids() == set()
    # Schedule slot not consumed.
    assert "next_publish_at" not in app.load_state()


def test_h8_dry_run_rights_hold_not_created(monkeypatch, sandbox):
    _stub(monkeypatch, sandbox, LINKS3[:1])
    _run(_worker(), _settings(
        dry_run=True, dry_run_limit=0, rights_gate_mode="strict",
        rights_auto_draft=False,
        rights_operator_statement="", rights_operator_evidence=""))
    queued = app.load_failed_queue()
    assert queued and queued[0]["last_error"] != "rights_review_required"


def test_h8_handle_failure_dry_preserves_status(monkeypatch):
    monkeypatch.setattr(app, "save_failed_queue", lambda q: None)
    worker = _worker()
    failed_q = []
    item = {"id": "x", "url": "u", "attempts": 2,
            "last_error": "duplicate_review_required"}
    app.App._handle_failure(worker, failed_q, set(), item, "boom",
                            {"dry_run": True, "max_attempts": 3})
    assert failed_q[0]["attempts"] == 2
    assert failed_q[0]["last_error"] == "duplicate_review_required"


# ── H6 shorts marker ──────────────────────────────────────────────────
def test_h6_shorts_marker_survives_cycle(monkeypatch, sandbox):
    marker = {"id": "999_shorts", "url": "https://www.facebook.com/reel/999",
              "page": "P", "attempts": 0, "shorts_of": "999",
              "last_error": app.UPLOAD_RESULT_UNKNOWN}
    app.save_failed_queue([marker])
    _stub(monkeypatch, sandbox, LINKS3[:1])
    up, _failed = _run(_worker(), _settings())
    assert up == 1
    assert [i["id"] for i in app.load_failed_queue()] == ["999_shorts"]


def _shorts_harness(monkeypatch, sandbox, result):
    source = sandbox / "source.mp4"
    source.write_bytes(b"video")
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"clip")
    rights_record = {
        "rights_basis": "owned", "evidence_reference": "",
        "original_contribution": "مساهمة أصلية كافية للمراجعة في هذا الاختبار.",
        "duplicate_review_note": "",
        "source_url": "https://www.facebook.com/reel/1", "attested": True}
    worker = _worker()
    settings = {"dry_run": False, "review_before_upload": True,
                "allow_public_automation": False,
                "rights_manifest_file": str(sandbox / "rights.json"),
                "privacy": "private", "schedule_enabled": False,
                "tags": ["Facebook"], "category": "22",
                "content_review_enabled": False, "thumbnail_enabled": False}
    quota = SimpleNamespace(used=1, daily_limit=8, mark_exhausted=lambda: None)
    monkeypatch.setattr(app, "create_thumbnail_preview", lambda *_a: (None, None))
    monkeypatch.setattr(app, "get_rights_record", lambda *_a: None)
    monkeypatch.setattr(app, "save_rights_record", lambda *_a: None)
    monkeypatch.setattr(app, "_audio_rms_per_second", lambda _s: {0: -2})
    monkeypatch.setattr(app, "find_hot_segment", lambda *_a, **_k: (0, 30))
    monkeypatch.setattr(app, "cut_shorts_clip", lambda *_a, **_k: str(clip))
    monkeypatch.setattr(app, "validate_media",
                        lambda *_a, **_k: (True, {"duration": 30}))
    monkeypatch.setattr(app, "wait_for_review_decision", lambda *_a: {
        "action": "approve", "title": "Reviewed Shorts",
        "description": "desc", "privacy": "unlisted",
        "rights_record": rights_record, "thumbnail_path": None})
    monkeypatch.setattr(app, "append_history", lambda rec: True)
    monkeypatch.setattr(app, "persist_upload_receipt", lambda *_a, **_k: None)
    monkeypatch.setattr(app, "save_uploaded_id", lambda *_a: None)
    monkeypatch.setattr(app, "send_telegram", lambda *_a, **_k: None)

    def fake_upload(_yt, _data, *_a, **kwargs):
        kwargs["before_upload"]()
        return result

    monkeypatch.setattr(app, "upload_video", fake_upload)
    remainder = {"id": "222", "url": LINKS3[1], "page": "P",
                 "attempts": 0, "last_error": "مؤجل"}
    failed_q = [dict(remainder)]
    app.App._make_shorts_from(
        worker, {"yt": object(), "quota": quota, "account": "acc"}, settings,
        {"id": "reel-1", "url": "https://www.facebook.com/reel/1",
         "page": "Page"},
        {"title": "Original", "desc": "d", "duration": 120,
         "file": str(source), "duplicate_matches": []},
        set(), failed_q=failed_q)
    return failed_q


def test_h6_shorts_marker_threaded_and_kept_on_unknown(monkeypatch, sandbox):
    failed_q = _shorts_harness(monkeypatch, sandbox,
                               app.UPLOAD_RESULT_UNKNOWN)
    assert {i["id"] for i in failed_q} == {"222", "reel-1_shorts"}
    assert {i["id"] for i in app.load_failed_queue()} == {
        "222", "reel-1_shorts"}


def test_h6_shorts_marker_cleared_on_definitive_rejected(
        monkeypatch, sandbox):
    failed_q = _shorts_harness(monkeypatch, sandbox, app.UPLOAD_REJECTED)
    assert [i["id"] for i in failed_q] == ["222"]
    assert [i["id"] for i in app.load_failed_queue()] == ["222"]


# ── policy holds full fields + immediate save ─────────────────────────
def test_policy_hold_full_fields_saved_immediately(monkeypatch, sandbox):
    saved = []
    real_save = app.save_failed_queue
    monkeypatch.setattr(app, "save_failed_queue",
                        lambda q: (saved.append([dict(i) for i in q]),
                                   real_save(q))[1])
    _stub(monkeypatch, sandbox, LINKS3[:1])
    _run(_worker(), _settings(
        rights_gate_mode="strict", rights_auto_draft=False,
        rights_operator_statement="", rights_operator_evidence=""))
    holds = [i for batch in saved for i in batch
             if i.get("last_error") == "rights_review_required"]
    assert holds, "hold must be saved when created, not only at cycle end"
    assert holds[0]["title_hint"] == "" or "title_hint" in holds[0]
    assert "attempts" in holds[0] and "failed_at" in holds[0]


# ── bridge token H2/H4/force ──────────────────────────────────────────
STRONG = "A" * 32


def _write_bridge_config(path, enabled="true", token=STRONG):
    path.write_text(
        f"[SETTINGS]\nACCOUNT = acc\n[BRIDGE]\nENABLED = {enabled}\nPORT = 8765\nTOKEN = {token}\n",
        encoding="utf-8")


def test_bridge_token_provider_strength_and_disable(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.ini"
    monkeypatch.setattr(app, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(app, "_bridge_force_enabled", False)
    _write_bridge_config(cfg_file)
    assert app._bridge_token_provider() == STRONG
    _write_bridge_config(cfg_file, token="short")
    assert app._bridge_token_provider() == ""  # weak rotation denied
    _write_bridge_config(cfg_file, token="é" * 30)
    assert app._bridge_token_provider() == ""  # non-ASCII denied
    _write_bridge_config(cfg_file, token="A" * 20 + " B" * 5)
    assert app._bridge_token_provider() == ""  # spaces denied
    _write_bridge_config(cfg_file, enabled="false")
    assert app._bridge_token_provider() == ""


def test_bridge_token_provider_fails_closed_on_reload_error(
        monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.ini"
    monkeypatch.setattr(app, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(app, "_bridge_force_enabled", False)
    _write_bridge_config(cfg_file)
    assert app._bridge_token_provider() == STRONG
    cfg_file.write_text("[BRIDGE\nnot ini at all {{{", encoding="utf-8")
    assert app._bridge_token_provider() == ""  # no stale-token fallback


def test_bridge_force_enable_authenticates_when_disabled(
        monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.ini"
    monkeypatch.setattr(app, "CONFIG_FILE", str(cfg_file))
    _write_bridge_config(cfg_file, enabled="false")
    monkeypatch.setattr(app, "_bridge_force_enabled", True)
    assert app._bridge_token_provider() == STRONG
    monkeypatch.setattr(app, "_bridge_force_enabled", False)
    assert app._bridge_token_provider() == ""


def test_sync_bridge_force_enable_sets_provider_mode(monkeypatch, tmp_path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"BRIDGE": {"ENABLED": "false", "PORT": "8765",
                              "TOKEN": STRONG, "AUTOSTART": "false"}})
    monkeypatch.setattr(app, "config", cfg)
    cfg_file = tmp_path / "config.ini"
    _write_bridge_config(cfg_file, enabled="false")
    monkeypatch.setattr(app, "CONFIG_FILE", str(cfg_file))
    captured = {}

    class FakeServer:
        running = True
        port = 8765

        def __init__(self, **kwargs):
            captured.update(kwargs)

        def start(self):
            pass

        def stop(self):
            self.running = False

    monkeypatch.setattr(app.bridge_module, "BridgeServer", FakeServer)
    monkeypatch.setattr(app, "_bridge_server", None)
    monkeypatch.setattr(app, "_bridge_server_key", None)
    server, error = app.sync_bridge_server(force_enable=True)
    try:
        assert error is None and server is not None
        # Provider authenticates with the configured token even though
        # ENABLED=false; it does not run unauthenticated.
        assert captured["token_provider"]() == STRONG
    finally:
        app.stop_bridge_server()
    assert app._bridge_token_provider() == ""


# ── GUI onoff / unknown preserve / dirty save ─────────────────────────
class _Var:
    def __init__(self, value=None):
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        self._value = value


def _bare_gui():
    worker = app.App.__new__(app.App)
    for name in (
            "acc_var", "priv_var", "headless_var", "del_after_var",
            "remove_tags_var", "dry_run_var", "update_check_var",
            "fast_scrape_var", "autostart_var", "cat_var",
            "preserve_facebook_title_var", "title_opt_var",
            "omit_source_page_name_var", "auto_shorts_var", "auto_tags_var",
            "dedupe_var", "logo_enabled_var", "logo_path_var",
            "logo_pos_var", "cover_old_var", "plate_var", "secondary_var",
            "secondary_cover_var", "review_before_upload_var",
            "rights_auto_draft_var", "rights_gate_var", "rights_basis_var",
            "thumbnail_var", "shorts_cut_var", "sched_var",
            "cookies_path_var", "cookies_enabled_var", "tg_errors_var",
            "bridge_enabled_var", "bridge_autostart_var", "ai_enabled_var",
            "ai_model_var", "ai_style_var", "local_transcription_var",
            "transcription_model_var", "transcription_device_var",
            "content_review_enabled_var", "allow_public_automation_var",
            "cutter_root_var", "cutter_python_var"):
        setattr(worker, name, _Var())
    worker.acc_combo = {"values": ["account1"]}
    return worker


def test_gui_onoff_accepts_on_and_getboolean_spellings():
    worker = _bare_gui()
    for spelling in ("on", "ON", " true ", "yes", "1"):
        app.App._apply_ui_values(
            worker, {("SETTINGS", "HEADLESS"): spelling})
        assert worker.headless_var.get() is True, spelling
    for spelling in ("off", "false", "no", "0", "maybe"):
        app.App._apply_ui_values(
            worker, {("SETTINGS", "HEADLESS"): spelling})
        assert worker.headless_var.get() is False, spelling


def test_gui_unknown_values_preserved():
    worker = _bare_gui()
    app.App._apply_ui_values(worker, {
        ("SETTINGS", "ACCOUNT"): "future-account",
        ("SETTINGS", "PRIVACY"): "future-privacy",
        ("STUDIO", "CATEGORY"): "99",
        ("STUDIO", "LOGO_POSITION"): "وسط",
        ("AI", "MODEL"): "gemini-future",
        ("AI", "STYLE"): "أسلوب جديد",
        ("AI", "TRANSCRIPTION_MODEL"): "huge",
        ("STUDIO", "RIGHTS_GATE_MODE"): "future_mode",
    })
    assert worker.acc_var.get() == "future-account"
    assert worker.priv_var.get() == "future-privacy"
    assert worker.cat_var.get() == "99"
    assert worker.logo_pos_var.get() == "وسط"
    assert worker.ai_model_var.get() == "gemini-future"
    assert worker.ai_style_var.get() == "أسلوب جديد"
    assert worker.transcription_model_var.get() == "huge"
    assert worker.rights_gate_var.get() == "future_mode"


def test_gui_save_only_changed_keys_preserves_external_bridge(
        monkeypatch, tmp_path):
    worker = _bare_gui()
    worker._log = lambda *_a, **_k: None
    worker._sync_bridge_from_ui = lambda: None
    baseline = {("BRIDGE", "TOKEN"): "old-token",
                ("BRIDGE", "ENABLED"): "false",
                ("BRIDGE", "AUTOSTART"): "false",
                ("SETTINGS", "HEADLESS"): "on"}
    worker._ui_values_baseline = dict(baseline)
    collected = dict(baseline)
    collected[("SETTINGS", "HEADLESS")] = "true"  # same bool, not a change
    worker._collect_ui_values = lambda: dict(collected)
    saved = {}
    monkeypatch.setattr(app, "save_ui_values",
                        lambda values, path=None: saved.update(values) or True)
    assert app.App._save_ui_settings(worker) is True
    assert saved == {}  # nothing clobbered, bridge keys untouched

    collected[("SETTINGS", "HEADLESS")] = "false"
    assert app.App._save_ui_settings(worker) is True
    assert saved == {("SETTINGS", "HEADLESS"): "false"}


# ── publish slots ─────────────────────────────────────────────────────
def test_publish_peek_does_not_consume_and_horizon_capped(
        monkeypatch, sandbox):
    state = {"next_publish_at": "2999-01-01T00:00:00+00:00"}
    monkeypatch.setattr(app, "load_state", lambda: dict(state))
    monkeypatch.setattr(app, "save_state",
                        lambda s: state.update(s))
    # upload_pipeline reaches state via the main module hook.
    pub = pipe.peek_publish_time(20, 20)
    horizon = datetime.now(timezone.utc) + timedelta(days=30)
    assert pub <= horizon
    assert state["next_publish_at"].startswith("2999")  # peek: no write
    pipe.commit_publish_time(pub)
    stored = datetime.fromisoformat(state["next_publish_at"])
    assert stored <= horizon + timedelta(minutes=1)


def test_publish_failure_does_not_consume_slot(monkeypatch, sandbox):
    def upload(_yt, _data, *_a, **kwargs):
        kwargs["before_upload"]()
        return app.UPLOAD_REJECTED

    _stub(monkeypatch, sandbox, LINKS3[:1], upload=upload)
    _run(_worker(), _settings(schedule_enabled=True))
    assert "next_publish_at" not in app.load_state()


def test_publish_success_commits_slot(monkeypatch, sandbox):
    _stub(monkeypatch, sandbox, LINKS3[:1])
    up, _ = _run(_worker(), _settings(schedule_enabled=True))
    assert up == 1
    assert app.load_state().get("next_publish_at")


# ── quota ─────────────────────────────────────────────────────────────
def _quota_state(monkeypatch, initial, today="2026-10-17"):
    state = dict(initial)
    monkeypatch.setattr(app, "load_state", lambda: dict(state))

    def save(updated):
        state.clear()
        state.update(updated)

    monkeypatch.setattr(app, "save_state", save)
    moment = datetime.fromisoformat(today + "T12:00:00+00:00")
    monkeypatch.setattr(app, "pt_now", lambda: moment)
    return state


def test_quota_rereads_disk_and_merges(monkeypatch):
    state = _quota_state(monkeypatch, {
        "youtube_uploads_used": 2, "youtube_uploads_date": "2026-10-17"})
    first = app.QuotaManager(6)
    second = app.QuotaManager(6)
    first.register()
    second.register()  # stale copy must not lose first's registration
    assert state["youtube_uploads_used"] == 4
    assert first.can_afford(2) and not first.can_afford(3)


def test_quota_date_never_moves_backwards(monkeypatch):
    state = _quota_state(monkeypatch, {
        "youtube_uploads_used": 5, "youtube_uploads_date": "2026-10-20"})
    quota = app.QuotaManager(6)
    assert quota.date == "2026-10-20"
    assert quota.used == 5
    quota.register()
    assert state["youtube_uploads_date"] == "2026-10-20"
    assert state["youtube_uploads_used"] == 6


def test_quota_mark_exhausted_uses_max(monkeypatch):
    state = _quota_state(monkeypatch, {
        "youtube_uploads_used": 9, "youtube_uploads_date": "2026-10-17"})
    quota = app.QuotaManager(6)
    quota.mark_exhausted()
    assert quota.used == 9
    assert state["youtube_uploads_used"] == 9


def test_quota_refund_after_disk_merge(monkeypatch):
    state = _quota_state(monkeypatch, {
        "youtube_uploads_used": 3, "youtube_uploads_date": "2026-10-17"})
    quota = app.QuotaManager(6)
    quota.refund()
    assert quota.used == 2
    assert state["youtube_uploads_used"] == 2


# ── nested state normalize ────────────────────────────────────────────
def test_nested_state_schema_normalized(sandbox):
    Path(app.STATE_FILE).write_text(json.dumps({
        "ai_cache": ["bad"], "title_fingerprints": {"x": 1},
        "content_sha256": "bad", "video_frame_fingerprints": {"x": 1},
        "video_stats": [1, 2], "next_publish_at": {"x": 1},
        "youtube_uploads_used": "3", "custom_key": {"keep": True},
    }), encoding="utf-8")
    state = app.load_state()
    assert state["ai_cache"] == {}
    assert state["title_fingerprints"] == []
    assert state["content_sha256"] == []
    assert state["video_frame_fingerprints"] == []
    assert state["video_stats"] == {}
    assert state["next_publish_at"] == ""
    assert state["youtube_uploads_used"] == 3
    assert state["custom_key"] == {"keep": True}
    assert app.is_duplicate_content("عنوان ما") is False
    assert app.is_known_media_hash("abc") is False


def test_queue_wrong_type_fields_normalized(sandbox):
    Path(app.FAILED_QUEUE_FILE).write_text(json.dumps([{
        "id": "1", "url": "https://www.facebook.com/reel/1",
        "page": {"bad": 1}, "attempts": "2", "duration": "bad",
        "last_error": ["x"], "failed_at": "nan",
    }]), encoding="utf-8")
    item = app.load_failed_queue()[0]
    assert item["page"] == "" and item["attempts"] == 2
    assert "duration" not in item and item["last_error"] == ""


# ── ID cache mtime ────────────────────────────────────────────────────
def test_id_cache_mtime_invalidation(tmp_path):
    path = str(tmp_path / "seen.txt")
    Path(path).write_text("a\n", encoding="utf-8")
    assert app._load_id_set(path) == {"a"}
    Path(path).write_text("a\nb\n", encoding="utf-8")
    os.utime(path, ns=(time.time_ns() + 10**9,) * 2)
    assert app._load_id_set(path) == {"a", "b"}
    os.unlink(path)
    assert app._load_id_set(path) == set()


# ── shorts-first aging ────────────────────────────────────────────────
def test_shorts_first_age_weighted():
    now = time.time()
    fresh_short = {"id": "fresh", "duration": 20}
    aged_2d_long = {"id": "aged2", "duration": 900,
                    "failed_at": now - 2 * 86400}
    aged_10d_unknown = {"id": "aged10", "failed_at": now - 10 * 86400}
    ordered = app.sort_shorts_first(
        [fresh_short, aged_2d_long, aged_10d_unknown])
    assert [i["id"] for i in ordered] == ["aged10", "aged2", "fresh"]


# ── history report / append NaN ───────────────────────────────────────
def test_append_history_nan_safe(sandbox):
    assert app.append_history({
        "status": "x", "value": math.nan, "nested": {"v": math.inf},
        "items": [math.nan, 1]}) is True
    line = Path(app.HISTORY_FILE).read_text(encoding="utf-8").strip()
    record = json.loads(line)  # strict JSON, no NaN/Infinity tokens
    assert record["value"] == "nan"
    assert "NaN" not in line and "Infinity" not in line


def test_history_report_clean_print(sandbox):
    Path(app.HISTORY_FILE).write_text("\n".join([
        json.dumps({"status": {"bad": "dict"}, "youtube_id": {"x": 1},
                    "ts": {"y": 2}}),
        json.dumps({"status": "uploaded\ninjected",
                    "youtube_id": "abcdefghijk",
                    "ts": "2026-01-01T00:00:00+00:00"}),
        json.dumps({"status": "uploaded", "youtube_id": "abcdefghijk",
                    "ts": "2026-01-02T00:00:00+00:00"}),
    ]) + "\n", encoding="utf-8")
    out = []
    assert app.run_history_report(
        print_fn=out.append, history_path=app.HISTORY_FILE) == 0
    text = "\n".join(out)
    assert "{'bad'" not in text and "{'x'" not in text
    assert "injected" in text  # cleaned to one line, not raw newline
    assert all("\n" not in line for line in out)


# ── save_ai_keys failure shield ───────────────────────────────────────
def test_save_ai_keys_failure_does_not_raise(monkeypatch):
    def boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(app.ai_client, "save_ai_keys", boom)
    assert app.save_ai_keys([{"key": "K"}]) is False


def test_gemini_generate_failure_does_not_raise(monkeypatch):
    def boom(*_a, **_k):
        raise OSError("key store write failed")

    monkeypatch.setattr(app.ai_client, "gemini_generate", boom)
    text, keys = app.gemini_generate("prompt", "model")
    assert text is None and keys == []
