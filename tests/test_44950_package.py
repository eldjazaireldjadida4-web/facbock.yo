# -*- coding: utf-8 -*-
"""اختبارات حزمة 4.49.50: تشغيل الجسر التلقائي، حد عناصر المحاكاة، NVENC.

السياق الحي: الجسر لم يعد بعد إعادة تشغيل الجهاز، ومحاكاة الجسر
عالجت 128 عنصراً لساعات، وتركيب الشعار على فيديوهات طويلة علّق
الدورة بترميز المعالج رغم وجود كرت NVIDIA.
"""
from __future__ import annotations

import configparser
import queue
import subprocess
import sys
import threading
import types

import pytest

import fb_youtube_uploader_v49_pro as app
import media_processing
from settings_validation import validate_configuration


# ─────────────────────── حد عناصر المحاكاة ───────────────────────
def test_dry_run_limit_defaults_and_bridge_always_limited():
    assert app.dry_run_limit_from_settings({}) == 10
    assert app.dry_run_limit_from_settings({"dry_run_limit": 3}) == 3
    # CLI الصريح: 0 بلا حد؛ الجسر: 0/سالب يعود للافتراضي دائماً
    assert app.dry_run_limit_from_settings({"dry_run_limit": 0}) == 0
    assert app.dry_run_limit_from_settings({"dry_run_limit": 0}, bridge=True) == 10
    assert app.dry_run_limit_from_settings({"dry_run_limit": -5}, bridge=True) == 10
    assert app.dry_run_limit_from_settings({"dry_run_limit": "x"}, bridge=True) == 10
    # سقف علوي صريح لمسار الجسر مطابق لحد التحقق: قيمة config ضخمة
    # كُتبت يدوياً لا تمرّ كما هي
    assert app.dry_run_limit_from_settings({"dry_run_limit": 1000}, bridge=True) == 1000
    assert app.dry_run_limit_from_settings({"dry_run_limit": 5000}, bridge=True) == 1000
    assert app.MAX_BRIDGE_DRY_RUN_LIMIT == 1000


def test_build_cli_settings_reads_dry_run_limit_and_hw_encode():
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({
        "SETTINGS": {"DRY_RUN_LIMIT": "4"},
        "STUDIO": {"LOGO_HW_ENCODE": "false"},
    })
    settings = app.build_cli_settings(cfg)
    assert settings["dry_run_limit"] == 4
    assert settings["logo_hw_encode"] is False
    defaults = app.build_cli_settings(configparser.ConfigParser(interpolation=None))
    assert defaults["dry_run_limit"] == 10
    assert defaults["logo_hw_encode"] is True


def test_validate_configuration_rejects_bad_new_values():
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({
        "SETTINGS": {"DRY_RUN_LIMIT": "1001"},
        "BRIDGE": {"AUTOSTART": "true", "ENABLED": "false"},
    })
    errors = validate_configuration(cfg)
    assert any("DRY_RUN_LIMIT" in error for error in errors)
    assert any("AUTOSTART" in error for error in errors)


FILE_CONSTANTS = (
    "STATE_FILE", "FAILED_QUEUE_FILE", "UPLOADED_IDS_FILE", "SEEN_IDS_FILE",
    "UPLOAD_RECEIPTS_FILE", "UPLOAD_RECEIPTS_ARCHIVE_FILE", "HISTORY_FILE",
    "RIGHTS_MANIFEST_FILE", "STATS_FILE", "PAGE_STATUS_FILE", "CHANNEL_INDEX_FILE",
    "AI_KEYS_FILE", "PAGES_FILE", "ACCOUNTS_FILE",
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for name in FILE_CONSTANTS:
        monkeypatch.setattr(app, name, str(tmp_path / f"{name.lower()}.json"), raising=False)
    monkeypatch.setattr(app, "_RECEIPTS_COMPACTED", True)
    monkeypatch.setattr(app, "disk_free_gb", lambda: 100.0)
    monkeypatch.setattr(app, "collect_video_stats", lambda *_a, **_k: None)
    monkeypatch.setattr(app, "send_cycle_summary", lambda *_a, **_k: None)
    return tmp_path


def test_dry_run_cycle_processes_only_limit_and_defers_rest(monkeypatch, sandbox):
    clip = sandbox / "clip.mp4"
    clip.write_bytes(b"video-bytes")
    downloads = []
    links = [f"https://www.facebook.com/reel/{100 + i}" for i in range(5)]
    monkeypatch.setattr(app, "scrape_links_fast", lambda *_a, **_k: links)

    def fake_download(url, page, *_args, **_kwargs):
        downloads.append(url)
        return {"file": str(clip), "title": f"عنوان واضح {url[-3:]}", "desc": "d",
                "duration": 120, "source_page": page, "source_url": url,
                "title_generic": False}

    monkeypatch.setattr(app, "download_video", fake_download)
    monkeypatch.setattr(app, "validate_media", lambda *_a, **_k: (True, {}))
    monkeypatch.setattr(app, "finalize_video", lambda path, _log=None: path)

    settings = app.build_cli_settings(configparser.ConfigParser(interpolation=None))
    settings.update({
        "account": "acc", "fast_scrape": True,
        "facebook_network_preflight": False, "cookies_enabled": False,
        "dedupe_content": False, "review_before_upload": False,
        "content_review_enabled": False, "ai_enabled": False,
        "local_transcription_enabled": False, "thumbnail_enabled": False,
        "auto_shorts": False, "shorts_cut_enabled": False,
        "logo_enabled": False, "delete_after_upload": False,
        "schedule_enabled": False, "dry_run": True, "dry_run_limit": 2,
        "rights_gate_mode": "operator_confirmed",
        "rights_operator_basis": "owned",
        "rights_operator_statement": "أقر بأنني مالك المادة وأملك حق إعادة نشرها على قناتي.",
        "rights_operator_evidence": "https://example.test/evidence",
        "min_duration": 0, "max_duration": 0, "between_videos": 0,
        "title_optimize": False, "preserve_facebook_title": True,
    })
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

    class Quota:
        used = 0
        daily_limit = 6

        def can_afford(self, *_a, **_k):
            return True

        def register(self, *_a, **_k):
            self.used += 1

        def mark_exhausted(self):
            self.used = self.daily_limit

    pages = [{"url": "https://www.facebook.com/SomePage", "name": "SomePage",
              "limit": 10, "scroll": 2}]
    app.App._run_cycle(
        worker, {"yt": object(), "quota": Quota(), "account": "acc"},
        pages, settings, False)

    assert len(downloads) == 2
    queue_after = app.load_failed_queue()
    # H8: dry-run requeues processed items fresh too — nothing is consumed.
    assert len(queue_after) == 5
    assert all(item.get("attempts", 0) == 0 for item in queue_after)
    assert any("محاكاة محدودة" in log for log in worker.logs)


# ─────────────────────── تشغيل الجسر التلقائي ───────────────────────
def test_bridge_settings_parse_autostart_default_off():
    cfg = configparser.ConfigParser(interpolation=None)
    assert app.bridge_settings_from_config(cfg)["autostart"] is False
    cfg.read_dict({"BRIDGE": {"AUTOSTART": "true"}})
    assert app.bridge_settings_from_config(cfg)["autostart"] is True


def test_set_bridge_autostart_non_windows_is_clear_noop(monkeypatch):
    monkeypatch.setattr(app.os, "name", "posix")
    ok, message = app.set_bridge_autostart(True)
    assert ok is False
    assert "Windows" in message
    assert app.bridge_autostart_registered() is False


class _FakeWinreg(types.SimpleNamespace):
    HKEY_CURRENT_USER = object()
    KEY_SET_VALUE = 2
    KEY_QUERY_VALUE = 1
    REG_SZ = 1

    def __init__(self):
        super().__init__()
        self.values = {}

    def OpenKey(self, _root, _path, _reserved, _access):

        class _Key:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        return _Key()

    def SetValueEx(self, _key, name, _reserved, _kind, value):
        self.values[name] = value

    def DeleteValue(self, _key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]

    def QueryValueEx(self, _key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ


def test_set_bridge_autostart_registers_and_removes_run_key(monkeypatch):
    fake = _FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(app.os, "name", "nt")

    ok, _message = app.set_bridge_autostart(True)
    assert ok is True
    command = fake.values[app.BRIDGE_AUTOSTART_VALUE]
    # وضع مميّز يحترم ENABLED+AUTOSTART، لا --bridge اليدوي الفرضي
    assert command.endswith("--bridge-autostart-run")
    assert command == app.bridge_autostart_command()
    assert app.bridge_autostart_registered() is True

    ok, _message = app.set_bridge_autostart(False)
    assert ok is True
    assert app.BRIDGE_AUTOSTART_VALUE not in fake.values
    # حذف ثانٍ بلا قيمة مسجلة لا يفشل
    assert app.set_bridge_autostart(False)[0] is True


def test_sync_bridge_autostart_requires_bridge_enabled(monkeypatch):
    calls = []
    monkeypatch.setattr(
        app, "bridge_autostart_registered_command",
        lambda: app.bridge_autostart_command())
    monkeypatch.setattr(
        app, "set_bridge_autostart",
        lambda enabled: calls.append(enabled) or (True, ""))
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"BRIDGE": {"ENABLED": "false", "AUTOSTART": "true"}})
    monkeypatch.setattr(app, "config", cfg)
    # جسر معطّل + تسجيل موجود = يُحذف التسجيل
    app.sync_bridge_autostart()
    assert calls == [False]


def test_bridge_autostart_cli_on_refuses_disabled_bridge(monkeypatch, capsys):
    cfg = configparser.ConfigParser(interpolation=None)
    monkeypatch.setattr(app, "config", cfg)
    assert app.run_bridge_autostart_cli("on") == 2
    assert "فعّل الجسر" in capsys.readouterr().out


def _bridge_config(monkeypatch, enabled, autostart):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict({"BRIDGE": {
        "ENABLED": "true" if enabled else "false",
        "AUTOSTART": "true" if autostart else "false",
    }})
    monkeypatch.setattr(app, "config", cfg)
    return cfg


@pytest.mark.parametrize("enabled,autostart", [
    (False, True), (True, False), (False, False),
])
def test_bridge_autostart_run_exits_quietly_unless_both_enabled(
        monkeypatch, capsys, enabled, autostart):
    # تسجيل Run قديم باقٍ لا يعيد تشغيل جسر معطّل عند تسجيل الدخول
    _bridge_config(monkeypatch, enabled, autostart)

    def forbidden(**_kwargs):
        raise AssertionError("لا يجب بدء خادم الجسر")

    monkeypatch.setattr(app, "sync_bridge_server", forbidden)
    monkeypatch.setattr(app, "run_bridge_cli", forbidden)
    assert app.run_bridge_autostart_run_cli() == 0
    assert "معطّل" in capsys.readouterr().out


def test_bridge_autostart_run_starts_without_forcing_when_both_enabled(monkeypatch):
    _bridge_config(monkeypatch, True, True)
    calls = []
    monkeypatch.setattr(
        app, "run_bridge_cli",
        lambda force_enable=True: calls.append(force_enable) or 0)
    assert app.run_bridge_autostart_run_cli() == 0
    assert calls == [False]  # بلا فرض تفعيل: ENABLED محترم


def test_manual_bridge_cli_still_forces_enable(monkeypatch):
    # --bridge اليدوي يبقى كما هو: يفرض التفعيل ويحترم شرط الرمز فقط
    calls = []
    server = types.SimpleNamespace(running=False, port=8765)

    def fake_sync(is_busy_cb=None, log_cb=None, force_enable=False):
        calls.append(force_enable)
        return server, None

    monkeypatch.setattr(app, "sync_bridge_server", fake_sync)
    assert app.run_bridge_cli() == 0
    assert calls == [True]


def test_main_dispatches_bridge_autostart_run_and_rejects_combos(monkeypatch):
    monkeypatch.setattr(app, "run_bridge_autostart_run_cli", lambda: 0)
    assert app.main(["--bridge-autostart-run"]) == 0
    with pytest.raises(SystemExit):
        app.main(["--bridge-autostart-run", "--bridge"])


def test_bridge_autostart_stale_run_value_is_rewritten(monkeypatch):
    fake = _FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(app.os, "name", "nt")
    # تسجيل قديم: مسار منقول والأمر اليدوي الفرضي
    fake.values[app.BRIDGE_AUTOSTART_VALUE] = r'"C:\old\facbock-yo.exe" --bridge'
    assert app.bridge_autostart_registered() is False

    _bridge_config(monkeypatch, True, True)
    ok, _message = app.sync_bridge_autostart()
    assert ok is True
    assert fake.values[app.BRIDGE_AUTOSTART_VALUE] == app.bridge_autostart_command()
    assert app.bridge_autostart_registered() is True


def test_bridge_autostart_stale_run_value_deleted_when_disabled(monkeypatch):
    fake = _FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(app.os, "name", "nt")
    fake.values[app.BRIDGE_AUTOSTART_VALUE] = r'"C:\old\facbock-yo.exe" --bridge'

    _bridge_config(monkeypatch, False, True)
    ok, _message = app.sync_bridge_autostart()
    assert ok is True
    assert app.BRIDGE_AUTOSTART_VALUE not in fake.values


def test_bridge_autostart_exact_run_value_is_left_alone(monkeypatch):
    fake = _FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(app.os, "name", "nt")
    fake.values[app.BRIDGE_AUTOSTART_VALUE] = app.bridge_autostart_command()

    def forbidden(_enabled):
        raise AssertionError("القيمة المطابقة لا تُعاد كتابتها")

    monkeypatch.setattr(app, "set_bridge_autostart", forbidden)
    _bridge_config(monkeypatch, True, True)
    assert app.sync_bridge_autostart() == (True, "")


def test_disabling_bridge_checkbox_clears_autostart_checkbox():
    class Var:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    ui = app.App.__new__(app.App)
    ui.bridge_enabled_var = Var(False)
    ui.bridge_autostart_var = Var(True)
    ui._on_bridge_enabled_toggle()
    assert ui.bridge_autostart_var.get() is False
    # تفعيل الجسر لا يفرض التشغيل التلقائي
    ui.bridge_enabled_var = Var(True)
    ui._on_bridge_enabled_toggle()
    assert ui.bridge_autostart_var.get() is False


# ─────────────────────── NVENC لتركيب الشعار ───────────────────────
def test_nvenc_available_detects_encoder_and_caches(monkeypatch):
    media_processing._NVENC_CACHE.clear()
    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            cmd, 0, stdout=" V....D h264_nvenc  NVIDIA NVENC H.264 encoder\n",
            stderr="")

    monkeypatch.setattr(media_processing.subprocess, "run", fake_run)
    assert media_processing.nvenc_available("/usr/bin/ffmpeg") is True
    assert media_processing.nvenc_available("/usr/bin/ffmpeg") is True
    assert len(calls) == 1  # مخزّن: لا فحص ثانٍ

    media_processing._NVENC_CACHE.clear()
    monkeypatch.setattr(
        media_processing.subprocess, "run",
        lambda cmd, **_k: subprocess.CompletedProcess(
            cmd, 0, stdout=" V....D libx264  libx264 H.264\n", stderr=""))
    assert media_processing.nvenc_available("/usr/bin/ffmpeg") is False
    media_processing._NVENC_CACHE.clear()


class _Commands(list):
    timeouts = None


def _overlay_harness(monkeypatch, tmp_path, run_results, probe_durations=None):
    source = tmp_path / "in.mp4"
    source.write_bytes(b"video")
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"png")
    commands = _Commands()
    commands.timeouts = []
    results = iter(run_results)
    durations = iter(probe_durations) if probe_durations is not None else None

    def fake_run(cmd, **kwargs):
        commands.append(cmd)
        commands.timeouts.append(kwargs.get("timeout"))
        result = next(results)
        if result == "timeout":
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
        if result == "oserror":
            raise OSError("تعذر تشغيل ffmpeg")
        if result == 0:
            with open(cmd[-1], "wb") as handle:
                handle.write(b"branded")
        return subprocess.CompletedProcess(cmd, result, stdout="", stderr="boom")

    def fake_probe(_path):
        if durations is None:
            return 640, 360, 60.0
        return 640, 360, next(durations)

    monkeypatch.setattr(media_processing.shutil, "which", lambda _n: "/usr/bin/ffmpeg")
    monkeypatch.setattr(media_processing, "probe_video", fake_probe)
    monkeypatch.setattr(
        media_processing, "create_logo_badge",
        lambda *_a, **_k: types.SimpleNamespace(
            save=lambda path, **_kw: open(path, "wb").write(b"badge")))
    monkeypatch.setattr(media_processing.subprocess, "run", fake_run)
    return str(source), str(logo), commands


def test_logo_overlay_uses_nvenc_when_available(monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(monkeypatch, tmp_path, [0])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: True)
    output = media_processing.apply_logo_overlay(source, logo)
    assert output is not None
    assert len(commands) == 1
    assert "h264_nvenc" in commands[0]
    assert "libx264" not in commands[0]


def test_logo_overlay_falls_back_to_libx264_on_nvenc_failure(monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(monkeypatch, tmp_path, [1, 0])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: True)
    logs = []
    output = media_processing.apply_logo_overlay(source, logo, log_cb=logs.append)
    assert output is not None
    assert len(commands) == 2
    assert "h264_nvenc" in commands[0]
    assert "libx264" in commands[1]
    assert any("NVENC" in log for log in logs)


def test_logo_overlay_hw_encode_off_never_probes_nvenc(monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(monkeypatch, tmp_path, [0])

    def forbidden(_b=None):
        raise AssertionError("لا يجب فحص NVENC عند إطفاء الترميز العتادي")

    monkeypatch.setattr(media_processing, "nvenc_available", forbidden)
    output = media_processing.apply_logo_overlay(source, logo, hw_encode=False)
    assert output is not None
    assert "libx264" in commands[0]


@pytest.mark.parametrize("nvenc_failure", ["timeout", "oserror"])
def test_logo_overlay_falls_back_on_nvenc_timeout_and_oserror(
        monkeypatch, tmp_path, nvenc_failure):
    source, logo, commands = _overlay_harness(
        monkeypatch, tmp_path, [nvenc_failure, 0])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: True)
    output = media_processing.apply_logo_overlay(source, logo)
    assert output is not None
    assert len(commands) == 2
    assert "h264_nvenc" in commands[0]
    assert "libx264" in commands[1]
    # مهلة كل محاولة محدودة؛ محاولتان كحد أقصى فلا مضاعفة بلا حد
    assert commands.timeouts == [
        media_processing.LOGO_ENCODE_TIMEOUT_SECONDS] * 2


def test_logo_overlay_falls_back_on_truncated_nvenc_output(monkeypatch, tmp_path):
    # NVENC يخرج برمز صفري لكن مدة الإخراج مبتورة: رجوع إلى libx264
    source, logo, commands = _overlay_harness(
        monkeypatch, tmp_path, [0, 0], probe_durations=[60.0, 10.0, 60.0])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: True)
    output = media_processing.apply_logo_overlay(source, logo)
    assert output is not None
    assert len(commands) == 2
    assert "libx264" in commands[1]


def test_logo_overlay_libx264_failure_is_not_retried(monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(monkeypatch, tmp_path, ["timeout"])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: False)
    logs = []
    output = media_processing.apply_logo_overlay(source, logo, log_cb=logs.append)
    assert output is None
    assert len(commands) == 1
    assert any("مهلة" in log for log in logs)


def test_logo_overlay_no_third_attempt_after_libx264_fallback_fails(
        monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(
        monkeypatch, tmp_path, ["timeout", "oserror"])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: True)
    output = media_processing.apply_logo_overlay(source, logo)
    assert output is None
    assert len(commands) == 2


def test_logo_overlay_truncated_libx264_output_still_rejected(monkeypatch, tmp_path):
    source, logo, commands = _overlay_harness(
        monkeypatch, tmp_path, [0], probe_durations=[60.0, 10.0])
    monkeypatch.setattr(media_processing, "nvenc_available", lambda _b=None: False)
    logs = []
    output = media_processing.apply_logo_overlay(source, logo, log_cb=logs.append)
    assert output is None
    assert len(commands) == 1
    assert any("مدة الإخراج" in log for log in logs)
