from datetime import date, timedelta
import json
from types import SimpleNamespace

import fb_youtube_uploader_v49_pro as app
from source_health_history import (
    FAILURE_ALERT_THRESHOLD,
    clean_source_health_history,
    empty_source_health_history,
    record_source_health_check,
    should_alert_on_failure_streak,
    summarize_source_health,
)

TODAY = date(2026, 12, 2)


def _record(status, timestamp="2026-12-02 15:00:00", **extra):
    return {"time": timestamp, "status": status, **extra}


def test_daily_health_aggregate_counts_outcomes_without_source_details():
    history = empty_source_health_history()
    history = record_source_health_check(history, _record("تم الفحص"), now=TODAY)
    history = record_source_health_check(
        history,
        _record("لم تُرجع الصفحة روابط فيديو: https://www.facebook.com/private/reels/"),
        now=TODAY,
    )
    history = record_source_health_check(
        history,
        _record("يلزم تسجيل الدخول إلى Facebook token=abc123SECRET"),
        now=TODAY,
    )

    summary = summarize_source_health(history, days=7, today=TODAY)
    assert summary["checks"] == 3
    assert summary["healthy"] == 1
    assert summary["warnings"] == 1
    assert summary["errors"] == 1
    assert summary["success_rate"] == 33.3
    assert summary["days_with_checks"] == 1
    assert summary["days"][-1]["date"] == TODAY.isoformat()
    stored = json.dumps(history, ensure_ascii=False)
    # الأسرار هنا في نص الحالة نفسه (حقل يُقرأ للتصنيف) لا في مفاتيح
    # إضافية يتجاهلها التسجيل؛ فالغياب يثبت فعلاً أنها لا تُحفظ.
    assert "abc123SECRET" not in stored
    assert "facebook.com/private" not in stored
    assert "لم تُرجع الصفحة" not in stored


def test_history_trims_old_future_and_malformed_days():
    oldest_kept = TODAY - timedelta(days=89)
    too_old = TODAY - timedelta(days=90)
    future = TODAY + timedelta(days=1)
    history = clean_source_health_history({
        "days": {
            oldest_kept.isoformat(): {"checks": 1, "healthy": 1},
            too_old.isoformat(): {"checks": 8, "errors": 8},
            future.isoformat(): {"checks": 9, "errors": 9},
            "not-a-date": {"checks": 10},
            TODAY.isoformat(): {
                "checks": 3,
                "healthy": 3,
                "errors": 1_000_000,
                "raw_url": "secret",
            },
        }
    }, today=TODAY)

    assert set(history["days"]) == {oldest_kept.isoformat(), TODAY.isoformat()}
    # Malformed counts are reconciled without allowing categories to exceed a day's cap.
    assert history["days"][TODAY.isoformat()]["checks"] == 1_000_000
    assert "raw_url" not in history["days"][TODAY.isoformat()]


def test_history_retention_argument_is_safely_bounded():
    history = record_source_health_check(
        empty_source_health_history(),
        _record("تم الفحص", timestamp="2026-11-28 10:00:00"),
        now=TODAY,
        retention_days="invalid",
    )

    assert "2026-11-28" in history["days"]


def test_failure_alert_only_fires_on_threshold_crossing():
    assert FAILURE_ALERT_THRESHOLD == 3
    assert not should_alert_on_failure_streak(0, 1)
    assert not should_alert_on_failure_streak(2, 2)
    assert should_alert_on_failure_streak(2, 3)
    assert not should_alert_on_failure_streak(3, 4)
    assert should_alert_on_failure_streak(0, 4)


def test_history_round_trip_uses_atomic_app_storage(tmp_path):
    path = tmp_path / "source_health_history.json"
    history = record_source_health_check(
        empty_source_health_history(), _record("لا توجد روابط جديدة"), now=date.today()
    )

    app.save_source_health_history(history, path)

    assert app.load_source_health_history(path) == history


def test_watch_trend_label_and_canvas_show_recent_health():
    # نافذة «آخر 7 أيام» في _refresh_source_health_trend مرتكزة على تاريخ
    # اليوم الحقيقي، فالفحص يُسجَّل بتاريخ اليوم لا بتاريخ ثابت، وإلا سقط
    # خارج النافذة بعد أسبوع (كما حدث في 2026-12-09 مع تاريخ 2026-12-02).
    # يوم الحدث يُشتق من طابع `time` في السجل لا من `now`، فيجب أن يحمل
    # الطابع نفسه تاريخ اليوم أيضاً.
    today = date.today()
    history = record_source_health_check(
        empty_source_health_history(),
        _record("تم الفحص", timestamp=today.strftime("%Y-%m-%d 15:00:00")),
        now=today,
    )

    class FakeCanvas:
        def __init__(self):
            self.items = []

        def delete(self, _tag):
            self.items.clear()

        def winfo_width(self):
            return 230

        def winfo_height(self):
            return 54

        def create_rectangle(self, *args, **kwargs):
            self.items.append(("rectangle", args, kwargs))

        def create_text(self, *args, **kwargs):
            self.items.append(("text", args, kwargs))

        def create_line(self, *args, **kwargs):
            self.items.append(("line", args, kwargs))

    state = SimpleNamespace(
        source_health_history=history,
        source_health_history_var=SimpleNamespace(set=lambda value: setattr(state.source_health_history_var, "value", value)),
        source_health_history_canvas=FakeCanvas(),
    )
    state._draw_source_health_history = lambda summary: app.App._draw_source_health_history(state, summary)

    app.App._refresh_source_health_trend(state)

    assert "1 فحصاً" in state.source_health_history_var.value
    assert "100.0% نجاح" in state.source_health_history_var.value
    assert any(item[0] == "rectangle" for item in state.source_health_history_canvas.items)


def test_page_status_event_persists_history_and_alerts_once_at_threshold(monkeypatch):
    url = "https://www.facebook.com/news/reels/"
    alerts = []
    saved_history = []
    monkeypatch.setattr(app, "save_page_status", lambda _records: None)
    monkeypatch.setattr(app, "save_source_health_history", lambda history: saved_history.append(history))
    state = SimpleNamespace(
        page_status={url: _record("يلزم تسجيل الدخول إلى Facebook", failure_streak=2)},
        source_health_history=empty_source_health_history(),
        pages=[{"url": url, "name": "News"}],
        _log=alerts.append,
        _refresh_watch_tree=lambda: None,
        _refresh_source_health_trend=lambda: None,
    )

    for minute in ("10", "20"):
        app.App._handle_ui_event(state, "page_status", {
            "url": url,
            "time": f"2026-12-02 15:{minute}:00",
            "found": 0,
            "new": 0,
            "status": "تعذر الاتصال بفيسبوك",
        })

    assert len(alerts) == 1
    assert "News تعثّر 3 مرات متتالية" in alerts[0]
    assert state.page_status[url]["failure_streak"] == 4
    assert len(saved_history) == 2
    assert summarize_source_health(state.source_health_history, days=7, today=TODAY)["errors"] == 2
