from datetime import date, datetime

import pytest

from daylight.models.task import Task

DAY = date(2030, 1, 1)


class _Poll:
    def __init__(self, response):
        assert response.status_code == 200, response.text
        self._response = response

    def json(self):
        return self._response.json()

    @property
    def status_code(self):
        return self._response.status_code


def poll(client, when):
    return _Poll(client.post("/reminders/poll", params={"now": when}))


@pytest.fixture
def gym(make_task):
    """Starts 09:00, reminder 15 minutes before -> due from 08:45."""
    return make_task("Gym", DAY, "09:00", "10:00", reminder_minutes=15)


def test_task_model_has_reminder_sent_at_column():
    assert hasattr(Task, "reminder_sent_at"), (
        "Add `reminder_sent_at = Column(DateTime, nullable=True)` to the Task "
        "model (and register it in database.py -> EXTRA_COLUMNS)."
    )


def test_nothing_due_before_the_window(client, gym):
    assert poll(client, "2030-01-01T08:44:00").json() == []


def test_due_exactly_at_reminder_time(client, gym):
    response = poll(client, "2030-01-01T08:45:00")

    assert response.status_code == 200
    reminders = response.json()
    assert len(reminders) == 1
    assert reminders[0]["task_id"] == gym.id
    assert reminders[0]["task_name"] == "Gym"
    assert reminders[0]["reminder_minutes"] == 15
    assert reminders[0]["minutes_until_start"] == 15
    assert reminders[0]["message"] == "Gym starts in 15 minutes."


def test_due_inside_the_window_reports_minutes_left(client, gym):
    reminders = poll(client, "2030-01-01T08:50:00").json()

    assert reminders[0]["minutes_until_start"] == 10
    assert reminders[0]["message"] == "Gym starts in 10 minutes."


def test_each_reminder_is_returned_only_once(client, gym):
    assert len(poll(client, "2030-01-01T08:50:00").json()) == 1
    assert poll(client, "2030-01-01T08:51:00").json() == []


def test_reminder_is_not_sent_once_the_task_has_started(client, gym):
    assert poll(client, "2030-01-01T09:00:00").json() == []
    assert poll(client, "2030-01-01T09:30:00").json() == []


def test_only_pending_tasks_with_a_reminder(client, make_task):
    make_task("no reminder", DAY, "09:00", "10:00")
    make_task("started", DAY, "09:00", "10:00", status="in_progress", reminder_minutes=15)
    make_task("cancelled", DAY, "09:00", "10:00", status="cancelled", reminder_minutes=15)
    make_task("done", DAY, "09:00", "10:00", status="completed", reminder_minutes=15)

    assert poll(client, "2030-01-01T08:50:00").json() == []


def test_two_tasks_due_together(client, make_task):
    make_task("A", DAY, "09:00", "10:00", reminder_minutes=15)
    make_task("B", DAY, "09:05", "10:00", reminder_minutes=10)

    reminders = poll(client, "2030-01-01T08:55:00").json()

    assert sorted(r["task_name"] for r in reminders) == ["A", "B"]


def test_reminder_works_across_midnight(client, make_task):
    make_task("Early", date(2030, 1, 2), "00:10", "01:00", reminder_minutes=30)

    reminders = poll(client, "2030-01-01T23:50:00").json()

    assert [r["task_name"] for r in reminders] == ["Early"]


def test_sent_time_is_stored(client, db, gym):
    poll(client, "2030-01-01T08:50:00")
    db.refresh(gym)

    assert gym.reminder_sent_at == datetime(2030, 1, 1, 8, 50)


def test_editing_the_task_makes_the_reminder_fire_again(client, gym):
    poll(client, "2030-01-01T08:50:00")

    update = client.put(
        f"/tasks/{gym.id}",
        json={
            "name": "Gym",
            "task_date": "2030-01-01",
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "reminder_minutes": 15,
        },
    )

    assert update.status_code == 200
    assert len(poll(client, "2030-01-01T17:50:00").json()) == 1
