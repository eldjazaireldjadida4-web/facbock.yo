from __future__ import annotations

import json
from types import SimpleNamespace

import fb_youtube_uploader_v49_pro as app


def test_page_status_round_trip_and_sanitizes_counts(tmp_path):
    path = tmp_path / "page_status.json"
    records = {
        "https://www.facebook.com/news/reels/": {
            "time": "2026-10-28 16:00:00",
            "found": "7",
            "new": -2,
            "status": "تم الفحص",
            "ignored": "value",
        }
    }

    app.save_page_status(records, path)
    loaded = app.load_page_status(path)

    assert loaded == {
        "https://www.facebook.com/news/reels/": {
            "time": "2026-10-28 16:00:00",
            "found": 7,
            "new": 0,
            "status": "تم الفحص",
            "code": "healthy",
            "severity": "ok",
            "action": "لا إجراء؛ المصدر يعمل.",
            "failure_streak": 0,
            "last_success": "2026-10-28 16:00:00",
        }
    }


def test_page_status_ignores_malformed_records(tmp_path):
    path = tmp_path / "page_status.json"
    path.write_text(
        json.dumps({
            "": {"time": "now", "found": 1, "new": 1, "status": "ok"},
            "https://www.facebook.com/news": "not-a-record",
            7: {"time": "now", "found": 1, "new": 1, "status": "ok"},
        }),
        encoding="utf-8",
    )

    assert app.load_page_status(path) == {}


def test_page_status_storage_is_bounded_to_the_newest_500_entries():
    records = {
        f"https://www.facebook.com/page-{index}": {
            "time": f"2026-10-28 00:{index:04d}",
            "found": index,
            "new": index,
            "status": "ok",
        }
        for index in range(501)
    }

    cleaned = app._clean_page_status_records(records)

    assert len(cleaned) == 500
    assert "https://www.facebook.com/page-0" not in cleaned
    assert "https://www.facebook.com/page-500" in cleaned


def test_watch_table_shows_source_health_streak_and_recommendation():
    url = "https://www.facebook.com/news/reels/"

    class FakeTree:
        def __init__(self):
            self.rows = {}

        def get_children(self):
            return list(self.rows)

        def delete(self, item):
            self.rows.pop(item, None)

        def insert(self, _parent, _index, *, iid, values, tags):
            self.rows[iid] = {"values": values, "tags": tags}

    class FakeLabel:
        def config(self, **kwargs):
            self.options = kwargs

    state = SimpleNamespace(
        pages=[{"url": url, "name": "News", "enabled": True}],
        page_status={url: {
            "time": "2026-12-02 15:00:00",
            "status": "يلزم تسجيل الدخول إلى Facebook",
            "failure_streak": 2,
            "last_success": "2026-12-02 14:00:00",
        }},
        wtree=FakeTree(),
        watch_health_var=SimpleNamespace(set=lambda value: setattr(state.watch_health_var, "value", value)),
        watch_health_label=FakeLabel(),
    )

    app.App._refresh_watch_tree(state)

    row = state.wtree.rows[url]
    assert "1 تحتاج إجراء" in state.watch_health_var.value
    assert row["values"][5] == 2
    assert row["values"][6] == "2026-12-02 14:00:00"
    assert "جدّد جلسة Facebook" in row["values"][7]
    assert row["tags"] == ("attention",)
