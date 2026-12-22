# -*- coding: utf-8 -*-
"""اختبارات 4.49.53: تأكيد إعادة العنونة في النسخة المجمّدة على Windows.

السياق الحي (2026-12-22): --retitle-counter-titles --apply على جهاز
المستخدم ألغى دائماً رغم تمرير «نعم» عبر stdin بترميز UTF-8 وcp1256
وPYTHONUTF8=1 وإعادة توجيه ملف مع chcp 65001 — input() النصي في
النسخة المجمّدة يشوّه المدخل العربي. القارئ الجديد يقرأ البايتات
مباشرة ويفك UTF-8 ثم cp1256، ويقبل yes أيضاً.
"""
from __future__ import annotations

import io
import json
import sys

import pytest

import fb_youtube_uploader_v49_pro as app


class _FakeStdin:
    def __init__(self, raw: bytes):
        self.buffer = io.BytesIO(raw)


def _confirm(monkeypatch, raw: bytes):
    monkeypatch.setattr(sys, "stdin", _FakeStdin(raw))
    return app._read_confirmation("؟ ")


def test_confirmation_utf8_bytes(monkeypatch):
    assert _confirm(monkeypatch, "نعم\n".encode("utf-8")) == "نعم"


def test_confirmation_utf8_bom_bytes(monkeypatch):
    assert _confirm(monkeypatch, b"\xef\xbb\xbf" + "نعم\r\n".encode()) == "نعم"


def test_confirmation_cp1256_bytes(monkeypatch):
    assert _confirm(monkeypatch, "نعم\n".encode("cp1256")) == "نعم"


def test_confirmation_yes_ascii(monkeypatch):
    assert _confirm(monkeypatch, b"yes\n") == "yes"


def test_confirmation_eof_raises(monkeypatch):
    monkeypatch.setattr(sys, "stdin", _FakeStdin(b""))
    with pytest.raises(EOFError):
        app._read_confirmation("؟ ")


def _history(tmp_path):
    path = tmp_path / "history.jsonl"
    path.write_text(json.dumps({
        "source_id": "1", "url": "https://www.facebook.com/watch/?v=1",
        "page": "الوطنية TV", "title": "480K", "account": "acc",
        "youtube_id": "vid1", "status": "uploaded",
        "caption": "عنوان حقيقي من التسمية",
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(path)


class _FakeYouTube:
    def __init__(self):
        self.updated = []

    def videos(self):
        outer = self

        class _Videos:
            def list(self, **kwargs):
                class _Req:
                    def execute(self_inner):
                        return {"items": [{"id": kwargs.get("id", ""), "snippet": {
                            "title": "480K", "description": "",
                            "categoryId": "25"}}]}
                return _Req()

            def update(self, **kwargs):
                outer.updated.append(kwargs)

                class _Req:
                    def execute(self_inner):
                        return {}
                return _Req()
        return _Videos()


@pytest.mark.parametrize("raw", [
    "نعم\n".encode("utf-8"),
    "نعم\n".encode("cp1256"),
    b"yes\n",
    b"YES\n",
])
def test_retitle_apply_accepts_byte_confirmation(tmp_path, monkeypatch, raw):
    yt = _FakeYouTube()
    monkeypatch.setattr(sys, "stdin", _FakeStdin(raw))
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, history_path=_history(tmp_path),
        print_fn=lambda *a: None)
    assert code == 0
    assert len(yt.updated) == 1


@pytest.mark.parametrize("raw", ["لا\n".encode("utf-8"), b"no\n", b"\n", b""])
def test_retitle_apply_wrong_or_eof_cancels(tmp_path, monkeypatch, raw):
    yt = _FakeYouTube()
    monkeypatch.setattr(sys, "stdin", _FakeStdin(raw))
    code = app.run_retitle_counter_titles(
        apply=True, youtube=yt, history_path=_history(tmp_path),
        print_fn=lambda *a: None)
    assert code == 0
    assert yt.updated == []


# ── نفس عيب التأكيد في enable_automation (تدقيق صباحي 2026-12-22) ──

def _automation_config(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[STUDIO]\nREVIEW_BEFORE_UPLOAD = true\n",
                    encoding="utf-8")
    return path


@pytest.mark.parametrize("raw", ["نعم\n".encode("utf-8"),
                                 "نعم\n".encode("cp1256"), b"yes\n"])
def test_enable_automation_accepts_byte_confirmation(
        tmp_path, monkeypatch, raw):
    import enable_automation as ea
    config = _automation_config(tmp_path)
    monkeypatch.setattr(sys, "stdin", _FakeStdin(raw))
    code = ea.main(["--config", str(config), "--basis", "owned",
                    "--statement", "أملك حق هذا المحتوى كاملاً وأتحمل مسؤوليته"])
    assert code == 0
    assert "operator_confirmed" in config.read_text(encoding="utf-8")


@pytest.mark.parametrize("raw", ["لا\n".encode("utf-8"), b""])
def test_enable_automation_wrong_or_eof_cancels_cleanly(
        tmp_path, monkeypatch, raw):
    import enable_automation as ea
    config = _automation_config(tmp_path)
    before = config.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", _FakeStdin(raw))
    code = ea.main(["--config", str(config), "--basis", "owned",
                    "--statement", "أملك حق هذا المحتوى كاملاً وأتحمل مسؤوليته"])
    assert code == 1
    assert config.read_text(encoding="utf-8") == before
