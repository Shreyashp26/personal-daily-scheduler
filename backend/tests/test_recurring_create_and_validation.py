"""Creating recurring series, plus request validation for task names."""
from datetime import date, timedelta

from daylight.models.note import DailyPlan
from daylight.models.task import Task

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)


def recurring_body(**extra):
    body = {
        "name": "Series",
        "task_date": str(TOMORROW),
        "start_time": "09:00:00",
        "end_time": "10:00:00",
        "recurrence_frequency": "daily",
        "recurrence_count": 3,
    }
    body.update(extra)
    return body


# ---- creating a recurring series ----------------------------------------------
def test_recurring_creates_all_occurrences(client):
    response = client.post("/tasks/recurring", json=recurring_body())

    assert response.status_code == 200
    tasks = response.json()
    assert len(tasks) == 3
    assert len({t["recurrence_id"] for t in tasks}) == 1
    assert [t["recurrence_index"] for t in tasks] == [1, 2, 3]


def test_recurring_conflict_answers_409_and_saves_nothing(client, make_task, db):
    make_task("Blocker", TOMORROW + timedelta(days=1), "09:30", "10:30")

    response = client.post("/tasks/recurring", json=recurring_body())

    assert response.status_code == 409
    assert response.json()["detail"]["message"] == "Recurring task has schedule conflicts"
    assert db.query(Task).count() == 1


def test_recurring_skip_conflicts_creates_only_free_dates(client, make_task):
    make_task("Blocker", TOMORROW + timedelta(days=1), "09:30", "10:30")

    response = client.post("/tasks/recurring", json=recurring_body(skip_conflicts=True))

    assert response.status_code == 200
    assert len(response.json()) == 2
    assert [t["recurrence_index"] for t in response.json()] == [1, 3]


def test_recurring_allow_overlap_creates_everything(client, make_task):
    make_task("Blocker", TOMORROW + timedelta(days=1), "09:30", "10:30")

    response = client.post("/tasks/recurring", json=recurring_body(allow_overlap=True))

    assert len(response.json()) == 3


def test_invalid_priority_is_422(client):
    response = client.post("/tasks/", json={
        "name": "x", "task_date": str(TOMORROW),
        "start_time": "09:00:00", "end_time": "10:00:00", "priority": "urgent",
    })

    assert response.status_code == 422


# ---- validation ----------------------------------------------------------------
def test_reading_a_daily_plan_does_not_write(client, db):
    response = client.get("/daily-plan/2031-05-05")

    assert response.status_code == 200
    assert response.json()["content"] == ""
    assert db.query(DailyPlan).count() == 0, "a GET must not insert rows"


def test_empty_task_name_is_rejected(client):
    response = client.post("/tasks/", json={
        "name": "   ", "task_date": str(TOMORROW),
        "start_time": "09:00:00", "end_time": "10:00:00",
    })

    assert response.status_code == 422


def test_overlong_task_name_is_rejected(client):
    response = client.post("/tasks/", json={
        "name": "x" * 121, "task_date": str(TOMORROW),
        "start_time": "09:00:00", "end_time": "10:00:00",
    })

    assert response.status_code == 422


def test_task_name_is_trimmed(client):
    response = client.post("/tasks/", json={
        "name": "  Gym  ", "task_date": str(TOMORROW),
        "start_time": "09:00:00", "end_time": "10:00:00",
    })

    assert response.json()["name"] == "Gym"
