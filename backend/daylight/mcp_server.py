"""Daylight MCP server: let an AI assistant plan your day.

It exposes the scheduler's service layer as MCP tools, so an assistant can
look at your calendar, find free time, create tasks (with conflict checks),
set up recurring series and search your notes. The REST API and this server
share the same rules, because both call `daylight.services`.

Run it (stdio, for Claude Desktop / Claude Code / any MCP client):

    daylight-mcp
    daylight-mcp --db ~/my-planner.db
    daylight-mcp --transport streamable-http --port 8765

There is deliberately no delete tool and no login: it is meant to run on
your own machine, for you.
"""
import argparse
import functools
import os
from contextlib import contextmanager
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from daylight import clock
from daylight.database import SessionLocal, use_database
from daylight.repositories import task_repository
from daylight.schemas.note import PersonalNoteResponse
from daylight.schemas.task import RecurringTaskCreate, SeriesUpdate, TaskCreate, TaskUpdate
from daylight.services import (
    calendar_service,
    ics_service,
    note_service,
    reminder_service,
    review_service,
    task_service,
)
from daylight.services.task_service import (
    RecurringConflictError,
    ScheduleConflictError,
    TaskNotFoundError,
)

DEFAULT_DB = Path.home() / ".daylight" / "scheduler.db"

INSTRUCTIONS = """\
Daylight is the user's personal daily planner.

- Dates are ISO (2026-12-24), times are 24-hour (09:30). Call
  get_current_time to resolve "today" or "tomorrow"; ask the user for a date
  or time instead of guessing.
- Before scheduling, call find_free_slots or get_week. add_task never
  double-books: on a clash it returns created=false and the clashing tasks,
  so you can offer another time. Only pass allow_overlap=true if the user
  explicitly says overlapping is fine.
- For repeating tasks call preview_recurring_tasks first, show the dates
  that clash, then call create_recurring_tasks.
- Never invent task ids: get them from list_tasks or get_week.
"""

mcp = MCPServer("daylight-scheduler", instructions=INSTRUCTIONS)

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    open_world_hint=False,
)
IDEMPOTENT_WRITE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

def tool(annotations: ToolAnnotations):
    """Register a tool, turning expected errors into messages the model sees.

    MCP hides the text of unexpected exceptions ("Error executing tool x"),
    which would leave the assistant guessing. Rule violations such as "Only
    pending tasks can be started" are expected, so they are raised as
    ToolError and arrive in full.
    """

    def decorator(function):
        @functools.wraps(function)
        def wrapper(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except ValidationError as error:
                raise ToolError(str(_clean_validation_error(error)))
            except ValueError as error:
                raise ToolError(str(error))

        mcp.tool(annotations=annotations)(wrapper)
        return wrapper

    return decorator


Priority = Literal["high", "medium", "low"]
Status = Literal["pending", "in_progress", "completed", "cancelled"]


@contextmanager
def _session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _dump(model) -> dict[str, Any]:
    return model.model_dump(mode="json")


def _clean_validation_error(error: ValidationError) -> ValueError:
    problems = [
        f"{'.'.join(str(part) for part in item['loc']) or 'input'}: {item['msg']}"
        for item in error.errors()
    ]
    return ValueError("Invalid input. " + "; ".join(problems))


def _conflict_result(error: ScheduleConflictError) -> dict[str, Any]:
    return {
        "created": False,
        "reason": "schedule_conflict",
        "conflicts": [
            _dump(task_service.to_conflict_info(task)) for task in error.conflicts
        ],
        "hint": (
            "That time overlaps existing tasks. Call find_free_slots for "
            "another time, or ask the user before using allow_overlap=true."
        ),
    }


def _not_found(task_id: int) -> ValueError:
    return ValueError(f"No task with id {task_id}. Use list_tasks to find ids.")


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

@tool(READ_ONLY)
def get_current_time() -> dict[str, Any]:
    """The user's current date, weekday and time, and the time zone used.

    Call this before resolving "today", "tomorrow" or "this evening".
    """
    now = clock.now()
    zone = clock.current_zone()
    return {
        "date": now.date().isoformat(),
        "weekday": f"{now:%A}",
        "time": f"{now:%H:%M}",
        "timezone": getattr(zone, "key", None) or "this computer's time zone",
    }


@tool(READ_ONLY)
def list_tasks(
    date_from: date | None = None,
    date_to: date | None = None,
    status: Status | None = None,
    priority: Priority | None = None,
    text: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Search tasks, ordered by date then start time.

    All filters are optional and combine with AND. `text` matches the task
    name (case-insensitive). Dates are inclusive. Use date_from only to get
    "everything from that day on".
    """
    with _session() as db:
        tasks = task_service.search_tasks(
            db,
            date_from=date_from,
            date_to=date_to,
            status=status,
            priority=priority,
            q=text,
            limit=max(1, min(limit, 200)),
        )
        return [_dump(task) for task in tasks]


@tool(READ_ONLY)
def get_task(task_id: int) -> dict[str, Any]:
    """Get one task by id, including planned vs actual duration."""
    with _session() as db:
        try:
            return _dump(task_service.get_task(db, task_id))
        except TaskNotFoundError:
            raise _not_found(task_id)


@tool(READ_ONLY)
def get_stats(date_from: date | None = None, date_to: date | None = None) -> dict[str, Any]:
    """Progress numbers for a date range: counts by status, planned and
    actual minutes, completion percentage. Cancelled tasks are only counted
    in `cancelled_tasks`."""
    with _session() as db:
        return _dump(task_service.get_task_stats(db, date_from, date_to))


@tool(READ_ONLY)
def get_week(any_date_in_week: date) -> dict[str, Any]:
    """The Monday-to-Sunday week that contains the given date: for each day
    the task count, planned minutes and the first few tasks."""
    with _session() as db:
        return _dump(calendar_service.get_week(db, any_date_in_week, preview_limit=10))


@tool(READ_ONLY)
def get_month(year: int, month: int) -> dict[str, Any]:
    """A 6-week calendar grid for the month, with per-day task counts."""
    if not 1970 <= year <= 2100 or not 1 <= month <= 12:
        raise ValueError("year must be 1970-2100 and month 1-12")

    with _session() as db:
        return _dump(calendar_service.get_month(db, year, month))


@tool(READ_ONLY)
def get_weekly_review(any_date_in_week: date) -> dict[str, Any]:
    """Review of a Monday-to-Sunday week: what got done, what slipped, how
    plans compared with reality, and plain-language insights.

    Includes completion rate (of tasks that are due), planned vs actual
    time, tasks that slipped past their day, the biggest time overruns,
    habits that keep slipping, a comparison with last week and a list of
    `insights`. Use it for "how was my week?" and when helping the user
    plan the next one. Cancelled tasks are ignored.
    """
    with _session() as db:
        return _dump(review_service.get_weekly_review(db, any_date_in_week))


@tool(READ_ONLY)
def find_free_slots(
    on_date: date,
    duration_minutes: int,
    day_start: time = time(8, 0),
    day_end: time = time(20, 0),
) -> list[dict[str, Any]]:
    """Free gaps on one day that fit a task of `duration_minutes`.

    Only pending and in-progress tasks block time. By default the day runs
    08:00 to 20:00. Returns [] when nothing fits.
    """
    with _session() as db:
        return task_service.find_free_slots(
            db, on_date, duration_minutes, day_start, day_end
        )


@tool(READ_ONLY)
def preview_recurring_tasks(
    name: str,
    first_date: date,
    start_time: time,
    end_time: time,
    frequency: Literal["daily", "weekdays", "weekly", "monthly", "custom"],
    interval: int = 1,
    weekdays: list[int] | None = None,
    end_date: date | None = None,
    count: int | None = None,
) -> dict[str, Any]:
    """Dry run: list every date a repeating task would get and which dates
    clash with existing tasks. Saves nothing.

    Give an end_date or a count (at most 366 occurrences). `weekdays` is
    only for frequency="custom": 0=Monday ... 6=Sunday.
    """
    try:
        data = RecurringTaskCreate(
            name=name,
            task_date=first_date,
            start_time=start_time,
            end_time=end_time,
            recurrence_frequency=frequency,
            recurrence_interval=interval,
            recurrence_days=weekdays,
            recurrence_end_date=end_date,
            recurrence_count=count,
        )
    except ValidationError as error:
        raise _clean_validation_error(error)

    with _session() as db:
        return _dump(task_service.preview_recurring_tasks(db, data))


@tool(READ_ONLY)
def search_notes(text: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """Search personal notes by title or content (pinned notes first)."""
    with _session() as db:
        notes = note_service.search_notes(db, q=text, limit=max(1, min(limit, 100)))
        return [_dump(PersonalNoteResponse.model_validate(note)) for note in notes]


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

@tool(WRITES)
def add_task(
    name: str,
    on_date: date,
    start_time: time,
    end_time: time,
    priority: Priority = "medium",
    notes: str | None = None,
    reminder_minutes: Literal[5, 10, 15, 30] | None = None,
    allow_overlap: bool = False,
) -> dict[str, Any]:
    """Create a task. Dates in the past are refused.

    If the slot overlaps another active task nothing is saved and the result
    has created=false plus the clashing tasks.
    """
    try:
        data = TaskCreate(
            name=name,
            task_date=on_date,
            start_time=start_time,
            end_time=end_time,
            priority=priority,
            notes=notes,
            reminder_minutes=reminder_minutes,
            allow_overlap=allow_overlap,
        )
    except ValidationError as error:
        raise _clean_validation_error(error)

    with _session() as db:
        try:
            task = task_service.create_task(db, data)
        except ScheduleConflictError as error:
            return _conflict_result(error)

        return {"created": True, "task": _dump(task)}


@tool(IDEMPOTENT_WRITE)
def update_task(
    task_id: int,
    name: str | None = None,
    on_date: date | None = None,
    start_time: time | None = None,
    end_time: time | None = None,
    priority: Priority | None = None,
    notes: str | None = None,
    reminder_minutes: Literal[5, 10, 15, 30] | None = None,
    allow_overlap: bool = False,
) -> dict[str, Any]:
    """Change a pending task. Only the fields you pass are changed.

    Moving it onto an occupied slot returns updated=false and the clashing
    tasks. (reminder_minutes and notes cannot be cleared with this tool.)
    """
    with _session() as db:
        try:
            current = task_service.get_task(db, task_id)
        except TaskNotFoundError:
            raise _not_found(task_id)

        try:
            data = TaskUpdate(
                name=name if name is not None else current.name,
                task_date=on_date or current.task_date,
                start_time=start_time or current.start_time,
                end_time=end_time or current.end_time,
                priority=priority or current.priority,
                notes=notes if notes is not None else current.notes,
                reminder_minutes=(
                    reminder_minutes
                    if reminder_minutes is not None
                    else current.reminder_minutes
                ),
            )
        except ValidationError as error:
            raise _clean_validation_error(error)

        try:
            task = task_service.update_task(db, task_id, data, allow_overlap)
        except ScheduleConflictError as error:
            result = _conflict_result(error)
            result.pop("created")
            return {"updated": False, **result}

        return {"updated": True, "task": _dump(task)}


def _lifecycle(function, task_id: int) -> dict[str, Any]:
    with _session() as db:
        try:
            return _dump(function(db, task_id))
        except TaskNotFoundError:
            raise _not_found(task_id)


@tool(WRITES)
def start_task(task_id: int) -> dict[str, Any]:
    """Mark a pending task as started now (not allowed for future dates)."""
    return _lifecycle(task_service.start_task, task_id)


@tool(WRITES)
def finish_task(task_id: int) -> dict[str, Any]:
    """Mark an in-progress task as completed now."""
    return _lifecycle(task_service.finish_task, task_id)


@tool(WRITES)
def cancel_task(task_id: int) -> dict[str, Any]:
    """Cancel a pending or in-progress task. Cancelled tasks stop blocking
    their time slot and are not counted in the stats."""
    return _lifecycle(task_service.cancel_task, task_id)


@tool(WRITES)
def create_recurring_tasks(
    name: str,
    first_date: date,
    start_time: time,
    end_time: time,
    frequency: Literal["daily", "weekdays", "weekly", "monthly", "custom"],
    interval: int = 1,
    weekdays: list[int] | None = None,
    end_date: date | None = None,
    count: int | None = None,
    priority: Priority = "medium",
    notes: str | None = None,
    reminder_minutes: Literal[5, 10, 15, 30] | None = None,
    on_conflict: Literal["ask", "skip", "overlap"] = "ask",
) -> dict[str, Any]:
    """Create a repeating series of tasks (at most 366).

    on_conflict: "ask" (default) saves nothing if any date clashes and
    returns the clashes; "skip" creates only the free dates; "overlap"
    creates every date even if it double-books. Run
    preview_recurring_tasks first.
    """
    try:
        data = RecurringTaskCreate(
            name=name,
            task_date=first_date,
            start_time=start_time,
            end_time=end_time,
            priority=priority,
            notes=notes,
            reminder_minutes=reminder_minutes,
            recurrence_frequency=frequency,
            recurrence_interval=interval,
            recurrence_days=weekdays,
            recurrence_end_date=end_date,
            recurrence_count=count,
            skip_conflicts=on_conflict == "skip",
            allow_overlap=on_conflict == "overlap",
        )
    except ValidationError as error:
        raise _clean_validation_error(error)

    with _session() as db:
        try:
            tasks = task_service.create_recurring_tasks(db, data)
        except RecurringConflictError as error:
            return {"created": False, **error.detail}

        return {
            "created": True,
            "count": len(tasks),
            "tasks": [_dump(task) for task in tasks],
        }


@tool(IDEMPOTENT_WRITE)
def update_recurring_series(
    recurrence_id: str,
    from_date: date | None = None,
    name: str | None = None,
    start_time: time | None = None,
    end_time: time | None = None,
    priority: Priority | None = None,
    notes: str | None = None,
    reminder_minutes: Literal[5, 10, 15, 30] | None = None,
    allow_overlap: bool = False,
) -> dict[str, Any]:
    """Change the pending tasks of a repeating series from `from_date` on
    (default: today). Only the fields you pass change; dates stay as they are.

    `recurrence_id` is on every task of the series (see list_tasks). Done,
    running, cancelled and earlier tasks are never touched. If a new time
    clashes with other tasks nothing is changed and the result has
    updated=false plus the clashing dates. There is deliberately no tool to
    cancel a whole series: the user does that in the app.
    """
    sent = {
        key: value
        for key, value in {
            "name": name, "start_time": start_time, "end_time": end_time,
            "priority": priority, "notes": notes,
            "reminder_minutes": reminder_minutes,
        }.items()
        if value is not None
    }
    try:
        changes = SeriesUpdate(**sent, allow_overlap=allow_overlap)
    except ValidationError as error:
        raise _clean_validation_error(error)

    with _session() as db:
        try:
            tasks = task_service.update_series(db, recurrence_id, changes, from_date)
        except RecurringConflictError as error:
            return {"updated": False, **error.detail}
        except TaskNotFoundError as error:
            raise ValueError(str(error))

        return {"updated": True, "count": len(tasks),
                "tasks": [_dump(task) for task in tasks]}


@tool(WRITES)
def add_note(title: str, content: str = "", pinned: bool = False) -> dict[str, Any]:
    """Save a personal note."""
    with _session() as db:
        note = note_service.create_note(db, title, content, pinned)
        return _dump(PersonalNoteResponse.model_validate(note))


@tool(WRITES)
def get_due_reminders(now: datetime | None = None) -> list[dict[str, Any]]:
    """Reminders that are due right now. Each reminder is returned ONCE and
    then marked as sent, so only call this when you will tell the user.

    `now` is the user's local time (default: this computer's clock).
    """
    with _session() as db:
        reminders = reminder_service.get_due_reminders(db, now or clock.now())
        return [_dump(reminder) for reminder in reminders]


@tool(READ_ONLY)
def export_ics(date_from: date | None = None, date_to: date | None = None) -> str:
    """Tasks as iCalendar (.ics) text that Google/Apple/Outlook can import.

    Optionally limited to a date range. Save the returned text as a .ics file.
    """
    with _session() as db:
        tasks = task_repository.get_tasks_in_range(db, date_from, date_to)
        return ics_service.export_ics(tasks)


@tool(READ_ONLY)
def preview_ics_import(ics: str, timezone: str | None = None) -> dict[str, Any]:
    """Show what importing an .ics file would do, saving nothing.

    Lists the tasks that would be created and the events that would be skipped
    (all-day, repeating, past, duplicates, clashes) with the reason. UTC events
    need `timezone`, e.g. "Europe/Berlin". Ask the user for it.
    """
    with _session() as db:
        return ics_service.import_ics(db, ics, timezone=timezone, dry_run=True)


@tool(WRITES)
def import_ics(
    ics: str, timezone: str | None = None, allow_overlap: bool = False
) -> dict[str, Any]:
    """Create tasks from the events of an .ics file.

    Call preview_ics_import first and let the user confirm. Duplicates, past
    events and clashes are skipped (clashes only with allow_overlap=false).
    """
    with _session() as db:
        return ics_service.import_ics(
            db, ics, timezone=timezone, allow_overlap=allow_overlap
        )


@mcp.prompt(
    name="plan_my_day",
    title="Plan my day",
    description="Turn a to-do list into a schedule around what is already booked.",
)
def plan_my_day(
    day: str,
    todo: str,
    day_start: str = "09:00",
    day_end: str = "18:00",
) -> str:
    """`day` is ISO (2026-12-24); `todo` is free text, one item per line."""
    try:
        the_day = date.fromisoformat(day.strip())
        start = time.fromisoformat(day_start.strip())
        end = time.fromisoformat(day_end.strip())
    except ValueError:
        raise ValueError("day must look like 2026-12-24 and times like 09:00")
    if end <= start:
        raise ValueError("day_end must be after day_start")

    with _session() as db:
        booked = task_repository.get_active_tasks_on_date(db, the_day)
        lines = [
            f"- {t.start_time:%H:%M}-{t.end_time:%H:%M} {t.name} ({t.priority})"
            for t in booked
        ]
    booked_text = "\n".join(lines) or "- nothing booked"

    return f"""Plan my day on {the_day.isoformat()} ({the_day:%A}), between {start:%H:%M} and {end:%H:%M}.

Already booked:
{booked_text}

What I want to do:
{todo.strip()}

How to help:
1. Guess a duration for each item and say your guesses. Ask me about anything unclear instead of assuming.
2. Use find_free_slots for the gaps. Do not move or overlap booked tasks.
3. Put important and demanding work earlier, keep short breaks, and say which items do not fit.
4. Show the proposed schedule as a table and WAIT for my OK.
5. Only after I confirm, create each task with add_task."""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="daylight-mcp",
        description="Daylight scheduler as an MCP server.",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("SCHEDULER_DB") or str(DEFAULT_DB),
        help=f"SQLite file to use (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
    )
    parser.add_argument(
        "--tz",
        default=os.environ.get("SCHEDULER_TZ"),
        help="Time zone for 'today' and 'now', e.g. Europe/Berlin "
        "(default: this computer's)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    try:
        clock.configure(args.tz)
    except ValueError as error:
        parser.error(str(error))
    use_database(args.db)

    if args.transport == "stdio":
        mcp.run("stdio")
    else:
        mcp.run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
