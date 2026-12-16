from datetime import date, time, timedelta

from daylight.models.task import Task
from daylight.services.task_service import find_schedule_conflicts

TOMORROW = date.today() + timedelta(days=1)


def t(hhmm):
    return time.fromisoformat(hhmm)


def test_overlapping_tasks_conflict(db, make_task):
    make_task("existing", TOMORROW, "10:00", "11:00")

    conflicts = find_schedule_conflicts(db, TOMORROW, t("10:30"), t("12:00"))

    assert [task.name for task in conflicts] == ["existing"]


def test_adjacent_tasks_do_not_conflict(db, make_task):
    make_task("existing", TOMORROW, "10:00", "11:00")

    assert find_schedule_conflicts(db, TOMORROW, t("11:00"), t("12:00")) == []


def test_cancelled_and_completed_tasks_do_not_block(db, make_task):
    make_task("cancelled", TOMORROW, "10:00", "11:00", status="cancelled")
    make_task("done", TOMORROW, "10:00", "11:00", status="completed")

    assert find_schedule_conflicts(db, TOMORROW, t("10:00"), t("11:00")) == []


def test_excluded_task_does_not_conflict_with_itself(db, make_task):
    task = make_task("self", TOMORROW, "10:00", "11:00")

    conflicts = find_schedule_conflicts(
        db, TOMORROW, t("10:00"), t("11:00"), exclude_task_id=task.id
    )

    assert conflicts == []
