from datetime import date, time, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from daylight.main import app
from daylight.database import Base, get_db


# Separate in-memory database for tests
test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


def setup_function():
    Base.metadata.create_all(bind=test_engine)


def teardown_function():
    Base.metadata.drop_all(bind=test_engine)


def test_create_task():
    response = client.post(
        "/tasks/",
        json={
            "name": "Test Task",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert response.status_code == 201

    data = response.json()
    assert data["name"] == "Test Task"
    assert data["status"] == "pending"
    assert data["planned_duration_minutes"] == 60


def test_create_task_schedule_conflict():
    task_date = str(date.today())

    first_response = client.post(
        "/tasks/",
        json={
            "name": "First Task",
            "task_date": task_date,
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/tasks/",
        json={
            "name": "Overlapping Task",
            "task_date": task_date,
            "start_time": "10:30:00",
            "end_time": "11:30:00"
        }
    )

    assert second_response.status_code == 409
    assert second_response.json()["detail"]["message"] == "Schedule conflict"


def test_task_start_and_finish():
    response = client.post(
        "/tasks/",
        json={
            "name": "Lifecycle Test",
            "task_date": str(date.today()),
            "start_time": "13:00:00",
            "end_time": "14:00:00"
        }
    )

    assert response.status_code == 201
    task_id = response.json()["id"]

    start_response = client.patch(f"/tasks/{task_id}/start")

    assert start_response.status_code == 200
    assert start_response.json()["status"] == "in_progress"
    assert start_response.json()["actual_started_at"] is not None

    finish_response = client.patch(f"/tasks/{task_id}/finish")

    assert finish_response.status_code == 200
    assert finish_response.json()["status"] == "completed"
    assert finish_response.json()["actual_finished_at"] is not None

def test_cancel_task():
    response = client.post(
        "/tasks/",
        json={
            "name": "Cancellation Test",
            "task_date": str(date.today()),
            "start_time": "15:00:00",
            "end_time": "16:00:00"
        }
    )

    assert response.status_code == 201
    task_id = response.json()["id"]

    cancel_response = client.patch(f"/tasks/{task_id}/cancel")

    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "cancelled"


def test_daily_summary():
    task_date = str(date.today())

    response = client.post(
        "/tasks/",
        json={
            "name": "Summary Test Task",
            "task_date": task_date,
            "start_time": "17:00:00",
            "end_time": "18:00:00"
        }
    )

    assert response.status_code == 201

    summary_response = client.get(
        f"/tasks/summary/{task_date}"
    )

    assert summary_response.status_code == 200

    summary = summary_response.json()
    assert summary["task_date"] == task_date
    assert summary["total_tasks"] == 1
    assert summary["pending_tasks"] == 1
    assert summary["completion_percentage"] == 0



def test_weekly_summary():
    today = date.today()
    start_date = today - timedelta(days=today.weekday())
    end_date = start_date + timedelta(days=6)

    task_date = max(today, start_date)

    response = client.post(
        "/tasks/",
        json={
            "name": "Weekly Summary Test",
            "task_date": str(task_date),
            "start_time": "09:00:00",
            "end_time": "10:00:00"
        }
    )

    assert response.status_code == 201

    summary_response = client.get(
        f"/tasks/weekly-summary/{task_date}"
    )

    assert summary_response.status_code == 200

    summary = summary_response.json()
    assert summary["start_date"] == str(start_date)
    assert summary["end_date"] == str(end_date)
    assert summary["total_tasks"] == 1
    assert summary["pending_tasks"] == 1

def test_create_task_with_past_date():
    past_date = date.today() - timedelta(days=1)

    response = client.post(
        "/tasks/",
        json={
            "name": "Past Date Task",
            "task_date": str(past_date),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "You cannot schedule tasks in the past."


def test_cannot_start_future_task():
    future_date = date.today() + timedelta(days=1)

    create_response = client.post(
        "/tasks/",
        json={
            "name": "Future Task",
            "task_date": str(future_date),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert create_response.status_code == 201
    task_id = create_response.json()["id"]

    start_response = client.patch(f"/tasks/{task_id}/start")

    assert start_response.status_code == 400
    assert start_response.json()["detail"] == "You cannot start a task scheduled for a future date"

def test_update_task():
    create_response = client.post(
        "/tasks/",
        json={
            "name": "Original Task",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert create_response.status_code == 201
    task_id = create_response.json()["id"]

    update_response = client.put(
        f"/tasks/{task_id}",
        json={
            "name": "Updated Task",
            "task_date": str(date.today()),
            "start_time": "11:00:00",
            "end_time": "12:00:00"
        }
    )

    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Updated Task"
    assert update_response.json()["start_time"] == "11:00:00"
    assert update_response.json()["end_time"] == "12:00:00"


def test_delete_task():
    create_response = client.post(
        "/tasks/",
        json={
            "name": "Task to Delete",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    assert create_response.status_code == 201
    task_id = create_response.json()["id"]

    delete_response = client.delete(f"/tasks/{task_id}")
    assert delete_response.status_code == 200

    get_response = client.get(f"/tasks/{task_id}")
    assert get_response.status_code == 404


def test_get_all_tasks():
    response = client.get("/tasks/")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_get_task_by_id():
    create_response = client.post(
        "/tasks/",
        json={
            "name": "Task to Retrieve",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    task_id = create_response.json()["id"]

    response = client.get(f"/tasks/{task_id}")

    assert response.status_code == 200
    assert response.json()["name"] == "Task to Retrieve"


def test_get_tasks_by_date():
    today = str(date.today())

    client.post(
        "/tasks/",
        json={
            "name": "Today's Task",
            "task_date": today,
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    response = client.get(f"/tasks/date/{today}")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["task_date"] == today


def test_get_tasks_by_status():
    client.post(
        "/tasks/",
        json={
            "name": "Pending Task",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    response = client.get("/tasks/status/pending")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["status"] == "pending"


def test_create_task_with_invalid_time_range():
    response = client.post(
        "/tasks/",
        json={
            "name": "Invalid Time Task",
            "task_date": str(date.today()),
            "start_time": "11:00:00",
            "end_time": "10:00:00"
        }
    )

    assert response.status_code == 422


def test_cannot_finish_pending_task():
    create_response = client.post(
        "/tasks/",
        json={
            "name": "Pending Task",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    task_id = create_response.json()["id"]

    response = client.patch(f"/tasks/{task_id}/finish")

    assert response.status_code == 400


def test_cannot_start_task_twice():
    create_response = client.post(
        "/tasks/",
        json={
            "name": "Task to Start",
            "task_date": str(date.today()),
            "start_time": "10:00:00",
            "end_time": "11:00:00"
        }
    )

    task_id = create_response.json()["id"]

    first_response = client.patch(f"/tasks/{task_id}/start")
    assert first_response.status_code == 200

    second_response = client.patch(f"/tasks/{task_id}/start")
    assert second_response.status_code == 400


def test_get_nonexistent_task():
    response = client.get("/tasks/99999")

    assert response.status_code == 404