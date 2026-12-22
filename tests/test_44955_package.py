# -*- coding: utf-8 -*-
"""اختبارات 4.49.55: فحص وجود يوتيوب في المحاكاة + تقرير السجل.

السياق الحي (2026-12-22): تطبيق إعادة عنونة السبعة المعتمدة وجدها
كلها محذوفة من يوتيوب، والسجل يحمل 50 مرفوعاً بعناوين عدّادات.
المحاكاة الآن تفحص الوجود قراءةً فقط قبل أي قرار، وتقرير السجل
يعرض نظافة history.jsonl دون لمسه. وفيه إصلاحا تدقيق 4.49.54:
إغلاق stdin عند التأكيد إلغاء نظيف لا تتبّع استثناء، وقراءة محدودة.
"""
from __future__ import annotations

import io
import json
import re
import sys

import pytest

import fb_youtube_uploader_v49_pro as app
from console_encoding import read_confirmation


def _history(tmp_path, records, extra_lines=()):
    path = tmp_path / "history.jsonl"
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    lines.extend(extra_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def _record(vid, title="480K", account="account1", **kw):
    return {"youtube_id": vid, "title": title, "status": "uploaded",
            "url": f"https://facebook.com/watch/{vid}",
            "page": "الوطنية TV", "account": account, **kw}


class FakeYouTube:
    """عميل محاكى: list بدفعات من خريطة id->عنوان؛ غائب = محذوف."""

    def __init__(self, titles=None, list_error=None):
        self.titles = titles or {}
        self.list_error = list_error
        self.list_calls = []
        self.updates = []

    def videos(self):
        outer = self

        class Videos:
            def list(self, part, id):
                outer.list_calls.append((part, id))

                class Req:
                    def execute(self):
                        if outer.list_error:
                            raise outer.list_error
                        return {"items": [
                            {"id": vid,
                             "snippet": {"title": outer.titles[vid]}}
                            for vid in id.split(",")
                            if vid in outer.titles]}
                return Req()

            def update(self, part, body):
                outer.updates.append(body)

                class Req:
                    def execute(self):
                        return body
                return Req()
        return Videos()


# ── فحص الوجود في المحاكاة ────────────────────────────────────────

def test_dry_run_marks_counter_missing_good(tmp_path):
    records = [_record("aaa"), _record("bbb", "215K"),
               _record("ccc", "3K")]
    yt = FakeYouTube(titles={"aaa": "480K",
                             "ccc": "عنوان جيد كتبه المستخدم"})
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=_history(tmp_path, records))
    assert code == 0
    assert yt.updates == []  # قراءة فقط
    text = "\n".join(out)
    assert "aaa" in text and "يوتيوب: موجود بعنوان عدّاد" in text
    assert "يوتيوب: محذوف أو غير موجود" in text  # bbb غائب
    assert "يوتيوب: عنوانه الحالي جيد" in text
    assert ("فحص يوتيوب: 1 موجود بعنوان عدّاد، "
            "1 محذوف أو غير موجود، 1 عنوانه الحالي جيد") in text


def test_dry_run_batches_of_fifty(tmp_path):
    records = [_record(f"vid{i:03d}") for i in range(51)]
    yt = FakeYouTube(titles={f"vid{i:03d}": "480K" for i in range(51)})
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=_history(tmp_path, records))
    assert code == 0
    assert [len(call[1].split(",")) for call in yt.list_calls] == [50, 1]
    assert all(call[0] == "snippet" for call in yt.list_calls)
    assert "51 موجود بعنوان عدّاد" in "\n".join(out)


def test_no_youtube_check_skips_client(tmp_path):
    yt = FakeYouTube(titles={"aaa": "480K"})
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=_history(tmp_path, [_record("aaa")]),
        youtube_check=False)
    assert code == 0
    assert yt.list_calls == [] and yt.updates == []
    assert "بلا فحص يوتيوب" in "\n".join(out)


def test_auth_unavailable_degrades_gracefully(tmp_path):
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube={}, print_fn=out.append,
        history_path=_history(tmp_path, [_record("aaa")]))
    assert code == 0  # القائمة لا تسقط
    text = "\n".join(out)
    assert "aaa" in text
    assert "تعذر فحص الوجود على يوتيوب" in text
    assert "يوتيوب: غير مؤكد" in text
    assert "1 غير مؤكد" in text


def test_list_error_degrades_gracefully(tmp_path):
    yt = FakeYouTube(list_error=RuntimeError("quota token=SECRET123456"))
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube=yt, print_fn=out.append,
        history_path=_history(tmp_path, [_record("aaa")]))
    assert code == 0
    text = "\n".join(out)
    assert "تعذر فحص الوجود على يوتيوب" in text
    assert "SECRET123456" not in text  # منقّح
    assert "يوتيوب: غير مؤكد" in text


def test_check_per_account_clients(tmp_path):
    records = [_record("aaa", account="account1"),
               _record("bbb", account="account2")]
    yt1 = FakeYouTube(titles={"aaa": "480K"})
    yt2 = FakeYouTube(titles={})  # bbb محذوف على حسابه
    out = []
    code = app.run_retitle_counter_titles(
        apply=False, youtube={"account1": yt1, "account2": yt2},
        print_fn=out.append, history_path=_history(tmp_path, records))
    assert code == 0
    assert yt1.list_calls[0][1] == "aaa"
    assert yt2.list_calls[0][1] == "bbb"
    text = "\n".join(out)
    assert "1 موجود بعنوان عدّاد" in text
    assert "1 محذوف أو غير موجود" in text


# ── تقرير نظافة السجل ─────────────────────────────────────────────

def test_history_report_counts_duplicates_range(tmp_path):
    records = [
        _record("aaa", ts="2026-12-19T16:33:15+00:00"),
        _record("aaa", ts="2026-12-20T10:00:00+00:00"),
        _record("bbb", "عنوان حقيقي كامل",
                ts="2026-12-21T06:12:42+00:00"),
        {"youtube_id": "ccc", "title": "61K #Shorts", "status": "failed",
         "ts": "2026-12-18T09:00:00Z"},
        {"status": "retitled", "youtube_id": "ddd",
         "title": "عنوان جديد", "ts": "2026-12-22T01:00:00+00:00"},
    ]
    path = _history(tmp_path, records, extra_lines=["{سطر تالف", ""])
    before = open(path, "rb").read()
    out = []
    code = app.run_history_report(print_fn=out.append, history_path=path)
    assert code == 0
    text = "\n".join(out)
    assert "إجمالي السطور: 6 (منها 1 تالفة)" in text
    assert "الحالة uploaded: 3" in text
    assert "الحالة failed: 1" in text
    assert "الحالة retitled: 1" in text
    # aaa عدّاد ما يزال في السجل (أحدث سجل uploaded)؛ ccc فاشل لا يُعد
    assert "مرفوعات بعناوين عدّادات/واجهة ما تزال في السجل: 1" in text
    assert "معرفات يوتيوب مكررة: 1 (1 سجلاً زائداً)" in text
    assert "aaa×2" in text
    assert "أقدم سجل: 2026-12-18T09:00:00Z" in text
    assert "أحدث سجل: 2026-12-22T01:00:00+00:00" in text
    assert open(path, "rb").read() == before  # قراءة فقط فعلاً


def test_history_report_missing_and_empty(tmp_path):
    out = []
    assert app.run_history_report(
        print_fn=out.append,
        history_path=str(tmp_path / "nope.jsonl")) == 0
    assert "لا ملف سجل" in "\n".join(out)
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    out = []
    assert app.run_history_report(
        print_fn=out.append, history_path=str(empty)) == 0
    assert "إجمالي السطور: 0" in "\n".join(out)


# ── CLI ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("argv", [
    ["--history-report", "--cli"],
    ["--history-report", "--retitle-counter-titles"],
    ["--history-report", "--bridge"],
    ["--no-youtube-check"],
    ["--retitle-counter-titles", "--apply", "--no-youtube-check"],
])
def test_cli_new_mode_combinations_rejected(argv):
    with pytest.raises(SystemExit) as excinfo:
        app.main(argv)
    assert excinfo.value.code == 2


# ── إصلاحا تدقيق 4.49.54 ──────────────────────────────────────────

class _BrokenStdin:
    def __init__(self, exc):
        self.buffer = self
        self.exc = exc

    def readline(self, *args):
        raise self.exc


@pytest.mark.parametrize("exc", [OSError("closed"), ValueError("closed")])
def test_confirmation_closed_stdin_clean_eof(monkeypatch, exc):
    """stdin مغلق (headless/مجمّد) إلغاء نظيف لا تتبّع استثناء."""
    monkeypatch.setattr(sys, "stdin", _BrokenStdin(exc))
    with pytest.raises(EOFError):
        read_confirmation("؟ ")


def test_confirmation_read_is_bounded(monkeypatch):
    sizes = []

    class RecordingStdin:
        buffer = None

        def readline(self, size=-1):
            sizes.append(size)
            return b"yes\n"

    stdin = RecordingStdin()
    stdin.buffer = stdin
    monkeypatch.setattr(sys, "stdin", stdin)
    assert read_confirmation("؟ ") == "yes"
    assert sizes and 0 < sizes[0] <= 8192


def test_guard_scan_covers_subdirs_and_pin_is_anchored():
    import test_44954_package as guard

    names = {str(p.relative_to(guard.ROOT))
             for p in guard._production_py_files()}
    assert "fb_youtube_uploader_v49_pro.py" in names
    assert not any(name.startswith("tests/") for name in names)
    pattern = r"(?m)^Pillow==13\.0\.0(?:\s|;|$)"
    assert not re.search(pattern, "# Pillow==13.0.0 تعليق فقط\n")
    assert re.search(pattern, "Pillow==13.0.0\n")


def test_confirmation_still_accepts_arabic_bytes(monkeypatch):
    class FakeStdin:
        def __init__(self, raw):
            self.buffer = io.BytesIO(raw)

    monkeypatch.setattr(sys, "stdin",
                        FakeStdin("نعم\n".encode("cp1256")))
    assert read_confirmation("؟ ") == "نعم"
