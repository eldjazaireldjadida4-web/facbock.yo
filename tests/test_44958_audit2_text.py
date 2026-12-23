# -*- coding: utf-8 -*-
"""اختبارات انحدار التدقيق الثاني لـ4.49.58 (نص/AI): أطول عبارة مصدر،
عناوين عامة تقنية/دعوات، تسرّبات مصدر بنقطتين ونطاقات مختصرة،
وتصنيف Gemini 429 بحقل quotaId."""
from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import ai_client
import texttools

PAGE = ["الوطنية TV"]


# ─────────────── 9: أطول عبارة مصدر تُستهلك في مطابقة واحدة ───────────────
def test_longest_source_phrase_consumed_in_one_match():
    # «صفحة <الاسم>» كانت تُستهلك أولاً فيبقى «منقول من هدف رائع»
    # وذيل العبارة يبتلع العنوان كله فيعود فارغاً.
    assert ai_client.strip_source_mentions(
        "منقول من صفحة الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع"
    for prefix in ("منقول عن صفحة", "نقل من صفحة", "منشور على صفحة",
                   "أعيد نشره من صفحة", "إعادة نشر عبر قناة"):
        assert ai_client.strip_source_mentions(
            f"{prefix} الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع", prefix


def test_no_dangling_preposition_after_page_name_strip():
    # كانا يعودان «من هدف رائع» و«بواسطة هدف رائع».
    assert ai_client.strip_source_mentions(
        "من صفحة الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "بواسطة صفحة الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "من الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "هدف رائع بواسطة صفحة الوطنية TV في المباراة",
        page_names=PAGE) == "هدف رائع في المباراة"
    assert ai_client.strip_source_mentions(
        "هدف رائع منقول من صفحة الوطنية TV عن المباراة",
        page_names=PAGE) == "هدف رائع عن المباراة"


def test_page_name_as_topic_still_kept():
    # بداية الاسم وحدها بعد «من» قد تكون محتوى، والاسم بلا إشارة
    # مصدر قد يكون موضوع المحتوى نفسه.
    assert ai_client.strip_source_mentions(
        "من اليوم هدف رائع", page_names=["اليوم السابع"]) == "من اليوم هدف رائع"
    assert ai_client.strip_source_mentions(
        "كرة القدم: هدف رائع", page_names=["كرة القدم"]) == "كرة القدم: هدف رائع"


# ─────────────── 10: عناوين عامة تقنية ودعوات ───────────────
def test_resolution_fps_only_titles_are_generic():
    for value in ("1080p60", "720p60", "2160p60", "4K60", "1920x1080px",
                  "60fps", "30fps", "full HD", "FullHD", "Ultra HD",
                  "1080p60 HD", "Full HD 60fps", "4K60 Ultra HD"):
        assert texttools.is_generic_title(value) is True, value
    assert texttools.optimize_title("1080p60", duration=30) == "Facebook Reel"
    assert texttools.normalize_generated_title("60fps") == ""


def test_cta_and_live_state_only_titles_are_generic():
    for value in ("اشترك الآن في القناة", "Share this video", "Live now",
                  "مباشر الآن", "بث حي", "Live now!", "بث حي #Shorts"):
        assert texttools.is_generic_title(value) is True, value


def test_real_titles_with_tech_or_cta_words_stay_valid():
    for value in ("فيديو 1080p60 رائع", "Ultra HD فيديو طبيعة خلاب",
                  "60fps لعبة جديدة رائعة", "HDMI كابل جديد",
                  "4K فيديو طبيعة", "هدف رائع في بث مباشر للمباراة",
                  "Live: هدف رائع في المباراة",
                  "مباشر من الملعب وصول الفريق",
                  "مباشر الآن: مباراة الأهلي", "بث حي لمباراة الأهلي",
                  "اشترك الآن في القناة لمشاهدة مباراة الأهلي",
                  "Share this video about the great goal"):
        assert texttools.is_generic_title(value) is False, value


# ─────────────── 11: إشارات مصدر بنقطتين ───────────────
def test_colon_source_cues_with_known_page_stripped():
    # كانت تعود كما هي حرفياً.
    assert ai_client.strip_source_mentions(
        "هدف رائع مصدر: الوطنية TV", page_names=PAGE) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "Source: الوطنية TV", page_names=PAGE) == ""
    assert ai_client.strip_source_mentions(
        "بواسطة: الوطنية TV", page_names=PAGE) == ""
    # المحتوى بعد الاسم المعروف يبقى.
    assert ai_client.strip_source_mentions(
        "مصدر: الوطنية TV هدف رائع", page_names=PAGE) == "هدف رائع"
    assert ai_client.strip_source_mentions(
        "هدف رائع Source: الوطنية TV | ملخص",
        page_names=PAGE) == "هدف رائع | ملخص"
    assert ai_client.strip_source_mentions(
        "هدف رائع بواسطة: صفحة الوطنية TV في المباراة",
        page_names=PAGE) == "هدف رائع في المباراة"


def test_colon_source_cues_with_unknown_page_stripped_bounded():
    assert ai_client.strip_source_mentions(
        "هدف رائع مصدر: قناة أخرى | ملخص") == "هدف رائع | ملخص"
    assert ai_client.strip_source_mentions(
        "هدف رائع Source: Some Page | summary") == "هدف رائع | summary"
    assert ai_client.strip_source_mentions(
        "هدف رائع بواسطة: قناة أخرى | ملخص") == "هدف رائع | ملخص"
    assert ai_client.strip_source_mentions(
        "مصدر:الوطنية TV | ملخص") == "ملخص"


def test_attribution_footer_survives_colon_cues():
    footer = "المصدر الأصلي: الوطنية TV"
    assert ai_client.strip_source_mentions(
        f"هدف رائع\n{footer}", page_names=PAGE) == f"هدف رائع\n{footer}"
    assert footer in ai_client.clean_generated_description(
        f"هدف رائع في المباراة\n{footer}", page_names=PAGE)


# ─────────────── 11: نطاقات فيسبوك المختصرة والملحقة ───────────────
def test_short_and_suffixed_facebook_domains_removed_whole():
    # كانت تترك «.watch/abc123» و«.me/abc123» و«.evil.com/x».
    for domain in ("fb.watch/abc123", "facebook.watch/abc123",
                   "fb.me/abc123", "facebook.com.evil.com/x",
                   "https://fb.watch/abc123",
                   "www.facebook.com.evil.com/x"):
        assert ai_client.strip_source_mentions(
            f"هدف رائع {domain}", page_names=PAGE) == "هدف رائع", domain
    assert ai_client.strip_source_mentions(
        "هدف رائع على fb.watch/abc123 في المباراة",
        page_names=PAGE) == "هدف رائع في المباراة"
    assert ai_client.clean_generated_title_text(
        "هدف رائع fb.watch/abc123", page_names=PAGE) == "هدف رائع"


def test_domain_only_tags_dropped():
    # كان «fb.watch» يعود وسماً «watch».
    assert ai_client.clean_generated_tags(["fb.watch"], page_names=PAGE) == []
    assert ai_client.clean_generated_tags(
        ["fb.me", "facebook.watch", "facebook.com.evil.com/x", "رياضة"],
        page_names=PAGE) == ["رياضة"]


# ─────────────── 12: Gemini 429 يفضّل quotaId ───────────────
def _quota_body(quota_id, message="", retry_delay=None):
    details = [{"quotaId": quota_id}]
    if retry_delay is not None:
        details.append({"retryDelay": retry_delay})
    return json.dumps({"error": {
        "code": 429, "message": message, "details": details}})


def test_429_quota_id_per_minute_wins_over_daily_help_text():
    body = _quota_body(
        "GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
        message="See daily quota limits for help", retry_delay="37s")
    assert ai_client._gemini_429_cooldown_seconds(body) == 37.0


def test_429_quota_id_per_day_wins_over_per_minute_text():
    body = _quota_body(
        "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
        message="per minute limit reached", retry_delay="37s")
    assert ai_client._gemini_429_cooldown_seconds(body) is None


def test_429_unknown_quota_id_ignores_body_markers():
    body = _quota_body("SomethingElse", message="daily",
                       retry_delay="37s")
    assert ai_client._gemini_429_cooldown_seconds(body) == 37.0
    # بلا quotaId يبقى مسح الجسم كما كان.
    assert ai_client._gemini_429_cooldown_seconds(
        '{"error": {"message": "daily quota"}}') is None
    assert ai_client._gemini_429_cooldown_seconds(
        '{"error": {"message": "per minute quota"}}') == 60.0


def test_429_per_minute_with_daily_help_short_cooldown_end_to_end(
        monkeypatch, tmp_path):
    keys_file = str(tmp_path / "ai_keys.json")
    Path(keys_file).write_text(json.dumps([
        {"key": "k1", "exhausted_until": "", "last_error": ""},
        {"key": "k2", "exhausted_until": "", "last_error": ""},
    ]), encoding="utf-8")
    body = _quota_body(
        "GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
        message="daily quota help", retry_delay="37s").encode("utf-8")
    outcomes = [
        urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com", 429, "err", {},
            io.BytesIO(body)),
        {"candidates": [{"content": {"parts": [{"text": "جواب"}]}}]},
    ]
    calls = []

    def fake_urlopen(req, timeout=None):
        outcome = outcomes[len(calls)]
        calls.append(req)
        if isinstance(outcome, Exception):
            raise outcome

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, *_args):
                return json.dumps(outcome).encode("utf-8")

        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    def read_json(path, default):
        p = Path(path)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    def write_json(path, data):
        Path(path).write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")

    before = datetime.now(timezone.utc)
    text, updated = ai_client.gemini_generate(
        "نص", "gemini-2.5-flash", keys_file, read_json, write_json)
    assert text == "جواب"
    until = datetime.fromisoformat(updated[0]["exhausted_until"])
    assert 30 <= (until - before).total_seconds() <= 45
    assert "للدقيقة" in updated[0]["last_error"]
