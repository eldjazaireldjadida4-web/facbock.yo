from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from source_diagnostics import clean_source_status_record

HISTORY_SCHEMA_VERSION = 1
HISTORY_RETENTION_DAYS = 90
FAILURE_ALERT_THRESHOLD = 3
_MAX_COUNT = 1_000_000
_CODE_RE = re.compile(r"^[a-z0-9_]{1,48}$")


def _anchor_date(value: date | datetime | None = None) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.today()


def _count(value: object) -> int:
    try:
        return max(0, min(int(value), _MAX_COUNT))
    except (TypeError, ValueError, OverflowError):
        return 0


def _retention_days(value: object) -> int:
    try:
        return max(1, min(int(value), 366))
    except (TypeError, ValueError, OverflowError):
        return HISTORY_RETENTION_DAYS


def _iso_day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _clean_last_check(value: object) -> str:
    if not isinstance(value, str):
        return ""
    value = value[:40]
    try:
        datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return value


def empty_source_health_history() -> dict:
    return {"schema_version": HISTORY_SCHEMA_VERSION, "days": {}}


def clean_source_health_history(
    payload: object,
    *,
    today: date | datetime | None = None,
    retention_days: int = HISTORY_RETENTION_DAYS,
) -> dict:
    """Normalize a bounded, privacy-preserving daily aggregate document."""
    anchor = _anchor_date(today)
    retention = _retention_days(retention_days)
    oldest = anchor - timedelta(days=retention - 1)
    raw_days = payload.get("days") if isinstance(payload, dict) else None
    if not isinstance(raw_days, dict):
        return empty_source_health_history()

    days = {}
    for raw_day, raw_record in raw_days.items():
        parsed_day = _iso_day(raw_day)
        if parsed_day is None or parsed_day < oldest or parsed_day > anchor:
            continue
        if not isinstance(raw_record, dict):
            continue
        errors = _count(raw_record.get("errors", 0))
        warnings = min(_count(raw_record.get("warnings", 0)), _MAX_COUNT - errors)
        healthy = min(
            _count(raw_record.get("healthy", 0)),
            _MAX_COUNT - errors - warnings,
        )
        checks = max(_count(raw_record.get("checks", 0)), healthy + warnings + errors)
        code = raw_record.get("last_code", "")
        if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
            code = ""
        days[parsed_day.isoformat()] = {
            "checks": min(checks, _MAX_COUNT),
            "healthy": healthy,
            "warnings": warnings,
            "errors": errors,
            "last_check": _clean_last_check(raw_record.get("last_check", "")),
            "last_code": code,
            "max_failure_streak": _count(raw_record.get("max_failure_streak", 0)),
        }
    return {"schema_version": HISTORY_SCHEMA_VERSION, "days": dict(sorted(days.items()))}


def record_source_health_check(
    history: object,
    source_record: object,
    *,
    now: date | datetime | None = None,
    retention_days: int = HISTORY_RETENTION_DAYS,
) -> dict:
    """Add one classified check to its local calendar day and trim old data."""
    anchor = _anchor_date(now)
    cleaned = clean_source_health_history(history, today=anchor, retention_days=retention_days)
    source = clean_source_status_record(source_record)
    if source is None or source["severity"] not in {"ok", "warning", "error"}:
        return cleaned

    timestamp = _clean_last_check(source.get("time", ""))
    event_day = _iso_day(timestamp[:10]) if timestamp else None
    if event_day is None or event_day > anchor:
        event_day = anchor
        timestamp = datetime.combine(anchor, datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")
    oldest = anchor - timedelta(days=_retention_days(retention_days) - 1)
    if event_day < oldest:
        return cleaned

    day_key = event_day.isoformat()
    day = cleaned["days"].setdefault(day_key, {
        "checks": 0,
        "healthy": 0,
        "warnings": 0,
        "errors": 0,
        "last_check": "",
        "last_code": "",
        "max_failure_streak": 0,
    })
    day["checks"] = min(_count(day["checks"]) + 1, _MAX_COUNT)
    bucket = "healthy" if source["severity"] == "ok" else source["severity"] + "s"
    day[bucket] = min(_count(day[bucket]) + 1, _MAX_COUNT)
    if not day["last_check"] or timestamp >= day["last_check"]:
        day["last_check"] = timestamp
        day["last_code"] = source["code"] if _CODE_RE.fullmatch(source["code"]) else "unknown_status"
    day["max_failure_streak"] = max(
        _count(day["max_failure_streak"]), _count(source.get("failure_streak", 0))
    )
    return clean_source_health_history(cleaned, today=anchor, retention_days=retention_days)


def summarize_source_health(
    history: object,
    *,
    days: int = 7,
    today: date | datetime | None = None,
) -> dict:
    """Return a chronological daily series and totals suitable for a compact UI."""
    anchor = _anchor_date(today)
    try:
        span = max(1, min(int(days), HISTORY_RETENTION_DAYS))
    except (TypeError, ValueError, OverflowError):
        span = 7
    cleaned = clean_source_health_history(history, today=anchor)
    series = []
    for offset in range(span - 1, -1, -1):
        key = (anchor - timedelta(days=offset)).isoformat()
        record = cleaned["days"].get(key, {})
        series.append({
            "date": key,
            "checks": _count(record.get("checks", 0)),
            "healthy": _count(record.get("healthy", 0)),
            "warnings": _count(record.get("warnings", 0)),
            "errors": _count(record.get("errors", 0)),
            "last_check": record.get("last_check", ""),
            "last_code": record.get("last_code", ""),
            "max_failure_streak": _count(record.get("max_failure_streak", 0)),
        })
    totals = {
        key: sum(day[key] for day in series)
        for key in ("checks", "healthy", "warnings", "errors")
    }
    totals["success_rate"] = round(100 * totals["healthy"] / totals["checks"], 1) if totals["checks"] else 0.0
    totals["days_with_checks"] = sum(day["checks"] > 0 for day in series)
    totals["last_check"] = next((day["last_check"] for day in reversed(series) if day["last_check"]), "")
    totals["days"] = series
    return totals


def should_alert_on_failure_streak(previous: object, current: object, threshold: int = FAILURE_ALERT_THRESHOLD) -> bool:
    """Alert once when a source crosses a failure threshold, not on every retry."""
    limit = max(1, _count(threshold))
    old_streak = _count(previous)
    new_streak = _count(current)
    return old_streak < limit <= new_streak and new_streak > old_streak
