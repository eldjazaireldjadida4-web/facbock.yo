"""Regression tests for the 4.49.58 audit-2 auth defects.

1. Quota registered before the chunk loop must be refunded when
   next_chunk() definitively refuses (auth / channel limit / quota /
   rejected) — no upload was published.
2. A Shorts auth/quota failure must abort the item loop so the next
   item is not downloaded or attempted.
3. A Facebook download 401 ("HTTP Error 401: Unauthorized") is a
   download failure with a counted attempt, not YouTube auth.
4. A channel-index 401/403 must trip youtube_auth_required instead
   of silently looping (stale cache / unverified pause) in watch mode.
"""
from __future__ import annotations

import configparser
import json
import queue
import threading

import pytest
from googleapiclient.errors import HttpError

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
    app._channel_index_fail.update({"account": "", "at": 0.0})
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
        self.refunds = 0

    def can_afford(self, *_a, **_k):
        return True

    def register(self, *_a, **_k):
        self.used += 1

    def refund(self, *_a, **_k):
        self.refunds += 1
        self.used = max(0, self.used - 1)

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
LINKS3 = [f"https://www.facebook.com/reel/{n}" for n in (111, 222, 333)]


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


def _run(worker, settings, ctx=None):
    ctx = ctx if ctx is not None else {
        "yt": object(), "quota": _Quota(), "account": "acc"}
    result = app.App._run_cycle(worker, ctx, PAGES, settings, False)
    return result, ctx


def _http_error(status, reason):
    class Resp:
        pass

    resp = Resp()
    resp.status = status
    resp.reason = "Error"
    body = json.dumps(
        {"error": {"errors": [{"reason": reason}]}}).encode()
    return HttpError(resp, body)


# ── 1. quota refund when next_chunk() refuses ────────────────────────
@pytest.mark.parametrize("status,reason,expected", [
    (401, "authError", app.AUTH_ERROR),
    (403, "authError", app.AUTH_ERROR),
    (403, "uploadLimitExceeded", "CHANNEL_LIMIT_ERROR"),
    (403, "quotaExceeded", "QUOTA_ERROR"),
    (400, "invalidVideoMetadata", app.UPLOAD_REJECTED),
])
def test_next_chunk_refusal_refunds_registered_quota(
        tmp_path, status, reason, expected):
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"v")
    quota = _Quota()

    class Request:
        def next_chunk(self):
            raise _http_error(status, reason)

    class YT:
        def videos(self):
            return self

        def insert(self, **_kw):
            return Request()  # insert() succeeds; failure is in chunks

    result = pipe.upload_video(
        YT(), {"file": str(clip), "title": "عنوان واضح للاختبار",
               "desc": "d"},
        retries=1, quota_manager=quota)
    assert result == expected
    assert quota.used == 0
    assert quota.refunds == 1


def test_next_chunk_unknown_outcome_keeps_quota(tmp_path, monkeypatch):
    """Session-expired (404) may have published: no refund."""
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"v")
    quota = _Quota()

    class Request:
        def next_chunk(self):
            raise _http_error(404, "videoNotFound")

    class YT:
        def videos(self):
            return self

        def insert(self, **_kw):
            return Request()

    result = pipe.upload_video(
        YT(), {"file": str(clip), "title": "عنوان واضح للاختبار",
               "desc": "d"},
        retries=1, quota_manager=quota)
    assert result == app.UPLOAD_RESULT_UNKNOWN
    assert quota.used == 1
    assert quota.refunds == 0


# ── 2. Shorts auth/quota aborts the item loop ────────────────────────
@pytest.mark.parametrize("flag", ["youtube_auth_required", "quota_exhausted"])
def test_shorts_breaker_flag_stops_next_item(monkeypatch, sandbox, flag):
    downloads = []
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")

    def download(url, page, *_a, **_k):
        downloads.append(url)
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    _stub(monkeypatch, sandbox, LINKS3, download=download)
    worker = _worker()

    def shorts(ctx, *_a, **_k):
        ctx[flag] = True
        if flag == "quota_exhausted":
            ctx["quota"].mark_exhausted()

    worker._make_shorts_from = shorts
    (up, _failed), ctx = _run(
        worker, _settings(shorts_cut_enabled=True))
    assert up == 1
    assert len(downloads) == 1  # items 222/333 never downloaded
    assert ctx[flag] is True
    queued = {i["id"]: i for i in app.load_failed_queue()}
    assert set(queued) == {"222", "333"}
    assert all(i.get("attempts", 0) == 0 for i in queued.values())


# ── 3. Facebook download 401 is not YouTube auth ─────────────────────
def test_download_401_counts_attempt_and_cycle_continues(
        monkeypatch, sandbox):
    downloads = []
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"v")

    def download(url, page, *_a, **_k):
        downloads.append(url)
        if len(downloads) == 1:
            raise app.PipelineFailure(
                "استخراج Facebook", "download_failed",
                "ERROR: [facebook] HTTP Error 401: Unauthorized",
                "تحقق من صلاحية الرابط والجلسة ثم أعد المحاولة.",
                retryable=True)
        return {"file": str(clip), "title": "عنوان واضح", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    _stub(monkeypatch, sandbox, LINKS3[:2], download=download)
    (up, failed), ctx = _run(_worker(), _settings())
    assert (up, failed) == (1, 1)
    assert len(downloads) == 2  # cycle did not abort as YouTube auth
    assert not ctx.get("youtube_auth_required")
    queued = app.load_failed_queue()
    assert [i["id"] for i in queued] == ["111"]
    assert queued[0]["attempts"] == 1  # attempt counted


def test_is_auth_failure_ignores_download_pipeline_failures():
    download_401 = app.PipelineFailure(
        "استخراج Facebook", "download_failed",
        "HTTP Error 401: Unauthorized", "أعد المحاولة")
    facebook_auth = app.PipelineFailure(
        "جلسة Facebook", "facebook_auth_required",
        "Unauthorized", "حدّث الجلسة")
    youtube_auth = app.PipelineFailure(
        "رفع YouTube", app.AUTH_ERROR, "Unauthorized", "جدّد الدخول")
    assert app._is_auth_failure(download_401) is False
    assert app._is_auth_failure(facebook_auth) is False
    assert app._is_auth_failure(youtube_auth) is True
    # Genuine credential failures still trip the breaker.
    assert app._is_auth_failure(
        RuntimeError("invalid_grant: token revoked")) is True
    assert app._is_auth_failure(_http_error(401, "authError")) is True


# ── 4. channel-index auth trips the breaker ──────────────────────────
def test_channel_index_auth_aborts_cycle_without_download(
        monkeypatch, sandbox):
    downloads = []

    def download(url, page, *_a, **_k):
        downloads.append(url)
        raise AssertionError("must not download after channel auth failure")

    _stub(monkeypatch, sandbox, LINKS3[:2], download=download)

    def fetch(*_a, **_k):
        raise _http_error(401, "authError")

    monkeypatch.setattr(app, "fetch_channel_video_index", fetch)
    worker = _worker()
    (up, failed), ctx = _run(worker, _settings(dedupe_content=True))
    assert up == 0 and failed == 1
    assert downloads == []
    assert ctx.get("youtube_auth_required") is True
    queued = {i["id"]: i for i in app.load_failed_queue()}
    assert set(queued) == {"111", "222"}
    assert all(i.get("attempts", 0) == 0 for i in queued.values())


def _channel_client(error):
    class Execute:
        def execute(self):
            raise error

    class YT:
        def channels(self):
            return self

        def list(self, **_kw):
            return Execute()

    return YT()


def _seed_stale_cache(sandbox):
    app._write_json(app.CHANNEL_INDEX_FILE, {
        "account_key": "acc",
        "fetched_at": 0,
        "videos": [{"video_id": "cached", "title": "عنوان محفوظ",
                    "duration": 30}],
    })


@pytest.mark.parametrize("status,reason", [
    (401, "authError"), (403, "authError"), (403, "insufficientPermissions"),
])
def test_channel_index_auth_not_swallowed_by_stale_cache(
        sandbox, status, reason):
    _seed_stale_cache(sandbox)
    with pytest.raises(HttpError):
        app.fetch_channel_video_index(
            _channel_client(_http_error(status, reason)),
            "acc", force=True)


def test_channel_index_quota_403_still_uses_stale_cache(sandbox):
    """A quota 403 is not an auth failure; stale-cache fallback stays."""
    _seed_stale_cache(sandbox)
    stale = app.fetch_channel_video_index(
        _channel_client(_http_error(403, "quotaExceeded")),
        "acc", force=True)
    assert [v["video_id"] for v in stale] == ["cached"]
    assert stale[0]["_stale_index"] is True
