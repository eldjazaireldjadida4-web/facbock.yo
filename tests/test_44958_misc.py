"""انحدارات تدقيق 4.49.58: مثبّت الجسر، المحدّث، تصنيف الأخطاء، التفريغ.

- المثبّت: كشف إعادة تشغيل الجسر كان يبحث عن النص الحرفي
  ``enabled = true`` فيفشل مع ``enabled=true`` أو اختلاف حالة الأحرف.
- المحدّث: سقف الحجم كان يُفحص بعد اكتمال التنزيل، والمضيف غير مقيد،
  والاسم المؤقت ثابت في مجلد مشترك.
- تصنيف الأخطاء: 413/415/422/451 كانت قابلة للإعادة، والسبب الأول
  وحده يُقرأ، وحمولة str/BOM تُهمل.
- التفريغ: مجلد فارغ باسم faster_whisper كان يُبلَّغ «متاحاً».
"""
from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

import local_transcription as transcription
import updater
import uploaderrors
from updater import UpdateError

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "installer" / "facbock-yo.iss"
INSTALLER_NAME = "facbock-yo-4.49.58-windows-x86_64-setup.exe"


# ───────────────────────── المثبّت (.iss) ─────────────────────────

def test_iss_bridge_detection_is_section_aware_ini_parsing():
    text = ISS.read_text(encoding="utf-8")
    # الصيغة الهشة القديمة اختفت تماماً.
    assert "enabled = true" not in text
    assert "autostart = true" not in text
    assert "Pos('enabled" not in text
    # تحليل سطر-بسطر واعٍ بالقسم: [BRIDGE] فقط، ومفتاحاه معاً.
    assert "function BridgeFlagEnabled" in text
    assert "function IniValueIsTrue" in text
    assert "Section = 'bridge'" in text
    assert "InBridgeSection" in text
    assert "BridgeFlagEnabled(Lines, 'enabled')" in text
    assert "BridgeFlagEnabled(Lines, 'autostart')" in text
    # تجريد المسافات وعدم حساسية حالة الأحرف على القسم والمفتاح والقيمة،
    # فتعمل enabled=true وENABLED = True والتابات حول '='.
    assert "Trim(Lines[I])" in text
    assert "Lowercase(Trim(Copy(Line, 2, ClosePos - 2)))" in text
    assert "Key := Lowercase(Trim(Copy(Line, 1, DelimPos - 1)))" in text
    assert "Value := Lowercase(Trim(Value))" in text
    assert "Pos('=', Line)" in text
    # قيم configparser الصادقة كلها، لا true وحدها.
    for truthy in ("'true'", "'1'", "'yes'", "'on'"):
        assert f"Value = {truthy}" in text
    # سطور التعليق لا تُفعّل الجسر.
    assert "(Line[1] = ';') or (Line[1] = '#')" in text
    # إعادة التشغيل نفسها باقية بعد التثبيت.
    assert "'--bridge-autostart-run'" in text
    assert "ssPostInstall" in text


# ───────────────────────── المحدّث ─────────────────────────

class _ChunkResponse:
    """ردّ يسلّم قطعاً محددة ويعدّ القراءات (لإثبات الإيقاف المبكر)."""

    def __init__(self, chunks, headers=None):
        self._chunks = list(chunks)
        self.headers = headers
        self.reads = 0

    def read(self, size=-1):
        self.reads += 1
        return self._chunks.pop(0) if self._chunks else b""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _info(url=None, size=0):
    return updater.UpdateInfo(
        version="4.49.58",
        tag="v4.49.58",
        html_url="https://github.com/eldjazaireldjadida4-web/facbock.yo/releases/tag/v4.49.58",
        download_url=url if url is not None else (
            "https://github.com/eldjazaireldjadida4-web/facbock.yo"
            f"/releases/download/v4.49.58/{INSTALLER_NAME}"
        ),
        size=size,
    )


def _opener_for(response, calls=None):
    def fake(request, timeout=None):
        if calls is not None:
            calls.append(request.full_url)
        return response

    return fake


@pytest.mark.parametrize("host", [
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
])
def test_download_accepts_github_release_hosts(tmp_path, host):
    payload = b"MZ" + b"x" * 100
    info = _info(url=f"https://{host}/releases/{INSTALLER_NAME}", size=len(payload))
    path = updater.download_installer(
        info, dest_dir=tmp_path,
        opener=_opener_for(_ChunkResponse([payload])),
    )
    assert path.read_bytes() == payload


@pytest.mark.parametrize("url", [
    f"https://example.com/{INSTALLER_NAME}",
    f"https://github.com.evil.example/{INSTALLER_NAME}",
    f"https://evilgithub.com/{INSTALLER_NAME}",
    f"http://github.com/{INSTALLER_NAME}",
    f"https://user:pass@github.com/{INSTALLER_NAME}",
    f"https://github.com:8443/{INSTALLER_NAME}",
    "https://github.com/releases/download/v4.49.58/evil.exe",
    "",
])
def test_download_rejects_non_github_or_malformed_urls(tmp_path, url):
    calls = []
    with pytest.raises(UpdateError):
        updater.download_installer(
            _info(url=url, size=10), dest_dir=tmp_path,
            opener=_opener_for(_ChunkResponse([b"MZ"]), calls),
        )
    assert calls == []  # لا طلب شبكي أصلاً
    assert not list(tmp_path.iterdir())


def test_redirect_to_foreign_host_is_rejected():
    handler = updater._RestrictedRedirectHandler()
    request = urllib.request.Request(f"https://github.com/{INSTALLER_NAME}")
    with pytest.raises(UpdateError):
        handler.redirect_request(
            request, io.BytesIO(b""), 302, "Found", {},
            f"https://evil.example/{INSTALLER_NAME}",
        )
    allowed = handler.redirect_request(
        request, io.BytesIO(b""), 302, "Found", {},
        f"https://release-assets.githubusercontent.com/{INSTALLER_NAME}",
    )
    assert allowed.full_url.startswith("https://release-assets.githubusercontent.com/")


def test_download_aborts_during_stream_when_declared_size_exceeded(tmp_path):
    # المعلن 10 بايتات؛ القطعة الثانية تتجاوزه فيُوقف التنزيل عندها
    # ولا تُقرأ الثالثة، ولا يبقى ملف جزئي.
    response = _ChunkResponse([b"MZ" + b"x" * 8, b"y" * 50, b"z" * 50])
    with pytest.raises(UpdateError):
        updater.download_installer(
            _info(size=10), dest_dir=tmp_path, opener=_opener_for(response),
        )
    assert response.reads == 2
    assert not list(tmp_path.iterdir())


def test_download_aborts_during_stream_at_absolute_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "MAX_INSTALLER_BYTES", 10)
    response = _ChunkResponse([b"MZ" + b"x" * 8, b"y" * 50, b"z" * 50])
    with pytest.raises(UpdateError):
        updater.download_installer(
            _info(size=0), dest_dir=tmp_path, opener=_opener_for(response),
        )
    assert response.reads == 2
    assert not list(tmp_path.iterdir())


def test_declared_size_above_absolute_cap_rejected_before_download(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "MAX_INSTALLER_BYTES", 10)
    calls = []
    with pytest.raises(UpdateError):
        updater.download_installer(
            _info(size=11), dest_dir=tmp_path,
            opener=_opener_for(_ChunkResponse([b"MZ"]), calls),
        )
    assert calls == []


def test_content_length_above_cap_rejected_before_body_read(tmp_path):
    response = _ChunkResponse([b"MZ" + b"x" * 100], headers={"Content-Length": "9999"})
    with pytest.raises(UpdateError):
        updater.download_installer(
            _info(size=102), dest_dir=tmp_path, opener=_opener_for(response),
        )
    assert response.reads == 0
    assert not list(tmp_path.iterdir())


def test_download_uses_unique_temp_name_and_spares_existing_file(tmp_path):
    payload = b"MZ" + b"x" * 100
    pre_existing = tmp_path / INSTALLER_NAME
    pre_existing.write_bytes(b"old")
    first = updater.download_installer(
        _info(size=len(payload)), dest_dir=tmp_path,
        opener=_opener_for(_ChunkResponse([payload])),
    )
    second = updater.download_installer(
        _info(size=len(payload)), dest_dir=tmp_path,
        opener=_opener_for(_ChunkResponse([payload])),
    )
    assert first != second
    assert first.name != INSTALLER_NAME and second.name != INSTALLER_NAME
    assert first.name.startswith(INSTALLER_NAME[: -len(".exe")] + "-")
    assert first.suffix == ".exe" and second.suffix == ".exe"
    assert first.read_bytes() == payload
    assert second.read_bytes() == payload
    assert pre_existing.read_bytes() == b"old"


def test_check_for_update_rejects_asset_on_foreign_host():
    payload = json.dumps({
        "tag_name": "v4.49.58",
        "html_url": "https://github.com/x/y/releases/tag/v4.49.58",
        "assets": [{
            "name": INSTALLER_NAME,
            "browser_download_url": f"https://example.com/{INSTALLER_NAME}",
            "size": 102,
        }],
    }).encode("utf-8")

    def fake(request, timeout=None):
        return _ChunkResponse([payload])

    assert updater.check_for_update("4.49.57", opener=fake) is None


# ───────────────────────── تصنيف أخطاء الرفع ─────────────────────────

def _http_error(status, reasons=(), *, as_str=False, bom=False):
    if isinstance(reasons, str):
        reasons = (reasons,)
    body = json.dumps({
        "error": {"errors": [{"reason": reason} for reason in reasons]},
    })
    if bom:
        body = "\ufeff" + body
    content = body if as_str else body.encode("utf-8")
    return SimpleNamespace(
        resp=SimpleNamespace(status=status), content=content,
    )


@pytest.mark.parametrize("status", [413, 415, 422, 451])
def test_fatal_statuses_are_not_retryable(status):
    assert status in uploaderrors.FATAL_STATUSES
    assert status in uploaderrors.NON_RETRYABLE_STATUSES
    assert uploaderrors.classify_upload_error(_http_error(status)) == "fatal"
    # سبب عابر مرافق لا يعيد تصنيف رفض قاطع إلى محاولة أخرى.
    error = _http_error(status, "backendError")
    assert uploaderrors.classify_upload_error(error) == "fatal"


def test_all_error_reasons_are_scanned_not_just_first():
    # سبب مجهول أولاً يخفي الحصة إن قُرئ الأول وحده.
    error = _http_error(403, ["somethingNew", "quotaExceeded"])
    assert uploaderrors.classify_upload_error(error) == "quota"
    assert uploaderrors._http_reasons(error) == ["somethingNew", "quotaExceeded"]
    assert uploaderrors._http_reason(error) == "somethingNew"
    # حد القناة يتقدم على سبب قابل للإعادة ولو جاء بعده.
    error = _http_error(400, ["backendError", "uploadLimitExceeded"])
    assert uploaderrors.classify_upload_error(error) == "channel_limit"
    # سبب قابل للإعادة في أي موضع يُلتقط.
    error = _http_error(403, ["somethingNew", "rateLimitExceeded"])
    assert uploaderrors.classify_upload_error(error) == "retryable"


@pytest.mark.parametrize("kwargs", [
    {"as_str": True},
    {"bom": True},
    {"as_str": True, "bom": True},
])
def test_str_and_bom_payloads_are_tolerated(kwargs):
    error = _http_error(403, "quotaExceeded", **kwargs)
    assert uploaderrors.classify_upload_error(error) == "quota"
    assert uploaderrors._http_reasons(error) == ["quotaExceeded"]


def test_bytearray_and_malformed_payloads():
    error = _http_error(403, "dailyLimitExceeded")
    error.content = bytearray(error.content)
    assert uploaderrors.classify_upload_error(error) == "quota"
    malformed = SimpleNamespace(
        resp=SimpleNamespace(status=503), content=b"\xef\xbb\xbfnot json",
    )
    assert uploaderrors.classify_upload_error(malformed) == "retryable"
    assert uploaderrors._http_reasons(malformed) == []


# ───────────────────────── كشف التفريغ المحلي ─────────────────────────

def _make_package(root: Path, name: str, *, submodules=("core.py",)) -> SimpleNamespace:
    package_dir = root / name
    package_dir.mkdir(parents=True)
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    for submodule in submodules:
        (package_dir / submodule).write_text("", encoding="utf-8")
    return SimpleNamespace(
        origin=str(package_dir / "__init__.py"),
        submodule_search_locations=[str(package_dir)],
    )


def _all_real_specs(root: Path) -> dict:
    return {
        name: _make_package(root, name)
        for name in transcription.REQUIRED_MODULES
    }


def _status_with_specs(monkeypatch, specs: dict) -> dict:
    monkeypatch.setattr(
        transcription.importlib.util, "find_spec",
        lambda name: specs.get(name),
    )
    return transcription.transcription_runtime_status()


def test_runtime_status_available_with_real_packages(tmp_path, monkeypatch):
    status = _status_with_specs(monkeypatch, _all_real_specs(tmp_path))
    assert status["available"] is True
    assert status["missing"] == []


def test_empty_directory_is_not_faster_whisper(tmp_path, monkeypatch):
    specs = _all_real_specs(tmp_path / "site")
    empty = tmp_path / "empty" / "faster_whisper"
    empty.mkdir(parents=True)
    # مجلد فارغ على المسار: spec حزمة نطاق بلا origin.
    specs["faster_whisper"] = SimpleNamespace(
        origin=None, submodule_search_locations=[str(empty)],
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["available"] is False
    assert status["missing"] == ["faster_whisper"]


def test_init_only_stub_is_not_faster_whisper(tmp_path, monkeypatch):
    specs = _all_real_specs(tmp_path / "site")
    specs["faster_whisper"] = _make_package(
        tmp_path / "stub", "faster_whisper", submodules=(),
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["available"] is False
    assert status["missing"] == ["faster_whisper"]


def test_missing_origin_file_and_single_file_module_rejected(tmp_path, monkeypatch):
    specs = _all_real_specs(tmp_path / "site")
    specs["faster_whisper"] = SimpleNamespace(
        origin=str(tmp_path / "gone" / "__init__.py"),
        submodule_search_locations=[str(tmp_path / "gone")],
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["missing"] == ["faster_whisper"]

    single = tmp_path / "faster_whisper.py"
    single.write_text("", encoding="utf-8")
    specs["faster_whisper"] = SimpleNamespace(
        origin=str(single), submodule_search_locations=None,
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["missing"] == ["faster_whisper"]


def test_empty_directory_for_dependency_is_missing(tmp_path, monkeypatch):
    specs = _all_real_specs(tmp_path / "site")
    empty = tmp_path / "empty" / "ctranslate2"
    empty.mkdir(parents=True)
    specs["ctranslate2"] = SimpleNamespace(
        origin=None, submodule_search_locations=[str(empty)],
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["available"] is False
    assert status["missing"] == ["ctranslate2"]


def test_namespace_dependency_with_real_submodules_accepted(tmp_path, monkeypatch):
    specs = _all_real_specs(tmp_path / "site")
    namespace_dir = tmp_path / "ns" / "ctranslate2"
    namespace_dir.mkdir(parents=True)
    (namespace_dir / "core.py").write_text("", encoding="utf-8")
    specs["ctranslate2"] = SimpleNamespace(
        origin=None, submodule_search_locations=[str(namespace_dir)],
    )
    status = _status_with_specs(monkeypatch, specs)
    assert status["available"] is True


def test_spec_sanity_rejects_none_and_attributeless_specs():
    assert transcription._spec_looks_installed(None) is False
    assert transcription._spec_looks_installed(object()) is False
    assert transcription._spec_looks_installed(
        object(), require_package=True,
    ) is False
