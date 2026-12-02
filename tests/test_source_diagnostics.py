from source_diagnostics import (
    advance_source_status_record,
    clean_source_status_record,
    diagnose_source_status,
    source_health_counts,
)


def test_source_status_classifications_provide_actionable_steps():
    cases = [
        ("تعذر تشغيل المتصفح: selenium.webdriver.chrome.webdriver", "browser_unavailable", "error"),
        ("يلزم تسجيل الدخول إلى Facebook", "facebook_login_required", "error"),
        ("تعذر الاتصال بفيسبوك", "network_unavailable", "error"),
        ("لم تُرجع الصفحة روابط فيديو", "empty_source_result", "warning"),
        ("لا توجد روابط جديدة", "no_new_items", "ok"),
        ("تم الفحص؛ 3 روابط", "healthy", "ok"),
    ]

    for status, expected_code, expected_severity in cases:
        result = diagnose_source_status(status)
        assert result["code"] == expected_code
        assert result["severity"] == expected_severity
        assert result["action"]


def test_status_is_redacted_before_being_saved():
    record = clean_source_status_record({
        "time": "2026-12-02 15:00:00",
        "status": "خطأ: token=private-value",
        "found": 2,
        "new": 0,
    })

    assert record["code"] == "scrape_error"
    assert "private-value" not in record["status"]
    assert "[REDACTED]" in record["status"]


def test_old_error_record_migrates_to_diagnostic_fields():
    record = clean_source_status_record({
        "time": "2026-12-02 15:00:00",
        "found": 0,
        "new": 0,
        "status": "يلزم تسجيل الدخول إلى Facebook",
    })

    assert record["code"] == "facebook_login_required"
    assert record["severity"] == "error"
    assert record["failure_streak"] == 1
    assert "جلسة Facebook" in record["action"]
    assert record["last_success"] == ""


def test_failure_streak_increments_and_retains_last_success():
    success = advance_source_status_record({
        "time": "2026-12-02 14:00:00",
        "status": "تم الفحص",
    })
    first_failure = advance_source_status_record({
        "time": "2026-12-02 15:00:00",
        "status": "تعذر الاتصال بفيسبوك",
    }, success)
    second_failure = advance_source_status_record({
        "time": "2026-12-02 16:00:00",
        "status": "تعذر الاتصال بفيسبوك",
    }, first_failure)
    recovered = advance_source_status_record({
        "time": "2026-12-02 17:00:00",
        "status": "تم الفحص؛ 2 روابط",
    }, second_failure)

    assert success["failure_streak"] == 0
    assert success["last_success"] == "2026-12-02 14:00:00"
    assert first_failure["failure_streak"] == 1
    assert second_failure["failure_streak"] == 2
    assert second_failure["last_success"] == success["last_success"]
    assert recovered["failure_streak"] == 0
    assert recovered["last_success"] == "2026-12-02 17:00:00"


def test_health_counts_skip_disabled_sources_and_mark_unchecked_sources_waiting():
    pages = [
        {"url": "healthy", "enabled": True},
        {"url": "failed", "enabled": True},
        {"url": "new", "enabled": True},
        {"url": "disabled", "enabled": False},
    ]
    statuses = {
        "healthy": {"status": "تم الفحص"},
        "failed": {"status": "يلزم تسجيل الدخول إلى Facebook"},
        "disabled": {"status": "تم الفحص"},
    }

    assert source_health_counts(pages, statuses) == {
        "healthy": 1,
        "needs_action": 1,
        "waiting": 1,
    }
