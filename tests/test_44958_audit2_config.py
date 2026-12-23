# -*- coding: utf-8 -*-
"""اختبارات تدقيق 4.49.58 الثاني — منطقة config/GUI/bridge.

(5) قيم تتحول عند التطبيق (LOGO_PATH مطلق، TRANSCRIPTION_DEVICE صغير،
EXTRA_DESCRIPTION مقصوص، CATEGORY معرّف) لا تبدو «معدّلة» فتدهس تعديلاً
خارجياً عند أول حفظ. (6) placeholder CREDIT_LINE لا يُحفظ قيمة حقيقية.
(7) قيم تعدادية مجهولة موجودة أصلاً على القرص لا تمنع كل حفظ، بينما
قيمة مجهولة جديدة/معدّلة في الحفظ تُرفض. (8) الحفظان الجانبيان
(autostart وFacebook) يحدّثان خط أساس الواجهة لمفاتيحهما.
"""
from __future__ import annotations

import configparser

import pytest

import fb_youtube_uploader_v49_pro as app
from settings_validation import validate_configuration

PLACEHOLDER = "مثال: تابعونا على قناة الوطنية"


class _Var:
    def __init__(self, value=None):
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        self._value = value


class _Entry:
    """PEntry مزيفة: val() فارغة حين placeholder ظاهر، كالحقيقية."""

    def __init__(self, value="", placeholder=""):
        self._value = value
        self.ph = placeholder
        self._on = bool(placeholder) and not value
        if self._on:
            self._value = placeholder

    def get(self):
        return self._value

    def val(self):
        return "" if self._on else self._value

    def delete(self, *_a):
        self._value = ""

    def insert(self, _index, value):
        self._value += str(value)

    def config(self, **_kwargs):
        pass


class _Text:
    def __init__(self, value=""):
        self._value = value

    def get(self, *_a):
        return self._value + "\n"  # Tk يضيف سطراً أخيراً دائماً

    def delete(self, *_a):
        self._value = ""

    def insert(self, _index, value):
        self._value += str(value)


_VAR_NAMES = (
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
    "cutter_root_var", "cutter_python_var",
    "facebook_proxy_var", "facebook_network_timeout_var",
)
_ENTRY_NAMES = (
    "video_directory_e", "client_secrets_e", "delay_e", "quota_e",
    "max_att_e", "disk_e", "interval_e", "title_prefix_e",
    "title_suffix_e", "tags_e", "logo_scale_e", "logo_op_e",
    "logo_cover_width_e", "playlist_e", "rights_statement_e",
    "rights_evidence_e", "min_dur_e", "max_dur_e", "min_d", "max_d",
    "tg_token_e", "tg_chat_e", "bridge_port_e", "bridge_token_e",
    "pg_scroll", "pg_limit",
)


_BOOL_VARS = frozenset({
    "headless_var", "del_after_var", "remove_tags_var", "dry_run_var",
    "update_check_var", "fast_scrape_var", "autostart_var",
    "preserve_facebook_title_var", "title_opt_var",
    "omit_source_page_name_var", "auto_shorts_var", "auto_tags_var",
    "dedupe_var", "logo_enabled_var", "cover_old_var", "plate_var",
    "secondary_var", "secondary_cover_var", "review_before_upload_var",
    "rights_auto_draft_var", "thumbnail_var", "shorts_cut_var",
    "sched_var", "cookies_enabled_var", "tg_errors_var",
    "bridge_enabled_var", "bridge_autostart_var", "ai_enabled_var",
    "local_transcription_var", "content_review_enabled_var",
    "allow_public_automation_var",
})


def _bare_gui():
    worker = app.App.__new__(app.App)
    for name in _VAR_NAMES:
        setattr(worker, name, _Var(False if name in _BOOL_VARS else ""))
    for name in _ENTRY_NAMES:
        setattr(worker, name, _Entry())
    worker.credit_e = _Entry(placeholder=PLACEHOLDER)
    worker.desc_e = _Text()
    worker._log = lambda *_a, **_k: None
    worker._sync_bridge_from_ui = lambda: None
    return worker


def _capture_save(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        app, "save_ui_values",
        lambda values, path=None: saved.update(values) or True)
    return saved


# ── (5) لا تعديل وهمي من تحويلات التطبيق ──────────────────────────────

def test_load_baseline_canonical_no_false_dirty(monkeypatch):
    worker = _bare_gui()
    category_label = next(
        label for label, ident in app.YT_CATEGORIES.items() if ident == "25")
    disk_values = {
        ("STUDIO", "LOGO_PATH"): "logo.png",
        ("AI", "TRANSCRIPTION_DEVICE"): "CUDA",
        ("STUDIO", "EXTRA_DESCRIPTION"): "  وصف ثابت  ",
        ("STUDIO", "CATEGORY"): category_label,
        ("STUDIO", "CREDIT_LINE"): "",
    }
    monkeypatch.setattr(app, "load_ui_values", lambda: dict(disk_values))

    app.App._load_ui_settings(worker)

    baseline = worker._ui_values_baseline
    assert baseline[("STUDIO", "LOGO_PATH")] == app._app_path("logo.png")
    assert baseline[("AI", "TRANSCRIPTION_DEVICE")] == "cuda"
    assert baseline[("STUDIO", "EXTRA_DESCRIPTION")] == "وصف ثابت"
    assert baseline[("STUDIO", "CATEGORY")] == "25"

    # أول حفظ بلا لمس أي حقل: لا شيء يُكتب، فلا يدهس تعديلاً خارجياً.
    saved = _capture_save(monkeypatch)
    assert app.App._save_ui_settings(worker) is True
    assert saved == {}


@pytest.mark.parametrize("key,left,right", [
    (("STUDIO", "LOGO_PATH"), "logo.png", None),  # right = المطلق أدناه
    (("AI", "TRANSCRIPTION_DEVICE"), "CUDA", "cuda"),
    (("STUDIO", "EXTRA_DESCRIPTION"), "  نص  \n", "نص"),
    (("STUDIO", "CATEGORY"), None, "25"),  # left = التسمية أدناه
])
def test_ui_values_equal_key_aware(key, left, right):
    if key == ("STUDIO", "LOGO_PATH"):
        right = app._app_path("logo.png")
    if key == ("STUDIO", "CATEGORY"):
        left = next(
            label for label, ident in app.YT_CATEGORIES.items() if ident == "25")
    assert app._ui_values_equal(left, right, key)


@pytest.mark.parametrize("key,left,right", [
    (("STUDIO", "LOGO_PATH"), "logo.png", "other.png"),
    (("AI", "TRANSCRIPTION_DEVICE"), "cuda", "cpu"),
    (("STUDIO", "EXTRA_DESCRIPTION"), "نص", "نص آخر"),
    (("STUDIO", "CATEGORY"), "25", "17"),
])
def test_ui_values_equal_real_changes_still_dirty(key, left, right):
    assert not app._ui_values_equal(left, right, key)


# ── (6) placeholder CREDIT_LINE لا يُحفظ ───────────────────────────────

def test_credit_placeholder_collected_as_empty():
    worker = _bare_gui()
    assert worker.credit_e.get() == PLACEHOLDER  # الظاهر للمستخدم
    collected = app.App._collect_ui_values(worker)
    assert collected[("STUDIO", "CREDIT_LINE")] == ""

    worker.credit_e = _Entry("تابعونا على قناتنا", placeholder=PLACEHOLDER)
    collected = app.App._collect_ui_values(worker)
    assert collected[("STUDIO", "CREDIT_LINE")] == "تابعونا على قناتنا"


def test_credit_placeholder_not_written_on_save(monkeypatch):
    worker = _bare_gui()
    worker._ui_values_baseline = {("STUDIO", "CREDIT_LINE"): ""}
    saved = _capture_save(monkeypatch)
    assert app.App._save_ui_settings(worker) is True
    assert ("STUDIO", "CREDIT_LINE") not in saved


# ── (7) قيم مجهولة سابقة على القرص لا تمنع الحفظ ─────────────────────

_UNKNOWN_CONFIG = (
    "[SETTINGS]\nVIDEO_DIRECTORY = videos/\n"
    "CLIENT_SECRETS_FILE = client_secrets.json\n"
    "PRIVACY = future-privacy\n"
    "[STUDIO]\nCATEGORY = 99\nRIGHTS_GATE_MODE = future_mode\n"
    "RIGHTS_OPERATOR_BASIS = future_basis\n"
    "REVIEW_BEFORE_UPLOAD = false\n"
    "[AI]\nMODEL = gemini-future\nTRANSCRIPTION_MODEL = huge\n"
    "TRANSCRIPTION_DEVICE = future-device\n"
    "[BRIDGE]\nENABLED = true\nPORT = 8766\nTOKEN = " + "t" * 32 + "\n"
    "AUTOSTART = false\n"
)


def _read(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(path, encoding="utf-8")
    return cfg


def test_save_preserves_preexisting_unknown_values(tmp_path):
    config_path = tmp_path / "config.ini"
    config_path.write_text(_UNKNOWN_CONFIG, encoding="utf-8")

    # حتى إطفاء الجسر — الحفظ الذي كان مستحيلاً — ينجح الآن.
    assert app.save_ui_values(
        {("BRIDGE", "ENABLED"): "false"}, str(config_path)) is True

    cfg = _read(config_path)
    assert cfg.getboolean("BRIDGE", "ENABLED") is False
    assert cfg.get("AI", "MODEL") == "gemini-future"
    assert cfg.get("STUDIO", "CATEGORY") == "99"
    assert cfg.get("SETTINGS", "PRIVACY") == "future-privacy"
    assert cfg.get("STUDIO", "RIGHTS_GATE_MODE") == "future_mode"
    assert cfg.get("STUDIO", "RIGHTS_OPERATOR_BASIS") == "future_basis"
    assert cfg.get("AI", "TRANSCRIPTION_MODEL") == "huge"
    assert cfg.get("AI", "TRANSCRIPTION_DEVICE") == "future-device"


def test_save_unchanged_unknown_value_explicitly_passed(tmp_path):
    # بلا خط أساس تجمع الواجهة كل القيم؛ تمرير المجهولة كما هي لا يرفض.
    config_path = tmp_path / "config.ini"
    config_path.write_text(_UNKNOWN_CONFIG, encoding="utf-8")
    assert app.save_ui_values(
        {("AI", "MODEL"): "gemini-future",
         ("STUDIO", "CATEGORY"): "99"}, str(config_path)) is True


@pytest.mark.parametrize("key,value", [
    (("AI", "MODEL"), "gemini-even-newer"),
    (("STUDIO", "CATEGORY"), "98"),
    (("SETTINGS", "PRIVACY"), "another-privacy"),
    (("STUDIO", "RIGHTS_GATE_MODE"), "another_mode"),
    (("AI", "TRANSCRIPTION_MODEL"), "gigantic"),
])
def test_save_changed_unknown_value_still_rejected(tmp_path, key, value):
    config_path = tmp_path / "config.ini"
    config_path.write_text(_UNKNOWN_CONFIG, encoding="utf-8")
    with pytest.raises(ValueError):
        app.save_ui_values({key: value}, str(config_path))
    # الملف لم يُستبدل.
    assert "future" in config_path.read_text(encoding="utf-8") or \
        "99" in config_path.read_text(encoding="utf-8")


def test_save_new_unknown_on_known_disk_still_rejected(tmp_path):
    config_path = tmp_path / "config.ini"
    config_path.write_text(
        "[SETTINGS]\nVIDEO_DIRECTORY = videos/\n"
        "CLIENT_SECRETS_FILE = client_secrets.json\n"
        "[AI]\nMODEL = " + app.GEMINI_MODELS[0] + "\n",
        encoding="utf-8")
    with pytest.raises(ValueError):
        app.save_ui_values({("AI", "MODEL"): "gemini-future"}, str(config_path))


def test_save_fixing_unknown_to_known_succeeds(tmp_path):
    config_path = tmp_path / "config.ini"
    config_path.write_text(_UNKNOWN_CONFIG, encoding="utf-8")
    assert app.save_ui_values(
        {("AI", "MODEL"): app.GEMINI_MODELS[0],
         ("STUDIO", "CATEGORY"): "25",
         ("SETTINGS", "PRIVACY"): "private",
         ("STUDIO", "RIGHTS_GATE_MODE"): "strict",
         # strict بلا معاينة يمنع الرفع الآلي أصلاً؛ الإصلاح الكامل
         # يعيد المعاينة معه.
         ("STUDIO", "REVIEW_BEFORE_UPLOAD"): "true",
         ("AI", "TRANSCRIPTION_MODEL"): "base"},
        str(config_path)) is True
    cfg = _read(config_path)
    assert cfg.get("AI", "MODEL") == app.GEMINI_MODELS[0]
    assert cfg.get("STUDIO", "CATEGORY") == "25"


def test_validate_without_grandfather_unchanged():
    # التحقق العام (preflight/CLI) لم يضعف: بلا لقطة ما قبل حفظ تُرفض.
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(_UNKNOWN_CONFIG)
    errors = validate_configuration(cfg)
    assert any("AI.MODEL" in error for error in errors)
    assert any("STUDIO.CATEGORY" in error for error in errors)
    assert any("SETTINGS.PRIVACY" in error for error in errors)
    assert any("RIGHTS_GATE_MODE" in error for error in errors)
    assert any("TRANSCRIPTION_MODEL" in error for error in errors)


def test_grandfather_does_not_excuse_other_errors(tmp_path):
    # خطأ غير تعدادي سابق على القرص (منفذ جسر خارج النطاق) يبقى رافضاً.
    config_path = tmp_path / "config.ini"
    config_path.write_text(
        _UNKNOWN_CONFIG.replace("PORT = 8766", "PORT = 80"),
        encoding="utf-8")
    with pytest.raises(ValueError):
        app.save_ui_values({("BRIDGE", "ENABLED"): "false"}, str(config_path))


# ── (8) الحفظان الجانبيان يحدّثان خط الأساس ───────────────────────────

def test_facebook_side_save_updates_baseline(monkeypatch):
    worker = _bare_gui()
    worker.facebook_proxy_var.set("")
    worker.facebook_network_timeout_var.set("12")
    worker.cookies_enabled_var.set(True)
    worker.cookies_path_var.set("new-cookies.txt")
    worker._ui_values_baseline = {
        ("STUDIO", "COOKIES_ENABLED"): "false",
        ("STUDIO", "COOKIES_FILE"): "old-cookies.txt",
        ("SETTINGS", "HEADLESS"): "false",
    }
    monkeypatch.setattr(app, "save_ui_values", lambda values, path=None: True)
    monkeypatch.setattr(
        app, "config", configparser.ConfigParser(interpolation=None))

    app.App._save_facebook_cookie_settings(worker)

    baseline = worker._ui_values_baseline
    assert baseline[("STUDIO", "COOKIES_ENABLED")] == "true"
    assert baseline[("STUDIO", "COOKIES_FILE")] == "new-cookies.txt"
    # مفاتيح أخرى وتعديلات غير محفوظة لا تُمسّ، وPROXY لا يُضاف.
    assert baseline[("SETTINGS", "HEADLESS")] == "false"
    assert ("WATCH", "PROXY") not in baseline

    # الحفظ الرئيسي التالي لا يعيد كتابة الكوكيز فيدهس تعديلاً خارجياً.
    worker._collect_ui_values = lambda: {
        ("STUDIO", "COOKIES_ENABLED"): "true",
        ("STUDIO", "COOKIES_FILE"): "new-cookies.txt",
        ("SETTINGS", "HEADLESS"): "false",
    }
    saved = _capture_save(monkeypatch)
    assert app.App._save_ui_settings(worker) is True
    assert saved == {}


def test_facebook_side_save_failure_keeps_baseline(monkeypatch):
    worker = _bare_gui()
    worker.facebook_proxy_var.set("")
    worker.facebook_network_timeout_var.set("12")
    worker._ui_values_baseline = {("STUDIO", "COOKIES_FILE"): "old.txt"}
    monkeypatch.setattr(app, "save_ui_values", lambda values, path=None: False)

    app.App._save_facebook_cookie_settings(worker)

    assert worker._ui_values_baseline == {("STUDIO", "COOKIES_FILE"): "old.txt"}


def test_autostart_side_save_updates_baseline(monkeypatch, tmp_path):
    (tmp_path / "config.ini").write_text(
        "[WATCH]\nAUTO_START = false\n", encoding="utf-8")
    monkeypatch.setattr(app, "APP_DIRECTORY", str(tmp_path))
    worker = _bare_gui()
    worker.autostart_var.set(True)
    worker._ui_values_baseline = {
        ("WATCH", "AUTO_START"): "false",
        ("SETTINGS", "HEADLESS"): "false",
    }

    app.App._save_autostart(worker)

    assert _read(tmp_path / "config.ini").getboolean(
        "WATCH", "AUTO_START") is True
    assert worker._ui_values_baseline[("WATCH", "AUTO_START")] == "true"
    assert worker._ui_values_baseline[("SETTINGS", "HEADLESS")] == "false"
