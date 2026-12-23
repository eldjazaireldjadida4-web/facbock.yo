from __future__ import annotations

import configparser
import sys
from types import SimpleNamespace

import pytest

import local_transcription as transcription
from settings_validation import validate_configuration


def _real_spec(tmp_path, name):
    pkg = tmp_path / name
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "submodule.py").write_text("", encoding="utf-8")
    return SimpleNamespace(
        origin=str(pkg / "__init__.py"),
        submodule_search_locations=[str(pkg)],
    )


def test_runtime_status_available(monkeypatch, tmp_path):
    monkeypatch.setattr(transcription.importlib.util, "find_spec",
                        lambda name: _real_spec(tmp_path, name))
    status = transcription.transcription_runtime_status()
    assert status["available"] is True
    assert status["guidance"] == ""
    assert status["stack_size_mb"] == 193


def test_runtime_status_missing_gives_install_guidance(monkeypatch):
    monkeypatch.setattr(transcription.importlib.util, "find_spec",
                        lambda name: None)
    status = transcription.transcription_runtime_status()
    assert status["available"] is False
    assert "requirements-transcribe.txt" in status["guidance"]
    assert "193MB" in status["guidance"]


def test_resolve_device_cpu_and_cuda_explicit():
    assert transcription._resolve_device("cpu") == ("cpu", "int8")
    assert transcription._resolve_device("cuda") == ("cuda", "float16")
    assert transcription._resolve_device("CPU") == ("cpu", "int8")


def test_resolve_device_auto_falls_back_to_cpu(monkeypatch):
    fake = SimpleNamespace(get_cuda_device_count=lambda: 0)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert transcription._resolve_device("auto") == ("cpu", "int8")


def test_resolve_device_auto_picks_cuda(monkeypatch):
    fake = SimpleNamespace(get_cuda_device_count=lambda: 1)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert transcription._resolve_device("auto") == ("cuda", "float16")


def test_resolve_device_auto_survives_broken_ctranslate2(monkeypatch):
    def boom():
        raise RuntimeError("no driver")
    fake = SimpleNamespace(get_cuda_device_count=boom)
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert transcription._resolve_device("auto") == ("cpu", "int8")


def test_resolve_device_rejects_unknown():
    with pytest.raises(transcription.LocalTranscriptionError, match="غير مدعوم"):
        transcription._resolve_device("tpu")


def test_transcribe_passes_device(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    seen = {}
    class FakeModel:
        def transcribe(self, path, **kw):
            return iter([SimpleNamespace(text="نص")]), SimpleNamespace(language="ar")
    def load(name, device="auto"):
        seen["device"] = device
        return FakeModel()
    monkeypatch.setattr(transcription, "_load_model", load)
    assert transcription.transcribe_video_file(video, device="cuda") == "نص"
    assert seen["device"] == "cuda"


def test_missing_package_error_has_guidance(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    def fail(name, device="auto"):
        raise ImportError("no")
    monkeypatch.setattr(transcription, "_load_model", fail)
    with pytest.raises(transcription.LocalTranscriptionError,
                       match="requirements-transcribe"):
        transcription.transcribe_video_file(video)


def test_device_validation():
    cfg = configparser.ConfigParser()
    cfg.read_dict({"AI": {"TRANSCRIPTION_DEVICE": "tpu"}})
    errors = validate_configuration(cfg)
    assert any("TRANSCRIPTION_DEVICE" in e for e in errors)
    cfg2 = configparser.ConfigParser()
    cfg2.read_dict({"AI": {"TRANSCRIPTION_DEVICE": "cuda"}})
    assert not any("TRANSCRIPTION_DEVICE" in e
                   for e in validate_configuration(cfg2))


def test_runtime_status_survives_broken_module_spec(monkeypatch):
    def boom(name):
        raise ValueError(f"{name}.__spec__ is None")
    monkeypatch.setattr(transcription.importlib.util, "find_spec", boom)
    status = transcription.transcription_runtime_status()
    assert status["available"] is False
    assert "faster_whisper" in status["missing"]


def test_runtime_status_partial_install_is_not_available(monkeypatch, tmp_path):
    monkeypatch.setattr(
        transcription.importlib.util, "find_spec",
        lambda name: None if name == "ctranslate2" else _real_spec(tmp_path, name))
    status = transcription.transcription_runtime_status()
    assert status["available"] is False
    assert status["missing"] == ["ctranslate2"]
    assert "requirements-transcribe.txt" in status["guidance"]


def test_runtime_status_frozen_guidance_does_not_say_pip_install(monkeypatch):
    monkeypatch.setattr(transcription.sys, "frozen", True, raising=False)
    monkeypatch.setattr(transcription.importlib.util, "find_spec",
                        lambda name: None)
    status = transcription.transcription_runtime_status()
    assert status["frozen"] is True
    assert "pip install" not in status["guidance"]
    assert "من المصدر" in status["guidance"]


def _fake_whisper(monkeypatch, cuda_error=None):
    calls = []

    class FakeWhisperModel:
        def __init__(self, name, device=None, compute_type=None, **kwargs):
            calls.append((device, compute_type))
            if device == "cuda" and cuda_error is not None:
                raise cuda_error

        def transcribe(self, path, **kwargs):
            return (iter([SimpleNamespace(text="نص")]),
                    SimpleNamespace(language="ar"))

    fake = SimpleNamespace(WhisperModel=FakeWhisperModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    monkeypatch.setitem(
        sys.modules, "ctranslate2",
        SimpleNamespace(get_cuda_device_count=lambda: 1))
    transcription._load_model.cache_clear()
    return calls


def test_auto_device_falls_back_to_cpu_when_cuda_construction_fails(
        tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    calls = _fake_whisper(
        monkeypatch, RuntimeError("Library libcudnn_ops.so.9 is not found"))
    try:
        assert transcription.transcribe_video_file(video, device="auto") == "نص"
    finally:
        transcription._load_model.cache_clear()
    assert calls == [("cuda", "float16"), ("cpu", "int8")]


def test_explicit_cuda_failure_gives_actionable_guidance(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    calls = _fake_whisper(monkeypatch, RuntimeError("no cudnn"))
    try:
        with pytest.raises(transcription.LocalTranscriptionError,
                           match="TRANSCRIPTION_DEVICE"):
            transcription.transcribe_video_file(video, device="cuda")
    finally:
        transcription._load_model.cache_clear()
    assert calls == [("cuda", "float16")]


def test_invalid_device_rejected_before_missing_package(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"; video.write_bytes(b"v")
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(transcription.LocalTranscriptionError, match="غير مدعوم"):
        transcription.transcribe_video_file(video, device="tpu")


def test_gui_wires_transcription_device():
    # الواجهة كانت تثبّت auto في إعدادات العامل وتتجاهل config كلياً.
    from pathlib import Path
    source = (Path(__file__).resolve().parent.parent
              / "fb_youtube_uploader_v49_pro.py").read_text(encoding="utf-8")
    assert '("AI", "TRANSCRIPTION_DEVICE", "auto")' in source
    assert '("AI", "TRANSCRIPTION_DEVICE"): self.transcription_device_var.get()' in source
    assert '"transcription_device": "auto"' not in source
