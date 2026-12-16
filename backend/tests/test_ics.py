"""Calendar import/export (.ics) and the plan_my_day prompt."""
import asyncio
from datetime import date, timedelta

import pytest
from mcp.client.client import Client

import daylight.mcp_server as server
from daylight.models.task import Task
from daylight.repositories import task_repository
from daylight.services import ics_service

TOMORROW = date.today() + timedelta(days=1)
YESTERDAY = date.today() - timedelta(days=1)


def ics(*events: str) -> str:
    body = "\r\n".join(events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}\r\nEND:VCALENDAR\r\n"


def event(summary="Dentist", start="09:00", end="10:00", day=TOMORROW, extra=""):
    d = day.strftime("%Y%m%d")
    s, e = start.replace(":", ""), end.replace(":", "")
    return (
        f"BEGIN:VEVENT\r\nSUMMARY:{summary}\r\n"
        f"DTSTART:{d}T{s}00\r\nDTEND:{d}T{e}00\r\n{extra}END:VEVENT"
    )


def names(db):
    return sorted(t.name for t in db.query(Task).all())


# ---- export -----------------------------------------------------------------
def test_export_has_stable_uid_and_floating_times(db, make_task):
    task = make_task(name="Gym", task_date=TOMORROW, start="07:00", end="08:00")
    text = ics_service.export_ics([task])
    assert text.startswith("BEGIN:VCALENDAR\r\n")
    assert f"UID:daylight-task-{task.id}@daylight-scheduler" in text
    assert f"DTSTART:{TOMORROW:%Y%m%d}T070000" in text
    assert "Z\r\n" not in text.split("DTSTART")[1].split("\r\n")[0]
    assert ics_service.export_ics([task]).count("UID:") == 1


def test_export_escapes_and_folds(db, make_task):
    task = make_task(name="a, b; c\\d " + "x" * 120, task_date=TOMORROW)
    text = ics_service.export_ics([task])
    assert "a\\, b\\; c\\\\d" in text.replace("\r\n ", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_export_round_trip(db, make_task):
    make_task(name="Gym, early; hard", task_date=TOMORROW, start="07:00", end="08:00")
    text = ics_service.export_ics(db.query(Task).all())
    db.query(Task).delete()
    db.commit()
    result = ics_service.import_ics(db, text)
    assert result["created_count"] == 1
    assert names(db) == ["Gym, early; hard"]


# ---- parsing ---------------------------------------------------------------
def test_parse_folded_and_duration():
    text = ics(
        "BEGIN:VEVENT\r\nSUMMARY:Long\r\n name\r\n"
        f"DTSTART:{TOMORROW:%Y%m%d}T090000\r\nDURATION:PT1H30M\r\nEND:VEVENT"
    )
    (e,) = ics_service.parse_ics(text)
    assert e.summary == "Longname"
    assert (e.end - e.start) == timedelta(minutes=90)


def test_utc_needs_timezone_and_converts(db):
    text = ics(
        "BEGIN:VEVENT\r\nSUMMARY:Call\r\n"
        f"DTSTART:{TOMORROW:%Y%m%d}T080000Z\r\nDTEND:{TOMORROW:%Y%m%d}T090000Z\r\nEND:VEVENT"
    )
    r = ics_service.import_ics(db, text)
    assert r["created_count"] == 0 and "UTC" in r["skipped"][0]["reason"]
    r = ics_service.import_ics(db, text, timezone="Asia/Tokyo")
    assert r["created_count"] == 1
    assert db.query(Task).one().start_time.hour == 17


def test_bad_timezone_and_non_ics(db):
    with pytest.raises(ValueError):
        ics_service.import_ics(db, ics(event()), timezone="Mars/Base")
    with pytest.raises(ValueError):
        ics_service.import_ics(db, "hello world")


@pytest.mark.parametrize("extra,reason", [
    ("RRULE:FREQ=DAILY\r\n", "repeat"),
    ("STATUS:CANCELLED\r\n", "cancel"),
])
def test_unsupported_events_are_skipped_with_reason(db, extra, reason):
    r = ics_service.import_ics(db, ics(event(extra=extra)))
    assert r["created_count"] == 0
    assert reason in r["skipped"][0]["reason"].lower()


def test_all_day_and_midnight_span_skipped(db):
    allday = (f"BEGIN:VEVENT\r\nSUMMARY:Holiday\r\nDTSTART;VALUE=DATE:{TOMORROW:%Y%m%d}\r\n"
              f"DTEND;VALUE=DATE:{TOMORROW + timedelta(days=1):%Y%m%d}\r\nEND:VEVENT")
    span = (f"BEGIN:VEVENT\r\nSUMMARY:Night\r\nDTSTART:{TOMORROW:%Y%m%d}T230000\r\n"
            f"DTEND:{TOMORROW + timedelta(days=1):%Y%m%d}T010000\r\nEND:VEVENT")
    r = ics_service.import_ics(db, ics(allday, span))
    assert r["created_count"] == 0 and r["skipped_count"] == 2


# ---- import rules -----------------------------------------------------------
def test_reimport_creates_nothing_new(db):
    text = ics(event())
    assert ics_service.import_ics(db, text)["created_count"] == 1
    again = ics_service.import_ics(db, text)
    assert again["created_count"] == 0
    assert "already" in again["skipped"][0]["reason"]
    assert names(db) == ["Dentist"]


def test_past_events_skipped(db):
    r = ics_service.import_ics(db, ics(event(day=YESTERDAY)))
    assert r["created_count"] == 0 and "past" in r["skipped"][0]["reason"]


def test_clash_with_existing_and_within_file(db, make_task):
    make_task(name="Gym", task_date=TOMORROW, start="09:00", end="10:00")
    r = ics_service.import_ics(
        db, ics(event("A", "09:30", "10:30"), event("B", "13:00", "14:00"),
                event("C", "13:30", "14:30")))
    assert names(db) == ["B", "Gym"]
    assert r["skipped_count"] == 2


def test_allow_overlap(db, make_task):
    make_task(name="Gym", task_date=TOMORROW, start="09:00", end="10:00")
    r = ics_service.import_ics(db, ics(event("A", "09:30", "10:30")), allow_overlap=True)
    assert r["created_count"] == 1


def test_dry_run_saves_nothing(db):
    r = ics_service.import_ics(db, ics(event()), dry_run=True)
    assert r["dry_run"] is True and r["created_count"] == 1
    assert db.query(Task).count() == 0


def test_valarm_becomes_reminder_and_priority(db):
    alarm = "PRIORITY:1\r\nBEGIN:VALARM\r\nTRIGGER:-PT15M\r\nACTION:DISPLAY\r\nEND:VALARM\r\n"
    ics_service.import_ics(db, ics(event(extra=alarm)))
    t = db.query(Task).one()
    assert t.priority == "high" and t.reminder_minutes == 15


# ---- REST -------------------------------------------------------------------
def test_rest_export_and_import(client):
    r = client.post("/calendar/import", json={"ics": ics(event())})
    assert r.status_code == 200 and r.json()["created_count"] == 1
    out = client.get("/calendar/export.ics")
    assert out.headers["content-type"].startswith("text/calendar")
    assert "attachment" in out.headers["content-disposition"]
    assert "SUMMARY:Dentist" in out.text
    assert client.post("/calendar/import", json={"ics": "nope"}).status_code == 422


# ---- MCP --------------------------------------------------------------------
@pytest.fixture
def mcp_db(session_factory, monkeypatch):
    monkeypatch.setattr(server, "SessionLocal", session_factory)


def mcall(tool, args):
    async def run():
        async with Client(server.mcp) as c:
            return await c.call_tool(tool, args)
    return asyncio.run(run())


def test_mcp_preview_then_import_then_export(mcp_db):
    text = ics(event())
    prev = mcall("preview_ics_import", {"ics": text})
    assert prev.structured_content["created_count"] == 1
    assert mcall("export_ics", {}).content[0].text.count("BEGIN:VEVENT") == 0
    done = mcall("import_ics", {"ics": text})
    assert done.structured_content["created_count"] == 1
    assert "SUMMARY:Dentist" in mcall("export_ics", {}).content[0].text


def test_mcp_bad_ics_is_a_readable_error(mcp_db):
    r = mcall("import_ics", {"ics": "garbage"})
    assert r.is_error and "does not look like an .ics" in r.content[0].text


def test_plan_my_day_prompt(mcp_db, make_task):
    make_task(name="Standup", task_date=TOMORROW, start="10:00", end="10:30")

    async def run():
        async with Client(server.mcp) as c:
            return await c.get_prompt(
                "plan_my_day", {"day": str(TOMORROW), "todo": "write report\ngym"})
    res = asyncio.run(run())
    text = res.messages[0].content.text
    assert "write report" in text and "10:00-10:30 Standup" in text
    assert "WAIT" in text and "add_task" in text


def test_plan_my_day_rejects_bad_input(mcp_db):
    async def run():
        async with Client(server.mcp) as c:
            return await c.get_prompt("plan_my_day", {"day": "tomorrow", "todo": "x"})
    with pytest.raises(Exception):
        asyncio.run(run())
