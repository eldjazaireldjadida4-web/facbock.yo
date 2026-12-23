# -*- coding: utf-8 -*-
"""اختبارات انحدار 4.49.58: حصة Gemini، تجريد المصدر، العناوين العامة،
تنقيح الأسرار، وتسرّبات اسم الصفحة الجزئية."""
from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import ai_client
import texttools
from safe_logging import redact_sensitive_text


# ─────────────────────────────── أدوات Gemini ───────────────────────────────
def _http_error(code: int, body: bytes = b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://generativelanguage.googleapis.com", code, "err", {},
        io.BytesIO(body))


class _FakeResp:
    def __init__(self, payload) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, *_args) -> bytes:
        return json.dumps(self._payload).encode("utf-8")


def _text_payload(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def _fake_urlopen(monkeypatch, outcomes):
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return _FakeResp(outcome)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return calls


def _read_json(path, default):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _write_json(path, data):
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _two_keys_file(tmp_path):
    keys_file = str(tmp_path / "ai_keys.json")
    _write_json(keys_file, [
        {"key": "k1", "exhausted_until": "", "last_error": ""},
        {"key": "k2", "exhausted_until": "", "last_error": ""},
    ])
    return keys_file


def _cooldown_seconds(entry, before):
    until = datetime.fromisoformat(entry["exhausted_until"])
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return (until - before).total_seconds()


def _quota_body(quota_id, retry_delay=None):
    details = [{"quotaId": quota_id}]
    if retry_delay is not None:
        details.append({"retryDelay": retry_delay})
    return json.dumps({"error": {
        "code": 429, "status": "RESOURCE_EXHAUSTED", "details": details,
    }}).encode("utf-8")


# ─────────────────────── Gemini: 429 حسب نوع الحصة ───────────────────────
def test_429_per_minute_uses_retry_delay_short_cooldown(monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        _http_error(429, _quota_body(
            "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "37s")),
        _text_payload("جواب"),
    ])
    before = datetime.now(timezone.utc)
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text == "جواب"
    assert 30 <= _cooldown_seconds(updated[0], before) <= 45
    assert "للدقيقة" in updated[0]["last_error"]
    assert updated[1]["exhausted_until"] == ""


def test_429_per_minute_without_retry_delay_cools_about_a_minute(
        monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        _http_error(429, _quota_body(
            "GenerateRequestsPerMinutePerProjectPerModel-FreeTier")),
        _text_payload("جواب"),
    ])
    before = datetime.now(timezone.utc)
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text == "جواب"
    assert 50 <= _cooldown_seconds(updated[0], before) <= 70


def test_429_per_day_cools_until_pacific_midnight_despite_retry_delay(
        monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        _http_error(429, _quota_body(
            "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "37s")),
        _text_payload("جواب"),
    ])
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text == "جواب"
    until_pacific = datetime.fromisoformat(
        updated[0]["exhausted_until"]).astimezone(
            ZoneInfo("America/Los_Angeles"))
    today_pacific = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    assert until_pacific.date() == today_pacific + timedelta(days=1)
    assert (until_pacific.hour, until_pacific.minute) == (0, 5)
    assert "اليومية" in updated[0]["last_error"]


def test_429_unknown_quota_without_retry_delay_keeps_daily_cooldown(
        monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        _http_error(429, b'{"error": {"message": "quota"}}'),
        _text_payload("جواب"),
    ])
    before = datetime.now(timezone.utc)
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text == "جواب"
    # سلوك قديم محافظ: لا تعطيل قصير بلا دليل على حصة دقيقة.
    assert _cooldown_seconds(updated[0], before) > 120


# ─────────────────────── Gemini: الرد الفارغ فشل ───────────────────────
def test_empty_gemini_response_cools_down_and_tries_next_key(
        monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        {"candidates": []},
        _text_payload("جواب حقيقي"),
    ])
    before = datetime.now(timezone.utc)
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text == "جواب حقيقي"
    assert 9 * 60 <= _cooldown_seconds(updated[0], before) <= 11 * 60
    assert "فارغ" in updated[0]["last_error"]


def test_all_keys_empty_response_returns_none(monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        {"candidates": [{"content": {"parts": [{"text": "  "}]}}]},
        {},
    ])
    text, _updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, _write_json)
    assert text is None


# ─────────────────────── Gemini: مفتاح مبطّن بفراغات ───────────────────────
def test_whitespace_padded_key_stripped_before_use_and_fingerprint(
        monkeypatch):
    keys = [{"key": "  padded-key\n", "exhausted_until": "", "last_error": ""}]
    assert ai_client.ai_available_key(keys) == (0, "padded-key")

    calls = _fake_urlopen(monkeypatch, [_text_payload("تم")])
    assert ai_client._gemini_call(
        "اختبر", "  padded-key  ", "gemini-2.5-flash") == "تم"
    headers = {k.lower(): v for k, v in calls[0].header_items()}
    assert headers["x-goog-api-key"] == "padded-key"

    ai_client.clear_dead_keys()
    try:
        ai_client.mark_key_dead("  padded-key ")
        assert ai_client.key_is_dead("padded-key") is True
        assert ai_client.ai_available_key(keys) == (None, None)
    finally:
        ai_client.clear_dead_keys()


def test_check_gemini_key_strips_padded_key():
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen.update({k.lower(): v for k, v in req.header_items()})
        return _FakeResp({})

    assert ai_client.check_gemini_key(
        "  padded-key\n", urlopen=fake_urlopen) == "valid"
    assert seen["x-goog-api-key"] == "padded-key"


# ─────────────────────── Gemini: فشل الحفظ لا يقتل الدورة ───────────────────────
def test_save_ai_keys_failure_is_logged_not_raised(tmp_path):
    def failing_write(_path, _data):
        raise OSError("disk full")

    assert ai_client.save_ai_keys(
        [{"key": "k"}], str(tmp_path / "ai_keys.json"), failing_write) is False

    def failing_harden(_path):
        raise OSError("chmod failed")

    assert ai_client.save_ai_keys(
        [{"key": "k"}], str(tmp_path / "ai_keys.json"), _write_json,
        harden=failing_harden) is False


def test_gemini_generate_survives_key_save_failure(monkeypatch, tmp_path):
    keys_file = _two_keys_file(tmp_path)
    _fake_urlopen(monkeypatch, [
        _http_error(429, _quota_body(
            "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "30s")),
        _text_payload("جواب رغم فشل الحفظ"),
    ])

    def failing_write(_path, _data):
        raise OSError("disk full")

    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, _read_json, failing_write)
    assert text == "جواب رغم فشل الحفظ"
    # الحالة في الذاكرة سارية رغم فشل الكتابة.
    assert updated[0]["exhausted_until"]


# ─────────────────────── ذيل عبارة المصدر وكلمة التوقف الأولى ───────────────────────
def test_source_tail_first_stopword_does_not_swallow_content():
    assert ai_client.strip_source_mentions(
        "منقول من عن المباراة هدف رائع") == "عن المباراة هدف رائع"
    assert ai_client.strip_source_mentions(
        "منقول من في الملعب هدف رائع") == "في الملعب هدف رائع"
    assert ai_client.strip_source_mentions(
        "shared from about the match great goal") == \
        "about the match great goal"


def test_source_tail_legitimate_stripping_kept():
    assert ai_client.strip_source_mentions(
        "هدف رائع منقول من الوطنية TV عن المباراة",
        page_names=["الوطنية TV"]) == "هدف رائع عن المباراة"
    assert ai_client.strip_source_mentions(
        "تقرير منقول من الملعب عن المباراة") == "تقرير عن المباراة"
    # اسم معروف يبدأ بكلمة توقف: يُستهلك مع العبارة ويبقى المحتوى بعده.
    assert ai_client.strip_source_mentions(
        "منقول من اليوم السابع هدف رائع",
        page_names=["اليوم السابع"]) == "هدف رائع"


# ─────────────────────── «المصدر:» وسط السطر والتذييل ───────────────────────
def test_midline_source_label_with_known_page_name_stripped():
    assert ai_client.strip_source_mentions(
        "هدف رائع المصدر: الوطنية TV",
        page_names=["الوطنية TV"]) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "هدف رائع المصدر: الوطنية | ملخص المباراة",
        page_names=["الوطنية TV"]) == "هدف رائع | ملخص المباراة"


def test_attribution_footer_kept_intact():
    footer = "المصدر الأصلي: الوطنية TV"
    assert ai_client.strip_source_mentions(
        f"هدف رائع\n{footer}", page_names=["الوطنية TV"]) == \
        f"هدف رائع\n{footer}"
    assert ai_client.strip_source_mentions(
        "المصدر الأصلي: صفحة الوطنية TV",
        page_names=["الوطنية TV"]) == "المصدر الأصلي: صفحة الوطنية TV"
    with_url = ("هدف رائع\nالمصدر الأصلي: الوطنية TV\n"
                "رابط المقطع الأصلي: https://www.facebook.com/reel/1")
    assert ai_client.strip_source_mentions(
        with_url, page_names=["الوطنية TV"]) == with_url
    assert footer in ai_client.clean_generated_description(
        f"هدف رائع في المباراة\n{footer}", page_names=["الوطنية TV"])


# ─────────────────────── عناوين عامة موسّعة ───────────────────────
def test_standalone_ui_and_cta_titles_are_generic():
    for value in ("Watch now", "Log in", "Content unavailable", "Share",
                  "Like", "Follow", "ريلز", "مقطع", "مباشر", "بث",
                  "اشترك", "تابعنا", "شاهد الآن", "Watch now!",
                  "Watch now #Shorts", "اشترك في القناة"):
        assert texttools.is_generic_title(value) is True, value


def test_cta_compounds_with_real_topic_stay_valid():
    for value in ("بث مباشر: مباراة الأهلي",
                  "اشترك في القناة لمشاهدة مباراة الأهلي",
                  "شاهد الآن: هدف رائع في المباراة",
                  "مباشر من الملعب: وصول الفريق"):
        assert texttools.is_generic_title(value) is False, value


def test_resolution_filesize_and_tatweel_only_titles_are_generic():
    for value in ("1080p", "720p HD", "HD", "480KB", "1.5GB", "ـــ",
                  "1920x1080", "FHD", "500MB"):
        assert texttools.is_generic_title(value) is True, value
    assert texttools.optimize_title("1080p", duration=30) == "Facebook Reel"
    assert texttools.prepare_public_title("480KB") == "مقطع فيديو"
    assert texttools.normalize_generated_title("ـــ") == ""


def test_resolution_with_real_title_stays_valid():
    for value in ("فيديو 1080p رائع", "هدف HD رائع", "HDMI كابل جديد"):
        assert texttools.is_generic_title(value) is False, value


# ─────────────────────── تنقيح الأسرار ───────────────────────
def test_google_oauth_client_secret_redacted_bare():
    cleaned = redact_sensitive_text("secret GOCSPX-abc123XYZ_-def456 end")
    assert "GOCSPX" not in cleaned
    assert "abc123XYZ" not in cleaned


def test_bare_facebook_cookie_assignments_redacted():
    cleaned = redact_sensitive_text(
        "datr=ABC123secret; sb=XYZ789secret; fr=QWE456secret end")
    for secret in ("ABC123secret", "XYZ789secret", "QWE456secret"):
        assert secret not in cleaned
    assert cleaned.count("[REDACTED]") == 3
    # كلمات تبدأ بالأحرف نفسها ليست كوكيز.
    assert redact_sensitive_text("from=paris frame=wide") == \
        "from=paris frame=wide"


# ─────────────────────── تسرّبات جزئية: اسم/مقبض/وسم/نطاق ───────────────────────
def test_partial_page_name_leaks_removed():
    page = ["الوطنية TV"]
    assert ai_client.strip_source_mentions(
        "هدف رائع صفحة الوطنية", page_names=page) == "هدف رائع"
    assert ai_client.clean_generated_title_text(
        "هدف رائع صفحة الوطنية", page_names=page) == "هدف رائع"
    assert ai_client.clean_generated_description(
        "هدف رائع صفحة الوطنية", page_names=page) == "هدف رائع"
    assert ai_client.clean_generated_tags(
        ["صفحة الوطنية", "الوطنية", "رياضة"], page_names=page) == ["رياضة"]
    # اسم هو موضوع المحتوى بلا سياق مصدر يبقى.
    assert ai_client.strip_source_mentions(
        "كرة القدم: هدف رائع", page_names=["كرة القدم"]) == \
        "كرة القدم: هدف رائع"


def test_page_hashtag_and_underscore_tag_leaks_removed():
    page = ["الوطنية TV"]
    assert ai_client.clean_generated_description(
        "هدف رائع #الوطنيةTV #رياضة", page_names=page) == "هدف رائع #رياضة"
    assert ai_client.clean_generated_description(
        "هدف رائع #الوطنية_TV #رياضة", page_names=page) == "هدف رائع #رياضة"
    assert ai_client.clean_generated_tags(
        ["#الوطنيةTV", "الوطنية_TV", "رياضة"], page_names=page) == ["رياضة"]


def test_handle_leaks_removed_from_generated_metadata():
    page = ["الوطنية TV"]
    assert ai_client.clean_generated_title_text(
        "هدف رائع @handle", page_names=page) == "هدف رائع"
    assert ai_client.clean_generated_description(
        "هدف رائع @handle في المباراة", page_names=page) == \
        "هدف رائع في المباراة"
    assert ai_client.clean_generated_tags(
        ["@handle", "رياضة"], page_names=page) == ["رياضة"]
    # بريد إلكتروني ليس مقبضاً.
    assert "user@example.com" in ai_client.clean_generated_description(
        "راسلنا user@example.com عن الهدف", page_names=page)


def test_bare_facebook_domains_removed_cleanly():
    page = ["الوطنية TV"]
    for domain in ("facebook.com", "fb.com", "www.facebook.com/watch?v=1"):
        title = ai_client.clean_generated_title_text(
            f"هدف رائع {domain}", page_names=page)
        assert title == "هدف رائع", domain
        assert ".com" not in title
    assert ai_client.clean_generated_description(
        "هدف رائع على facebook.com في المباراة", page_names=page) == \
        "هدف رائع في المباراة"
    assert ai_client.clean_generated_tags(
        ["facebook.com", "fb.com", "رياضة"], page_names=page) == ["رياضة"]


# ─────────────────────── تكرار الكلمات ───────────────────────
def test_duplicate_word_removal_keeps_double_repetition():
    assert texttools.optimize_title("هدف هدف رائع", duration=90) == \
        "هدف هدف رائع"
    assert texttools.optimize_title("هدف هدف هدف رائع", duration=90) == \
        "هدف هدف رائع"
    assert texttools.optimize_title(
        "هدف هدف هدف هدف رائع رائع رائع", duration=90) == \
        "هدف هدف رائع رائع"
