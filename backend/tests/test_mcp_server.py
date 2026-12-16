"""The MCP tools, exercised through a real in-memory MCP client."""
import asyncio
from datetime import date, timedelta

import pytest
from mcp.client.client import Client

import daylight.mcp_server as server
from daylight import database
from daylight.models.task import Task

TOMORROW = date.today() + timedelta(days=1)
YESTERDAY = date.today() - timedelta(days=1)


@pytest.fixture(autouse=True)
def use_test_database(session_factory, monkeypatch):
    monkeypatch.setattr(server, "SessionLocal", session_factory)


def call(tool, arguments=None):
    async def run():
        async with Client(server.mcp) as client:
            return await client.call_tool(tool, arguments or {})

    return asyncio.run(run())


def ok(tool, arguments=None):
    result = call(tool, arguments)
    assert not result.is_error, result.content[0].text
    return result.structured_content


def failed(tool, arguments=None) -> str:
    result = call(tool, arguments)
    assert result.is_error, "expected the tool to fail"
    return result.content[0].text


def new_task(name="Gym", start="07:00", end="08:00", on_date=TOMORROW, **extra):
    return ok("add_task", {
        "name": name, "on_date": str(on_date),
        "start_time": start, "end_time": end, **extra,
    })


# ---- the tool list ----------------------------------------------------------
def test_expected_tools_are_listed_and_nothing_can_delete():
    async def run():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in asyncio.run(run())}

    assert {"add_task", "list_tasks", "find_free_slots", "get_week", "get_weekly_review",
            "create_recurring_tasks", "search_notes"} <= set(tools)
    assert not [name for name in tools if "delete" in name or "remove" in name]
    assert all(tool.description for tool in tools.values())


def test_every_tool_declares_whether_it_writes():
    async def run():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    for tool in asyncio.run(run()):
        assert tool.annotations is not None, tool.name
        assert tool.annotations.destructive_hint is not True, tool.name

    by_name = {t.name: t for t in asyncio.run(run())}
    assert by_name["list_tasks"].annotations.read_only_hint is True
    assert by_name["add_task"].annotations.read_only_hint is False


# ---- add_task -----------------------------------------------------------------
def test_add_task_creates_a_task():
    result = new_task()

    assert result["created"] is True
    assert result["task"]["name"] == "Gym"
    assert result["task"]["planned_duration_minutes"] == 60


def test_add_task_refuses_a_clash_and_saves_nothing(db):
    new_task("First", "10:00", "11:00")

    result = new_task("Second", "10:30", "11:30")

    assert result["created"] is False
    assert result["reason"] == "schedule_conflict"
    assert result["conflicts"][0]["task_name"] == "First"
    assert db.query(Task).count() == 1


def test_add_task_allow_overlap(db):
    new_task("First", "10:00", "11:00")

    result = new_task("Second", "10:30", "11:30", allow_overlap=True)

    assert result["created"] is True
    assert db.query(Task).count() == 2


def test_add_task_in_the_past_explains_why():
    message = failed("add_task", {
        "name": "x", "on_date": str(YESTERDAY),
        "start_time": "09:00", "end_time": "10:00",
    })

    assert "past" in message


def test_add_task_end_before_start_explains_why():
    message = failed("add_task", {
        "name": "x", "on_date": str(TOMORROW),
        "start_time": "10:00", "end_time": "09:00",
    })

    assert "End time must be later" in message


def test_add_task_blank_name_is_rejected():
    message = failed("add_task", {
        "name": "   ", "on_date": str(TOMORROW),
        "start_time": "09:00", "end_time": "10:00",
    })

    assert "name" in message


def test_add_task_rejects_a_bad_priority():
    failed("add_task", {
        "name": "x", "on_date": str(TOMORROW), "priority": "urgent",
        "start_time": "09:00", "end_time": "10:00",
    })


# ---- update and lifecycle -----------------------------------------------------
def test_update_task_changes_only_the_given_fields():
    task_id = new_task("Gym", "07:00", "08:00", priority="high")["task"]["id"]

    result = ok("update_task", {"task_id": task_id, "notes": "bring towel"})

    assert result["updated"] is True
    assert result["task"]["notes"] == "bring towel"
    assert result["task"]["name"] == "Gym"
    assert result["task"]["priority"] == "high"
    assert result["task"]["start_time"] == "07:00:00"


def test_update_into_a_clash_is_reported_not_saved():
    new_task("A", "10:00", "11:00")
    task_id = new_task("B", "13:00", "14:00")["task"]["id"]

    result = ok("update_task", {"task_id": task_id, "start_time": "10:30", "end_time": "11:30"})

    assert result["updated"] is False
    assert result["conflicts"][0]["task_name"] == "A"
    assert ok("get_task", {"task_id": task_id})["start_time"] == "13:00:00"


def test_unknown_task_id_gives_a_helpful_message():
    assert "No task with id 999" in failed("get_task", {"task_id": 999})
    assert "No task with id 999" in failed("cancel_task", {"task_id": 999})


def test_start_finish_cancel_rules(make_task):
    today_task = make_task("today", date.today(), "09:00", "10:00")

    assert ok("start_task", {"task_id": today_task.id})["status"] == "in_progress"
    assert ok("finish_task", {"task_id": today_task.id})["status"] == "completed"
    assert "Only pending or in-progress" in failed("cancel_task", {"task_id": today_task.id})


def test_cannot_start_a_future_task():
    task_id = new_task()["task"]["id"]

    assert "future date" in failed("start_task", {"task_id": task_id})


def test_cancelled_task_frees_its_slot():
    task_id = new_task("A", "10:00", "11:00")["task"]["id"]
    ok("cancel_task", {"task_id": task_id})

    assert new_task("B", "10:00", "11:00")["created"] is True


# ---- reading -------------------------------------------------------------------
def test_list_tasks_filters():
    new_task("Write report", "09:00", "10:00", priority="high")
    new_task("Gym", "18:00", "19:00")

    result = ok("list_tasks", {"text": "report"})["result"]

    assert [t["name"] for t in result] == ["Write report"]
    assert ok("list_tasks", {"priority": "low"})["result"] == []


def test_list_tasks_bad_filter_is_a_clear_error():
    failed("list_tasks", {"status": "nonsense"})


def test_find_free_slots_sees_the_new_task():
    new_task("Meeting", "09:00", "10:00")

    slots = ok("find_free_slots", {"on_date": str(TOMORROW), "duration_minutes": 60})["result"]

    assert slots[0] == {"start_time": "08:00", "end_time": "09:00", "minutes": 60}
    assert slots[1]["start_time"] == "10:00"


def test_get_week_and_month_shapes():
    new_task()

    week = ok("get_week", {"any_date_in_week": str(TOMORROW)})
    month = ok("get_month", {"year": TOMORROW.year, "month": TOMORROW.month})

    assert len(week["days"]) == 7
    assert sum(day["task_count"] for day in week["days"]) == 1
    assert len(month["days"]) == 42
    assert "month" in failed("get_month", {"year": 2026, "month": 13})


def test_get_stats_counts_tasks():
    new_task()

    assert ok("get_stats")["total_tasks"] == 1


def test_weekly_review_tool(make_task):
    make_task("Done", date(2024, 1, 8), "09:00", "10:00", status="completed")
    make_task("Missed", date(2024, 1, 9), "09:00", "10:00")

    review = ok("get_weekly_review", {"any_date_in_week": "2024-01-10"})

    assert review["start_date"] == "2024-01-08"
    assert review["completion_percentage"] == 50.0
    assert [t["name"] for t in review["slipped_tasks"]] == ["Missed"]
    assert any("slipped" in line for line in review["insights"])


# ---- recurring -----------------------------------------------------------------
def recurring(**extra):
    return {
        "name": "Standup", "first_date": str(TOMORROW),
        "start_time": "09:00", "end_time": "09:15",
        "frequency": "daily", "count": 3, **extra,
    }


def test_recurring_preview_then_create():
    preview = ok("preview_recurring_tasks", recurring())
    assert preview["total"] == 3 and preview["conflict_count"] == 0

    created = ok("create_recurring_tasks", recurring())
    assert created["created"] is True and created["count"] == 3


def test_recurring_on_conflict_ask_skip_overlap(db):
    new_task("Blocker", "09:00", "10:00", on_date=TOMORROW + timedelta(days=1))

    asked = ok("create_recurring_tasks", recurring())
    assert asked["created"] is False
    assert db.query(Task).count() == 1

    skipped = ok("create_recurring_tasks", recurring(on_conflict="skip"))
    assert skipped["count"] == 2

    overlapped = ok("create_recurring_tasks", recurring(on_conflict="overlap"))
    assert overlapped["count"] == 3


def test_recurring_too_many_occurrences_is_rejected():
    assert "count" in failed("create_recurring_tasks", recurring(count=100000))


# ---- notes and reminders ----------------------------------------------------------
def test_add_and_search_notes():
    ok("add_note", {"title": "Ideas", "content": "learn MCP", "pinned": True})
    ok("add_note", {"title": "Groceries", "content": "milk"})

    found = ok("search_notes", {"text": "mcp"})["result"]

    assert [n["title"] for n in found] == ["Ideas"]
    assert len(ok("search_notes")["result"]) == 2


def test_reminder_is_returned_once(make_task):
    make_task("Gym", date(2030, 1, 1), "09:00", "10:00", reminder_minutes=15)

    first = ok("get_due_reminders", {"now": "2030-01-01T08:50:00"})["result"]
    second = ok("get_due_reminders", {"now": "2030-01-01T08:51:00"})["result"]

    assert [r["message"] for r in first] == ["Gym starts in 10 minutes."]
    assert second == []


# ---- choosing the database file --------------------------------------------------
def test_use_database_creates_the_file_and_tables(tmp_path):
    original_engine = database.engine
    original_bind = database.SessionLocal.kw["bind"]
    target = tmp_path / "nested" / "planner.db"

    try:
        database.use_database(target)

        assert target.exists()
        with database.SessionLocal() as session:
            assert session.query(Task).count() == 0
    finally:
        database.engine = original_engine
        database.SessionLocal.configure(bind=original_bind)
