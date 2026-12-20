# -*- coding: utf-8 -*-
"""اختبارات العناوين العامة: منع رفع «Video» إلى يوتيوب ومنع إغراق المراجعة."""
from __future__ import annotations

from pathlib import Path


import fb_youtube_uploader_v49_pro as app
import texttools


def test_is_generic_title_detects_facebook_placeholders():
    for value in ("Video", "video", "Facebook Live", "Facebook Reel", "Reel",
                  "مقطع فيديو", "فيديو", "", "  ", "…"):
        assert texttools.is_generic_title(value) is True, value


def test_is_generic_title_accepts_real_titles():
    for value in ("هدف رائع في المباراة", "الوطنية TV — 2026-11-05 01:23",
                  "أخبار الرياضة اليوم"):
        assert texttools.is_generic_title(value) is False, value


def _fake_ydl_factory(download_title: str, metadata_title: str):
    class FakeYDL:
        def __init__(self, opts):
            self.opts = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            if self.opts.get("skip_download"):
                return {"title": metadata_title}
            outtmpl = str(self.opts.get("outtmpl", ""))
            target = Path(outtmpl.replace("%(id)s", "abc").replace("%(ext)s", "mp4"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"v")
            return {"title": download_title, "duration": 30,
                    "requested_downloads": [{"filepath": str(target)}]}

    return FakeYDL


def test_preserve_source_title_keeps_hashtags_page_name_and_punctuation():
    source = "شاهد الفيديو الآن!!! #نهائي | الوطنية TV"
    assert texttools.preserve_source_title(source) == source


def test_download_video_preserve_mode_strips_source_signature_but_keeps_wording(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "VIDEO_DIRECTORY", str(tmp_path / "out"))
    source = "شاهد الفيديو الآن!!! #نهائي | الوطنية TV"
    monkeypatch.setattr(app.yt_dlp, "YoutubeDL", _fake_ydl_factory(source, source))
    data = app.download_video(
        "https://www.facebook.com/watch/?v=123",
        page_name="الوطنية TV",
        preserve_facebook_title=True,
    )
    # 4.49.40: الحفظ لا يعني نقل توقيع المصدر حرفياً؛ يُجرَّد اسم الصفحة
    # بعد الفاصل، وتبقى الصياغة والهاشتاج. تكرار علامة التعجب يُطوى إلى
    # واحدة بتنظيف ما بعد التجريد (سلوك منظّف 4.49.39 نفسه).
    assert data["title"] == "شاهد الفيديو الآن! #نهائي"


def test_download_video_uses_real_title_when_extraction_returns_one(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "VIDEO_DIRECTORY", str(tmp_path / "out"))
    monkeypatch.setattr(app.yt_dlp, "YoutubeDL",
                        _fake_ydl_factory("هدف رائع في المباراة", "Video"))
    data = app.download_video("https://www.facebook.com/watch/?v=123",
                              page_name="الوطنية TV")
    assert data["title"].startswith("هدف رائع")
    assert data["title_generic"] is False


def test_download_video_replaces_generic_title_with_descriptive_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "VIDEO_DIRECTORY", str(tmp_path / "out"))
    monkeypatch.setattr(app, "_facebook_watch_og_title", lambda *_a, **_k: "")
    monkeypatch.setattr(app.yt_dlp, "YoutubeDL", _fake_ydl_factory("Video", "Video"))
    data = app.download_video("https://www.facebook.com/watch/?v=123",
                              page_name="الوطنية TV")
    assert data["title"].startswith("مقطع الوطنية TV — ")
    assert data["title_generic"] is True
    assert not texttools.is_generic_title(data["title"])


def test_download_video_refetch_recovers_real_title(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "VIDEO_DIRECTORY", str(tmp_path / "out"))
    monkeypatch.setattr(app, "_facebook_watch_og_title", lambda *_a, **_k: "")
    monkeypatch.setattr(app.yt_dlp, "YoutubeDL",
                        _fake_ydl_factory("Video", "هدف رائع في المباراة"))
    data = app.download_video("https://www.facebook.com/watch/?v=123",
                              page_name="الوطنية TV")
    assert data["title"].startswith("هدف رائع")
    assert data["title_generic"] is False


def test_is_duplicate_content_ignores_generic_titles(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(app, "load_state",
                        lambda: {"title_fingerprints": ["video"]})
    assert app.is_duplicate_content("Video") is False


def test_find_channel_title_matches_ignores_generic_titles():
    channel = [{"video_id": "abc", "title": "Video", "published_at": "", "duration": 30}]
    assert app.find_channel_title_matches("Video", 30, channel) == []


def test_remember_content_does_not_store_generic_fingerprints(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "STATE_FILE", str(tmp_path / "state.json"))
    state = {}
    monkeypatch.setattr(app, "load_state", lambda: state)
    monkeypatch.setattr(app, "save_state", lambda _state: None)
    app.remember_content("Video")
    app.remember_content("هدف رائع في المباراة")
    expected = app.content_fingerprint("هدف رائع في المباراة")
    assert state.get("title_fingerprints") == [expected]


def test_ai_prompt_masks_generic_title_instead_of_passing_video(monkeypatch):
    captured = {}

    def fake_gemini(prompt, model, log_cb=None, max_tokens=0):
        captured["prompt"] = prompt
        return ('{"title": "هدف رائع في المباراة", "description": "وصف موجز للفيديو",'
                ' "tags": ["كرة"]}', [])

    monkeypatch.setattr(app, "gemini_generate", fake_gemini)
    meta = app.ai_generate_metadata("Video", "وصف موجز للفيديو", "الوطنية TV",
                                    30, "model-x", "احترافي متوازن")
    assert meta and meta["title"]
    assert "العنوان الأصلي: غير متوفر" in captured["prompt"]
    assert "العنوان الأصلي: Video" not in captured["prompt"]

def test_download_video_prefers_og_title_over_all_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "VIDEO_DIRECTORY", str(tmp_path / "out"))
    monkeypatch.setattr(
        app, "_facebook_watch_og_title",
        lambda *_a, **_k: "محليات 2026..الأحزاب السياسية أمام تحدي إقناع الناخبين | Elwatania TV",
    )
    monkeypatch.setattr(app.yt_dlp, "YoutubeDL", _fake_ydl_factory("Video", "Video"))
    data = app.download_video("https://www.facebook.com/watch/?v=123",
                              page_name="الوطنية TV")
    assert "محليات 2026" in data["title"]
    assert data["title_generic"] is False


def test_gateway_og_titles_are_rejected_as_generic():
    for junk in ("Discover Popular Videos Facebook", "Log into Facebook",
                 "Content not found", "title preview", "Reel tile preview",
                 "Tile Preview", "video tile preview"):
        assert texttools.is_generic_title(junk), junk


# ─────────────────────────── 4.49.44: العنوان الرقمي وحده ليس عنواناً ───────────────────────────
def test_digit_only_titles_are_generic():
    # معرّف مقطع أو عدّاد مشاهدات أو تاريخ كان يمر كعنوان حقيقي
    # ويُرفع إلى يوتيوب أرقاماً؛ بلا حرف واحد خارج الوسوم ليس عنواناً.
    for value in ("123456789012345", "2026", "12:30", "2026/12/15",
                  "١٢٣٤٥٦٧٨٩٠١٢٣", "١٢:٣٠", "12345 #Shorts", "#هدف",
                  "#Shorts"):
        assert texttools.is_generic_title(value) is True, value


def test_titles_with_letters_and_numbers_stay_valid():
    for value in ("هدف في الدقيقة 90", "ملخص 2026", "النتيجة 2-1 للفريق",
                  "هدف رائع #رياضة", "C#9 درس برمجة"):
        assert texttools.is_generic_title(value) is False, value


def test_normalize_generated_title_rejects_digit_only_ai_titles():
    for value in ("123456789012345", "2026", "١٢٣٤٥", "12345 #Shorts"):
        assert texttools.normalize_generated_title(value) == "", value
    assert texttools.normalize_generated_title("هدف في الدقيقة 90") == \
        "هدف في الدقيقة 90"


def test_pick_caption_line_skips_digit_only_lines():
    # سطر معرّف طويل كان يُختار تسميةً لأنه الأطول؛ الآن يُتخطى.
    assert texttools.pick_caption_line(
        "123456789012345678\n987654321098765432") == ""
    assert texttools.pick_caption_line(
        "123456789012345678901234567890\nهدف رائع في الدقيقة الأخيرة"
    ) == "هدف رائع في الدقيقة الأخيرة"


def test_rule_based_title_paths_reject_digit_only_titles():
    # التحسين القاعدي كان يلحق «#Shorts» بالأرقام فتبدو ذات حروف
    # وتمر من بوابة العناوين العامة؛ الآن بديل عام يُحجز للمراجعة.
    optimized = texttools.optimize_title("123456789012345", duration=30)
    assert texttools.is_generic_title(
        texttools.prepare_public_title(optimized)) is True
    assert texttools.prepare_public_title("123456789012345") == "مقطع فيديو"
    assert texttools.optimize_title("هدف في الدقيقة 90", duration=30) == \
        "هدف في الدقيقة 90 #Shorts"
    assert texttools.prepare_public_title("ملخص 2026") == "ملخص 2026"


# ─────────────────── 4.49.45: البديل العام لا يختبئ خلف قالب العنوان ───────────────────
def test_placeholder_title_not_composed_with_template():
    # تدقيق 4.49.44 (L1): بادئة/لاحقة القالب كانت تركّب البديل العام
    # («ملخص Facebook Reel #Shorts») فيمر من بوابة العناوين العامة
    # ويُرفع نص بديل؛ الآن البديل يُعاد وحده فيبقى عاماً ويُحجز.
    for raw in ("12345", ""):
        for kwargs in ({"prefix": "ملخص"}, {"suffix": "جديد"},
                       {"prefix": "ملخص المباراة", "suffix": "جديد"}):
            optimized = texttools.optimize_title(raw, duration=30, **kwargs)
            assert optimized == "Facebook Reel", (raw, kwargs, optimized)
            assert texttools.is_generic_title(optimized) is True


def test_composed_placeholder_titles_are_generic():
    # حتى لو وصل عنوان مركّب بالبديل من مسار آخر (يدوي/محفوظ/نموذج)
    # فبوابة العناوين العامة تتعرف عليه ولو مع قالب متعدد الكلمات.
    for value in ("ملخص Facebook Reel #Shorts", "Facebook Reel جديد #Shorts",
                  "ملخص المباراة Facebook Reel #Shorts", "ملخص مقطع فيديو",
                  "Facebook Reels"):
        assert texttools.is_generic_title(value) is True, value


def test_template_still_composes_legitimate_titles():
    assert texttools.optimize_title("هدف رائع", duration=30,
                                    prefix="ملخص") == "ملخص هدف رائع #Shorts"
    assert texttools.optimize_title("هدف رائع", duration=90,
                                    suffix="جديد") == "هدف رائع جديد"
    assert texttools.is_generic_title("ملخص هدف رائع #Shorts") is False
    assert texttools.is_generic_title("هدف في الدقيقة 90") is False


# ─────────────── 4.49.48: عدّاد المشاهدات وحده ليس عنواناً ───────────────
def test_counter_only_titles_are_generic():
    # أول تقرير حي من الجسر (2026-12-19): «480K» و«215K» و«61K #Shorts»
    # رُفعت حرفياً لأن حرف الوحدة K عُدّ حرف عنوان في بوابة 4.49.44.
    for value in ("480K", "215K", "3K", "5.5K", "61K #Shorts", "1.2M",
                  "3B", "480 ألف", "1.2 مليون", "٤٨٠ ألف", "480K 215K"):
        assert texttools.is_generic_title(value) is True, value


def test_counter_with_real_title_stays_valid():
    for value in ("480K هدف رائع", "4K فيديو طبيعة", "هدف في الدقيقة 90",
                  "ملخص 2026", "وصل الفيديو إلى مليون مشاهدة"):
        assert texttools.is_generic_title(value) is False, value


def test_open_attachment_ui_text_is_generic():
    # نص رابط واجهة فيسبوك رُفع حرفياً في الدورة نفسها.
    for value in ("Open Attachment", "open attachment", "Open Attachments",
                  "View Attachment", "Attachment"):
        assert texttools.is_generic_title(value) is True, value


def test_counter_titles_take_placeholder_path_everywhere():
    # كل المسارات تعامله كالفارغ: بديل عام يُحجز للمراجعة بدل الرفع.
    assert texttools.optimize_title("480K", duration=30) == "Facebook Reel"
    assert texttools.optimize_title("61K #Shorts", duration=30) == "Facebook Reel"
    assert texttools.prepare_public_title("480K") == "مقطع فيديو"
    assert texttools.normalize_generated_title("480K") == ""
    assert texttools.pick_caption_line("480K\n215K") == ""
