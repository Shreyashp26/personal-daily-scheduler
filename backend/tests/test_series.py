"""Editing and cancelling the upcoming tasks of a recurring series."""
import asyncio
from datetime import date, timedelta

import pytest
from mcp.client.client import Client

import daylight.mcp_server as server
from daylight.models.task import Task

TOMORROW = date.today() + timedelta(days=1)


@pytest.fixture
def series(client):
    """5 daily tasks starting tomorrow, 09:00-10:00. Returns (recurrence_id, tasks)."""
    r = client.post("/tasks/recurring", json={
        "name": "Study", "task_date": str(TOMORROW), "start_time": "09:00",
        "end_time": "10:00", "recurrence_frequency": "daily", "recurrence_count": 5,
    })
    assert r.status_code == 200 or r.status_code == 201, r.text
    tasks = r.json()
    return tasks[0]["recurrence_id"], tasks


def all_tasks(db):
    return db.query(Task).order_by(Task.task_date).all()


def test_edit_changes_only_sent_fields_on_upcoming_pending(client, db, series):
    rid, tasks = series
    # the first one is done, so it must stay as it was
    done = db.get(Task, tasks[0]["id"])
    done.status = "completed"
    db.commit()

    r = client.patch(f"/tasks/series/{rid}", json={"name": "Deep study", "priority": "high"})
    assert r.status_code == 200, r.text
    assert len(r.json()) == 4

    db.expire_all()
    rows = all_tasks(db)
    assert rows[0].name == "Study" and rows[0].priority == "medium"
    assert all(t.name == "Deep study" and t.priority == "high" for t in rows[1:])
    assert all(t.start_time.hour == 9 for t in rows)


def test_from_date_means_this_and_the_following(client, db, series):
    rid, tasks = series
    third = tasks[2]["task_date"]
    r = client.patch(f"/tasks/series/{rid}", params={"from_date": third}, json={"name": "Later"})
    assert r.status_code == 200 and len(r.json()) == 3
    db.expire_all()
    assert [t.name for t in all_tasks(db)] == ["Study", "Study", "Later", "Later", "Later"]


def test_time_change_checks_every_occurrence_and_is_all_or_nothing(client, db, series, make_task):
    rid, tasks = series
    make_task(name="Dentist", task_date=date.fromisoformat(tasks[3]["task_date"]),
              start="10:30", end="11:30")

    r = client.patch(f"/tasks/series/{rid}", json={"start_time": "10:00", "end_time": "11:00"})
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert [c["task_date"] for c in detail["conflict_dates"]] == [tasks[3]["task_date"]]
    db.expire_all()
    assert all(t.start_time.hour == 9 for t in db.query(Task).filter(Task.recurrence_id == rid))

    ok = client.patch(f"/tasks/series/{rid}",
                      json={"start_time": "10:00", "end_time": "11:00", "allow_overlap": True})
    assert ok.status_code == 200 and len(ok.json()) == 5


def test_edit_validation(client, series):
    rid, _ = series
    assert client.patch(f"/tasks/series/{rid}", json={}).status_code == 422
    assert client.patch(f"/tasks/series/{rid}", json={"name": None}).status_code == 422
    assert client.patch(f"/tasks/series/{rid}", json={"reminder_minutes": 7}).status_code == 422
    bad = client.patch(f"/tasks/series/{rid}", json={"end_time": "08:00"})
    assert bad.status_code == 400 and "End time" in bad.text
    assert client.patch("/tasks/series/nope", json={"name": "x"}).status_code == 404


def test_edit_can_clear_notes(client, db, series):
    rid, _ = series
    client.patch(f"/tasks/series/{rid}", json={"notes": "bring book"})
    client.patch(f"/tasks/series/{rid}", json={"notes": None})
    db.expire_all()
    assert all(t.notes is None for t in all_tasks(db))


def test_edit_with_nothing_upcoming_is_an_error(client, series):
    rid, tasks = series
    far = str(date.fromisoformat(tasks[-1]["task_date"]) + timedelta(days=1))
    r = client.patch(f"/tasks/series/{rid}", params={"from_date": far}, json={"name": "x"})
    assert r.status_code == 400 and "No pending tasks" in r.text


def test_cancel_keeps_history_and_deletes_nothing(client, db, series):
    rid, tasks = series
    done = db.get(Task, tasks[0]["id"])
    done.status = "completed"
    db.commit()

    r = client.post(f"/tasks/series/{rid}/cancel")
    assert r.status_code == 200
    assert r.json()["cancelled_count"] == 4 and r.json()["kept_count"] == 1

    db.expire_all()
    rows = all_tasks(db)
    assert len(rows) == 5
    assert [t.status for t in rows] == ["completed"] + ["cancelled"] * 4


def test_cancel_from_date_and_unknown_series(client, db, series):
    rid, tasks = series
    r = client.post(f"/tasks/series/{rid}/cancel", params={"from_date": tasks[3]["task_date"]})
    assert r.json()["cancelled_count"] == 2
    db.expire_all()
    assert [t.status for t in all_tasks(db)] == ["pending"] * 3 + ["cancelled"] * 2
    assert client.post("/tasks/series/nope/cancel").status_code == 404


def test_cancelled_series_frees_the_time(client, series):
    rid, tasks = series
    client.post(f"/tasks/series/{rid}/cancel")
    r = client.post("/tasks/", json={
        "name": "Other", "task_date": tasks[0]["task_date"],
        "start_time": "09:00", "end_time": "10:00"})
    assert r.status_code == 201


# ---- MCP ---------------------------------------------------------------------
@pytest.fixture
def mcp_db(session_factory, monkeypatch):
    monkeypatch.setattr(server, "SessionLocal", session_factory)


def mcall(tool, args):
    async def run():
        async with Client(server.mcp) as c:
            return await c.call_tool(tool, args)
    return asyncio.run(run())


def test_mcp_update_series_and_no_cancel_tool(mcp_db, series):
    rid, _ = series
    r = mcall("update_recurring_series", {"recurrence_id": rid, "name": "Renamed"})
    assert not r.is_error and r.structured_content["count"] == 5

    bad = mcall("update_recurring_series", {"recurrence_id": "nope", "name": "x"})
    assert bad.is_error and "not found" in bad.content[0].text

    empty = mcall("update_recurring_series", {"recurrence_id": rid})
    assert empty.is_error and "at least one field" in empty.content[0].text.lower()

    async def names():
        async with Client(server.mcp) as c:
            return {t.name for t in (await c.list_tools()).tools}
    assert not [n for n in asyncio.run(names()) if "cancel_recurring" in n or "series" in n and "cancel" in n]


def test_mcp_reports_clash_dates_without_changing_anything(mcp_db, series, make_task, db):
    rid, tasks = series
    make_task(name="Dentist", task_date=date.fromisoformat(tasks[1]["task_date"]),
              start="10:30", end="11:30")
    r = mcall("update_recurring_series",
              {"recurrence_id": rid, "start_time": "10:00", "end_time": "11:00"})
    assert not r.is_error and r.structured_content["updated"] is False
    assert r.structured_content["conflict_dates"]
