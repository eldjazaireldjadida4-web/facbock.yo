# -*- coding: utf-8 -*-
"""اختبارات حزمة 4.49.59: تغليف واتساق إعدادات.

run_tests.sh يشغّل ruff فعلاً، وحد Pillow يوافق القفل، وسكربتا
الإعداد لا يسحبان حزمة faster-whisper الاختيارية، وتقرير السجل
يتدفق ويعدّ العدّادات في مرور واحد، والمثبّت يحذف المهمة
المجدولة عند إلغاء التثبيت، وإعدادات الواجهة/CLI متسقة، ومعلومات
إصدار Windows في spec محروسة لغير Windows.
"""
from __future__ import annotations

import ast
import configparser
import inspect
import json
import re
from pathlib import Path

import fb_youtube_uploader_v49_pro as app
import version

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


# ── run_tests.sh: pytest ثم ruff فعلاً ─────────────────────────────

def test_run_tests_sh_runs_ruff_after_pytest_and_fails_on_ruff():
    text = _read("run_tests.sh")
    assert "ruff check" in text
    # ruff بعد pytest لا قبله، وحارس سطر الملخص باقٍ
    assert text.index("ruff check") > text.index("-m pytest")
    assert "did not reach a summary line" in text
    # فشل ruff يُفشل السكربت
    assert "ruff_status" in text
    assert 'exit "$ruff_status"' in text


# ── Pillow: الحد الأدنى يوافق تثبيت القفل ──────────────────────────

def test_requirements_pillow_floor_matches_lock_pin():
    requirements = _read("requirements.txt")
    assert re.search(r"(?m)^Pillow>=13\.0\.0\s*$", requirements)
    assert "Pillow>=10.0.0" not in requirements
    lock = _read("requirements-lock.txt")
    assert re.search(r"(?m)^Pillow==13\.0\.0(?:\s|;|$)", lock)


# ── setup: بلا قفل (بلا faster-whisper) + ملاحظة اختيارية ─────────

def test_setup_scripts_install_requirements_not_lock():
    for name in ("setup.sh", "setup.bat"):
        text = _read(name)
        assert "pip install -r requirements.txt" in text, name
        assert "requirements-lock.txt" not in text, name
        assert "requirements-transcribe.txt" in text, name


def test_setup_bat_keeps_crlf_line_endings():
    data = (ROOT / "setup.bat").read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0


# ── تقرير السجل: تدفق + عدّ عدّادات في المرور نفسه ────────────────

def _write_history(path, records, extra_lines=()):
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    lines.extend(extra_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def test_history_report_streaming_counter_equivalence(tmp_path):
    path = tmp_path / "history.jsonl"
    # نسخة احتياطية أقدم: ggg عدّاد فيها ثم أُعيدت عنونته في الأساسي،
    # وhhh عدّاد فيها فقط فيبقى معدوداً.
    _write_history(tmp_path / "history.jsonl.bak1", [
        {"youtube_id": "ggg", "title": "480K", "status": "uploaded"},
        {"youtube_id": "hhh", "title": "61K", "status": "uploaded"},
    ])
    records = [
        # aaa: عدّاد ثم إعادة عنونة لاحقة -> خارج العدّ
        {"youtube_id": "aaa", "title": "480K", "status": "uploaded"},
        {"youtube_id": "aaa", "title": "عنوان جديد حقيقي",
         "status": "retitled"},
        # bbb: عدّاد باقٍ
        {"youtube_id": "bbb", "title": "61K #Shorts",
         "status": "uploaded"},
        # ccc: مصالحة مرفوعة بعنوان عدّاد -> معدود
        {"youtube_id": "ccc", "title": "480K",
         "status": "uploaded_reconciled"},
        # ddd: عدّاد ثم سجل مرفوع أحدث بعنوان حقيقي -> خارج
        {"youtube_id": "ddd", "title": "480K", "status": "uploaded"},
        {"youtube_id": "ddd", "title": "هدف رائع في الدقيقة الأخيرة",
         "status": "uploaded"},
        # eee: فاشل بعنوان عدّاد -> لا يُعد
        {"youtube_id": "eee", "title": "480K", "status": "failed"},
        # fff: أحدث سجل retitled ولو بعنوان عام -> خارج
        {"youtube_id": "fff", "title": "عنوان حقيقي كامل",
         "status": "uploaded"},
        {"youtube_id": "fff", "title": "480K", "status": "retitled"},
        {"youtube_id": "ggg", "title": "عنوان مصحح حقيقي",
         "status": "retitled"},
    ]
    history = _write_history(
        path, records, extra_lines=["{سطر تالف", "[1, 2]", ""])
    out = []
    assert app.run_history_report(
        print_fn=out.append, history_path=history) == 0
    text = "\n".join(out)
    expected = len(app.find_counter_title_uploads(history))
    assert expected == 3  # bbb + ccc + hhh فقط
    assert f"مرفوعات بعناوين عدّادات/واجهة ما تزال في السجل: {expected}" \
        in text
    # سطران تالفان (JSON مكسور + غير dict) والفارغ لا يُعد
    assert "منها 2 تالفة" in text


def test_history_report_streams_without_readlines_or_second_pass():
    source = inspect.getsource(app.run_history_report)
    assert "readlines" not in source
    assert "find_counter_title_uploads(" not in source
    assert "for line in source" in source


# ── المثبّت: حذف المهمة المجدولة عند إلغاء التثبيت ────────────────

def test_installer_uninstall_deletes_scheduled_task():
    text = _read("installer/facbock-yo.iss")
    assert "[UninstallRun]" in text
    section = text.split("[UninstallRun]", 1)[1].split("\n[Code]", 1)[0]
    assert "schtasks.exe" in section
    assert "/Delete" in section
    assert '""FB-YouTube-Uploader""' in section
    assert "/F" in section
    assert "runhidden" in section
    # غياب المهمة (schtasks يرجع nonzero) موثّق كغير مُفشل للإلغاء
    assert "nonzero" in section
    match = re.search(r'#define AppVersion "([^"]+)"', text)
    assert match and match.group(1) == version.APP_VERSION == "4.49.59"


# ── إعدادات الواجهة: failed_max_age_days ──────────────────────────

def test_gui_settings_carry_failed_max_age_days():
    source = inspect.getsource(app.App._capture_worker_settings)
    assert '"failed_max_age_days"' in source
    assert '"FAILED_MAX_AGE_DAYS"' in source
    assert "_bounded_int" in source
    assert "FAILED_QUEUE_MAX_AGE_DAYS, 0, 3650" in source


# ── إعدادات CLI: مسارات الفيديو وعميل OAuth ───────────────────────

def test_build_cli_settings_video_directory_and_client_secrets():
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"SETTINGS": {
        "VIDEO_DIRECTORY": "custom-videos",
        "CLIENT_SECRETS_FILE": "secrets/my-client.json",
    }})
    settings = app.build_cli_settings(cfg)
    assert settings["video_directory"] == app._app_path("custom-videos")
    assert settings["client_secrets_file"] == app._app_path(
        "secrets/my-client.json")


def test_build_cli_settings_path_defaults_and_blanks():
    defaults = app.build_cli_settings(
        configparser.ConfigParser(interpolation=None))
    assert defaults["video_directory"] == app._app_path("videos/")
    assert defaults["client_secrets_file"] == app._app_path(
        "client_secrets.json")
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"SETTINGS": {
        "VIDEO_DIRECTORY": "   ", "CLIENT_SECRETS_FILE": ""}})
    blank = app.build_cli_settings(cfg)
    assert blank["video_directory"] == defaults["video_directory"]
    assert blank["client_secrets_file"] == defaults["client_secrets_file"]


# ── spec: معلومات إصدار Windows محروسة ────────────────────────────

def _spec_helper_namespace(**overrides):
    tree = ast.parse(_read("facbock-yo.spec"))
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ("_version_tuple", "_windows_version_info")
    ]
    assert {node.name for node in functions} == {
        "_version_tuple", "_windows_version_info"}
    namespace = {"APP_VERSION": version.APP_VERSION,
                 "VSVersionInfo": None}
    namespace.update(overrides)
    exec(compile(ast.Module(body=functions, type_ignores=[]),
                 "facbock-yo.spec", "exec"), namespace)
    return namespace


def test_spec_version_info_guarded_and_applied_to_all_exes():
    text = _read("facbock-yo.spec")
    compile(text, "facbock-yo.spec", "exec")  # يتحلل على أي منصة
    assert 'sys.platform == "win32"' in text
    assert "PyInstaller.utils.win32.versioninfo" in text
    assert "VSVersionInfo" in text
    assert text.count("version=_windows_version_info(") == 3
    assert "icon=" not in text  # لا أصل أيقونة، ولا تُخترع هوية


def test_spec_version_info_none_off_windows_and_tuple():
    namespace = _spec_helper_namespace()
    assert namespace["_windows_version_info"]("facbock-yo", "x") is None
    assert namespace["_version_tuple"]("4.49.59") == (4, 49, 59, 0)
    assert namespace["_version_tuple"](version.APP_VERSION) == \
        (4, 49, 59, 0)


def test_spec_version_info_builds_from_app_version():
    captured = {}

    def fake_vs_version_info(ffi=None, kids=None):
        captured["ffi"] = ffi
        captured["kids"] = kids
        return captured

    namespace = _spec_helper_namespace(
        VSVersionInfo=fake_vs_version_info,
        FixedFileInfo=lambda **kw: kw,
        StringFileInfo=lambda tables: tables,
        StringTable=lambda lang, strings: (lang, strings),
        StringStruct=lambda name, value: (name, value),
        VarFileInfo=lambda vars_: vars_,
        VarStruct=lambda name, value: (name, value),
    )
    result = namespace["_windows_version_info"](
        "facbock-yo", "FB to YouTube Uploader Pro")
    assert result is captured
    assert captured["ffi"]["filevers"] == (4, 49, 59, 0)
    assert captured["ffi"]["prodvers"] == (4, 49, 59, 0)
    strings = dict(captured["kids"][0][0][1])
    assert strings["FileVersion"] == version.APP_VERSION
    assert strings["ProductVersion"] == version.APP_VERSION
    assert strings["OriginalFilename"] == "facbock-yo.exe"
