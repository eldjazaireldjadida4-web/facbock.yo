# -*- coding: utf-8 -*-
"""اختبارات حزمة 4.49.52: إعادة تحميل الإعدادات، تنبيه القائمة، إعادة العنونة.

السياق الحي: تعديل مسار الشعار تطلب إعادة تشغيل الجسر لأن config
كانت تُقرأ عند الاستيراد فقط؛ والقائمة نمت إلى 169 دون تنبيه؛
و8 فيديوهات مرفوعة بعناوين عدّادات تنتظر إعادة عنونة آمنة.
"""
from __future__ import annotations

import configparser
import json

import pytest

import fb_youtube_uploader_v49_pro as app
from settings_validation import validate_configuration


def _write_config(path, logo="logo-a.png", threshold=200):
    path.write_text(
        "[SETTINGS]\n"
        f"QUEUE_ALERT_THRESHOLD = {threshold}\n"
        "[STUDIO]\n"
        f"LOGO_PATH = {logo}\n"
        "RIGHTS_GATE_MODE = strict\n",
        encoding="utf-8",
    )


@pytest.fixture
def fresh_config(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.ini"
    _write_config(cfg_file)
    monkeypatch.setattr(app, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(app, "load_accounts", lambda: ["account1"])
    return cfg_file


def test_bridge_settings_reload_between_requests(fresh_config):
    """تعديل config بين بنائين يُلتقط دون إعادة تشغيل العملية."""
    first = app.build_cli_settings(app._reload_config_fresh())
    assert first["logo_path"].endswith("logo-a.png")
    assert first["queue_alert_threshold"] == 200

    _write_config(fresh_config, logo="logo-b.png", threshold=5)
    second = app.build_cli_settings(app._reload_config_fresh())
    assert second["logo_path"].endswith("logo-b.png")
    assert second["queue_alert_threshold"] == 5


def test_status_reloads_and_reports_queue_alert(fresh_config, monkeypatch):
    monkeypatch.setattr(app, "load_failed_queue", lambda: [{}] * 201)
    monkeypatch.setattr(app, "load_stats", lambda: {})
    payload = app._bridge_status_payload()
    assert payload["queue_alert"] is True

    _write_config(fresh_config, threshold=0)  # إطفاء
    payload = app._bridge_status_payload()
    assert payload["queue_alert"] is False

    _write_config(fresh_config, threshold=500)
    payload = app._bridge_status_payload()
    assert payload["queue_alert"] is False


def test_queue_alert_threshold_validation():
    cfg = configparser.ConfigParser()
    cfg.read_string("[SETTINGS]\nQUEUE_ALERT_THRESHOLD = -1\n")
    errors = validate_configuration(cfg)
    assert any("QUEUE_ALERT_THRESHOLD" in e for e in errors)
    cfg.read_string("[SETTINGS]\nQUEUE_ALERT_THRESHOLD = 200\n")
    assert not any("QUEUE_ALERT_THRESHOLD" in e
                   for e in validate_configuration(cfg))


def _history(tmp_path, records):
    path = tmp_path / "history.jsonl"
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )
    return str(path)


RECORDS = [
    {"youtube_id": "aaa", "title": "480K", "status": "uploaded",
     "url": "https://facebook.com/watch/1", "page": "الوطنية TV",
     "account": "account1",
     "caption": "هدف عالمي من لاعب وفاق حمام بوحجر في الدقيقة الأخيرة"},
    {"youtube_id": "bbb", "title": "Open Attachment", "status": "uploaded",
     "url": "https://facebook.com/watch/2", "page": "الوطنية TV",
     "account": "account1"},
    {"youtube_id": "ccc", "title": "عنوان حقيقي كامل", "status": "uploaded",
     "url": "https://facebook.com/watch/3", "page": "الوطنية TV"},
    {"youtube_id": "ddd", "title": "61K #Shorts", "status": "failed",
     "url": "https://facebook.com/watch/4"},
]


def test_find_counter_title_uploads(tmp_path):
    found = app.find_counter_title_uploads(_history(tmp_path, RECORDS))
    assert [f["youtube_id"] for f in found] == ["aaa", "bbb"]
    assert app._retitle_candidate(found[0])
    assert "هدف عالمي" in app._retitle_candidate(found[0])
    assert app._retitle_candidate(found[1]) == ""  # بلا تسمية: لا اختراع


class FakeYouTube:
    def __init__(self, snippet=None, items=None):
        self.updates = []
        self.snippet = snippet or {"title": "480K", "categoryId": "25"}
        self.items = items

    def videos(self):
        outer = self

        class Videos:
            def list(self, part, id):
                class Req:
                    def execute(self):
                        if outer.items is not None:
                            return {"items": outer.items}
                        return {"items": [{"id": id.split(",")[0], "snippet": dict(outer.snippet)}]}
                return Req()

            def update(self, part, body):
                outer.updates.append(body)

                class Req:
                    def execute(self):
                        return body
                return Req()
        return Videos()


def test_retitle_dry_run_never_touches_youtube(tmp_path):
    yt = FakeYouTube()
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=_history(tmp_path, RECORDS))
    assert code == 0
    assert yt.updates == []
    assert any("aaa" in line for line in out)
    assert any("يُتخطى" in line for line in out)


def test_retitle_apply_requires_explicit_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "HISTORY_FILE", _history(tmp_path, RECORDS))
    yt = FakeYouTube()
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "لا",
        print_fn=lambda *a: None, history_path=app.HISTORY_FILE)
    assert code == 0
    assert yt.updates == []  # بلا «نعم» لا تغيير


def test_retitle_apply_confirmed_updates_only_with_caption(
        tmp_path, monkeypatch):
    monkeypatch.setattr(app, "HISTORY_FILE", _history(tmp_path, RECORDS))
    yt = FakeYouTube()
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "نعم",
        print_fn=lambda *a: None, history_path=app.HISTORY_FILE)
    assert code == 0
    assert len(yt.updates) == 1  # bbb بلا تسمية تُتخطى
    assert yt.updates[0]["id"] == "aaa"
    assert "هدف عالمي" in yt.updates[0]["snippet"]["title"]
    # بعد التسجيل تخرج من القائمة
    assert app.find_counter_title_uploads(app.HISTORY_FILE)[0][
        "youtube_id"] == "bbb"


# ── إصلاحات تدقيق مستقل للمسودة (H1/H2/M1-M4/L1-L4) ──────────────


def test_source_caption_for_history_bounded_redacted_skips_generic():
    """H1a: تسمية المصدر تُحفظ محدودة ومنقّحة، والعدّاد يُتخطى."""
    caption = app._source_caption_for_history(
        {"title_hint": "480K"},
        {"desc": "وصف حقيقي token=SECRETVALUE123456 " + "x" * 2000})
    assert caption.startswith("وصف حقيقي")
    assert "SECRETVALUE123456" not in caption
    assert len(caption) <= 1000
    # أولوية تسمية العنصر على وصف الفيديو
    assert app._source_caption_for_history(
        {"caption": "تسمية المصدر الأصلية"},
        {"desc": "وصف آخر"}) == "تسمية المصدر الأصلية"
    assert app._source_caption_for_history({}, {}) == ""
    assert app._source_caption_for_history(
        {"title_hint": "Open Attachment"}, None) == ""


def _titles_file(tmp_path, payload):
    path = tmp_path / "titles.json"
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, ensure_ascii=False),
                        encoding="utf-8")
    return str(path)


def test_explicit_titles_file_makes_captionless_upload_actionable(
        tmp_path, monkeypatch):
    """H1b: عنوان معتمد صراحة يُعرض بمصدره ويُطبَّق بعد «نعم»."""
    records = [RECORDS[1]]  # bbb بلا تسمية محفوظة
    monkeypatch.setattr(app, "HISTORY_FILE", _history(tmp_path, records))
    titles = _titles_file(
        tmp_path, {"bbb": "هدف عالمي في الدقيقة الأخيرة من المباراة"})
    yt = FakeYouTube(snippet={"title": "Open Attachment",
                              "categoryId": "25"})
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=app.HISTORY_FILE, titles_file=titles)
    assert code == 0 and yt.updates == []
    assert any("عنوان معتمد صراحة" in line for line in out)
    assert any("هدف عالمي" in line for line in out)

    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "نعم",
        print_fn=out.append, history_path=app.HISTORY_FILE,
        titles_file=titles)
    assert code == 0
    assert len(yt.updates) == 1
    assert "هدف عالمي" in yt.updates[0]["snippet"]["title"]
    assert app.find_counter_title_uploads(app.HISTORY_FILE) == []


@pytest.mark.parametrize("payload", [
    "{ليس JSON",
    '["bbb"]',
    '"عنوان مفرد"',
    {"bbb": "480K"},
    {"bbb": 123},
    {"bbb": "  "},
    {"bbb": "الوطنية TV"},  # يصير عاماً بعد تجريد اسم الصفحة
])
def test_invalid_explicit_titles_file_fails_without_youtube(
        tmp_path, monkeypatch, payload):
    """H1b: ملف عناوين غير صالح يفشل نظيفاً دون لمس يوتيوب."""
    monkeypatch.setattr(app, "HISTORY_FILE",
                        _history(tmp_path, [RECORDS[1]]))
    yt = FakeYouTube()
    out = []
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt,
        input_fn=lambda prompt: pytest.fail("لا تأكيد قبل التحقق"),
        print_fn=out.append, history_path=app.HISTORY_FILE,
        titles_file=_titles_file(tmp_path, payload))
    assert code == 2
    assert yt.updates == []
    assert any("خطأ" in line for line in out)


def test_never_overwrite_good_current_title(tmp_path, monkeypatch):
    """H2: عنوان حالي جيد على يوتيوب يُتخطى ولا يُستبدل، ورمز غير صفر."""
    monkeypatch.setattr(app, "HISTORY_FILE",
                        _history(tmp_path, [RECORDS[0]]))
    yt = FakeYouTube(snippet={"title": "عنوان جيد كتبه المستخدم بنفسه",
                              "categoryId": "25"})
    out = []
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "نعم",
        print_fn=out.append, history_path=app.HISTORY_FILE)
    assert code != 0
    assert yt.updates == []
    assert any("جيد أصلاً" in line for line in out)


def test_update_snippet_writable_fields_only(tmp_path, monkeypatch):
    """H2: snippet التحديث حقول قابلة للكتابة فقط، بلا thumbnails."""
    monkeypatch.setattr(app, "HISTORY_FILE",
                        _history(tmp_path, [RECORDS[0]]))
    yt = FakeYouTube(snippet={
        "title": "480K", "description": "وصف قائم", "tags": ["هدف"],
        "categoryId": "25", "defaultLanguage": "ar",
        "defaultAudioLanguage": "ar",
        "thumbnails": {"default": {"url": "https://example.invalid/x"}},
        "channelId": "UC123", "publishedAt": "2026-01-01T00:00:00Z",
        "channelTitle": "قناة", "liveBroadcastContent": "none",
    })
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "نعم",
        print_fn=lambda *a: None, history_path=app.HISTORY_FILE)
    assert code == 0
    snippet = yt.updates[0]["snippet"]
    assert set(snippet) == {"title", "description", "tags", "categoryId",
                            "defaultLanguage", "defaultAudioLanguage"}
    assert snippet["description"] == "وصف قائم"
    assert snippet["tags"] == ["هدف"]


def test_multi_account_clients_and_empty_items_failure(
        tmp_path, monkeypatch):
    """M3: عميل لكل حساب؛ قائمة فارغة فشل واضح لا IndexError."""
    records = [
        {**RECORDS[0], "account": "account1"},
        {**RECORDS[1], "account": "account2",
         "caption": "ملخص مباراة وفاق سطيف كاملاً"},
    ]
    monkeypatch.setattr(app, "HISTORY_FILE", _history(tmp_path, records))
    yt1 = FakeYouTube()
    yt2 = FakeYouTube(items=[])
    out = []
    code = app.run_retitle_counter_titles(
        apply=True, youtube={"account1": yt1, "account2": yt2},
        input_fn=lambda prompt: "نعم", print_fn=out.append,
        history_path=app.HISTORY_FILE)
    assert code != 0
    assert len(yt1.updates) == 1 and yt2.updates == []
    assert any("قائمة النتائج فارغة" in line for line in out)
    assert not any("IndexError" in line or "list index" in line
                   for line in out)


def test_callable_client_cached_per_account(tmp_path, monkeypatch):
    """M3: callable يُستدعى مرة لكل حساب ويُخزَّن."""
    records = [
        {**RECORDS[0], "account": "account1"},
        {**RECORDS[1], "account": "account1",
         "caption": "ملخص مباراة وفاق سطيف كاملاً"},
    ]
    monkeypatch.setattr(app, "HISTORY_FILE", _history(tmp_path, records))
    calls = []
    yt = FakeYouTube()

    def factory(account):
        calls.append(account)
        return yt

    code = app.run_retitle_counter_titles(
        apply=True, youtube=factory, input_fn=lambda prompt: "نعم",
        print_fn=lambda *a: None, history_path=app.HISTORY_FILE)
    assert code == 0
    assert calls == ["account1"]
    assert len(yt.updates) == 2


def test_append_history_failure_after_update_not_clean_done(
        tmp_path, monkeypatch):
    """M4: تحديث نجح وتسجيل فشل = تحذير ورمز غير صفر، لا نجاح نظيف."""
    monkeypatch.setattr(app, "HISTORY_FILE",
                        _history(tmp_path, [RECORDS[0]]))
    monkeypatch.setattr(app, "append_history", lambda record: False)
    yt = FakeYouTube()
    out = []
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=lambda prompt: "نعم",
        print_fn=out.append, history_path=app.HISTORY_FILE)
    assert code != 0
    assert len(yt.updates) == 1
    assert any("تعذر تسجيل" in line for line in out)


@pytest.mark.parametrize("exc", [EOFError, KeyboardInterrupt])
def test_confirmation_eof_or_interrupt_clean_cancel(
        tmp_path, monkeypatch, exc):
    """L1: EOF/مقاطعة عند التأكيد إلغاء نظيف بلا تغيير."""
    monkeypatch.setattr(app, "HISTORY_FILE",
                        _history(tmp_path, [RECORDS[0]]))
    yt = FakeYouTube()

    def raising_input(prompt):
        raise exc

    out = []
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, input_fn=raising_input,
        print_fn=out.append, history_path=app.HISTORY_FILE)
    assert code == 0
    assert yt.updates == []
    assert any("أُلغي" in line for line in out)


def test_reload_missing_empty_corrupt_keeps_previous_never_writes(
        fresh_config, monkeypatch):
    """M1/M2: إعادة التحميل قراءة فقط؛ التالف لا يُسترد ولا يُكتب."""
    monkeypatch.setattr(app, "config", app.config)
    monkeypatch.setattr(app, "load_failed_queue", lambda: [])
    monkeypatch.setattr(app, "load_stats", lambda: {})
    first = app._reload_config_fresh()
    assert first.get("STUDIO", "LOGO_PATH") == "logo-a.png"

    fresh_config.unlink()  # مفقود
    kept = app._reload_config_fresh()
    assert kept.get("STUDIO", "LOGO_PATH") == "logo-a.png"
    assert not fresh_config.exists()

    fresh_config.write_bytes(b"")  # فارغ
    kept = app._reload_config_fresh()
    assert kept.get("STUDIO", "LOGO_PATH") == "logo-a.png"
    assert fresh_config.read_bytes() == b""

    corrupt = b"[SETTINGS\nQUEUE_ALERT_THRESHOLD = \xff\xfe\n"
    fresh_config.write_bytes(corrupt)
    backup = fresh_config.with_name("config.ini.bak1")
    _write_config(backup, logo="logo-from-backup.png")
    backup_bytes = backup.read_bytes()
    kept = app._reload_config_fresh()
    assert kept.get("STUDIO", "LOGO_PATH") == "logo-a.png"
    assert fresh_config.read_bytes() == corrupt  # لا استرداد ولا كتابة
    assert backup.read_bytes() == backup_bytes
    # حتى طلب حالة الجسر (GET /status) لا يغيّر بايتات الملف
    payload = app._bridge_status_payload()
    assert payload["app"] == "facbock.yo"
    assert fresh_config.read_bytes() == corrupt

    _write_config(fresh_config, logo="logo-c.png")  # تعديل صالح يُعتمد
    adopted = app._reload_config_fresh()
    assert adopted.get("STUDIO", "LOGO_PATH") == "logo-c.png"


@pytest.mark.parametrize("raw,expected", [
    ("-5", 200), ("abc", 200), ("", 200), ("0", 0),
    ("5", 5), ("100000", 100000), ("999999", 100000),
])
def test_queue_alert_threshold_bounds(raw, expected):
    """L2: غير الصالح/السالب افتراضي 200، الضخم يُقصّ، 0 إطفاء."""
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(f"[SETTINGS]\nQUEUE_ALERT_THRESHOLD = {raw}\n")
    assert app._queue_alert_threshold(cfg) == expected


def test_queue_alert_threshold_bounds_in_cli_settings(
        fresh_config, monkeypatch):
    monkeypatch.setattr(app, "config", app.config)
    _write_config(fresh_config, threshold=-1)
    settings = app.build_cli_settings(app._reload_config_fresh())
    assert settings["queue_alert_threshold"] == 200
    _write_config(fresh_config, threshold=999999)
    settings = app.build_cli_settings(app._reload_config_fresh())
    assert settings["queue_alert_threshold"] == 100000


def test_duplicate_record_without_caption_keeps_earlier_caption(tmp_path):
    """L3: مكرر لاحق بلا تسمية لا يمحو تسمية سابقة؛ retitled يزيل."""
    records = [
        RECORDS[0],
        {k: v for k, v in RECORDS[0].items() if k != "caption"},
    ]
    found = app.find_counter_title_uploads(_history(tmp_path, records))
    assert len(found) == 1
    assert "هدف عالمي" in found[0]["caption"]
    assert app._retitle_candidate(found[0])

    records.append({**RECORDS[0], "status": "retitled",
                    "title": "عنوان جديد حقيقي"})
    assert app.find_counter_title_uploads(
        _history(tmp_path, records)) == []


@pytest.mark.parametrize("argv", [
    ["--retitle-counter-titles", "--bridge-autostart", "on"],
    ["--retitle-counter-titles", "--bridge-autostart-run"],
    ["--retitle-titles-file", "titles.json"],
])
def test_cli_retitle_mode_combinations_rejected(argv):
    """L4: إعادة العنونة لا تُجمع مع أوضاع تشغيل الجسر التلقائي."""
    with pytest.raises(SystemExit) as excinfo:
        app.main(argv)
    assert excinfo.value.code == 2
