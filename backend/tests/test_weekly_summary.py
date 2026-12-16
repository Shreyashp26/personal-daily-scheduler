from datetime import date, timedelta

from daylight.services.task_service import get_weekly_summary


def test_weekly_summary_starts_on_monday(db):
    summary = get_weekly_summary(db, date(2026, 10, 29))  # a Thursday

    assert summary.start_date == date(2026, 10, 26)
    assert summary.end_date == date(2026, 11, 1)


def test_weekly_summary_excludes_cancelled_from_planned_minutes(db, make_task):
    monday = date(2026, 10, 26)
    make_task("a", monday, "09:00", "10:00")
    make_task("b", monday + timedelta(days=1), "09:00", "11:00", status="cancelled")

    summary = get_weekly_summary(db, monday)

    assert summary.total_planned_duration_minutes == 60
    assert summary.cancelled_tasks == 1
