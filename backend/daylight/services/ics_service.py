"""Calendar import / export in the iCalendar (.ics) format.

Export gives Google Calendar, Apple Calendar and Outlook a file they can read.
Import reads events from such a file and turns them into tasks.

Times: tasks are plain local clock times, so exported events use "floating"
times (no time zone), which calendar apps show at the same clock time. On
import, UTC ("Z") events need a `timezone` to be placed on the right local
time; without one they are skipped instead of guessed.

Not supported on import (reported as skipped, never silently dropped):
all-day events, events that span midnight, repeating events (RRULE),
events without an end, and cancelled events.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from daylight.models.task import Task
from daylight.repositories import task_repository
from daylight.schemas.task import TaskCreate
from daylight.services import task_service
from daylight.services.task_service import ScheduleConflictError

MAX_ICS_CHARS = 1_000_000
MAX_EVENTS = 2000
REMINDER_CHOICES = (5, 10, 15, 30)
PRIORITY_TO_ICS = {"high": 1, "medium": 5, "low": 9}


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

# Characters a calendar app could read as the end of a line or as noise.
_LINE_BREAKS = re.compile(r"\r\n|[\r\x0b\x0c\x85\u2028\u2029]")
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")


def _escape(text: str) -> str:
    # A name with a stray carriage return must not be able to start a new
    # line in the file (that could inject extra properties or events).
    text = _CONTROL.sub("", _LINE_BREAKS.sub("\n", text))
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Lines longer than 75 bytes continue on the next line, after a space."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return [line]

    parts, current, size = [], "", 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        limit = 75 if not parts else 74          # continuation lines start with " "
        if size + char_size > limit:
            parts.append(current)
            current, size = char, char_size
        else:
            current += char
            size += char_size
    parts.append(current)

    return [parts[0]] + [" " + part for part in parts[1:]]


def _stamp(day: date, clock: time) -> str:
    return datetime.combine(day, clock).strftime("%Y%m%dT%H%M%S")


def export_ics(tasks: list[Task], now: datetime | None = None) -> str:
    """An iCalendar document with one event per task."""
    stamp = (now or datetime.now(dt_timezone.utc)).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Daylight Scheduler//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Daylight",
    ]

    for task in tasks:
        lines += [
            "BEGIN:VEVENT",
            # A stable id: importing the file again updates the event, it
            # does not create a copy.
            f"UID:daylight-task-{task.id}@daylight-scheduler",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_stamp(task.task_date, task.start_time)}",
            f"DTEND:{_stamp(task.task_date, task.end_time)}",
            f"SUMMARY:{_escape(task.name)}",
            f"PRIORITY:{PRIORITY_TO_ICS.get(task.priority, 5)}",
            "STATUS:CANCELLED" if task.status == "cancelled" else "STATUS:CONFIRMED",
        ]
        if task.notes:
            lines.append(f"DESCRIPTION:{_escape(task.notes)}")
        if task.reminder_minutes:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_escape(task.name)}",
                f"TRIGGER:-PT{task.reminder_minutes}M",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")

    folded = [piece for line in lines for piece in _fold(line)]
    return "\r\n".join(folded) + "\r\n"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

@dataclass
class IcsEvent:
    summary: str
    start: datetime | None = None
    end: datetime | None = None
    description: str | None = None
    priority: str = "medium"
    reminder_minutes: int | None = None
    skip_reason: str | None = None     # set when the event cannot be imported


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(text: str) -> str:
    return re.sub(
        r"\\(.)",
        lambda m: "\n" if m.group(1) in "nN" else m.group(1),
        text,
    )


def _split_property(line: str) -> tuple[str, dict[str, str], str] | None:
    """'DTSTART;TZID=Europe/Berlin:2026...' -> (name, params, value)."""
    in_quotes, split_at = False, -1
    for index, char in enumerate(line):
        if char == '"':
            in_quotes = not in_quotes
        elif char == ":" and not in_quotes:
            split_at = index
            break

    if split_at < 0:
        return None

    head, value = line[:split_at], line[split_at + 1:]
    name, *raw_params = head.split(";")

    params = {}
    for raw in raw_params:
        key, _, param_value = raw.partition("=")
        params[key.upper()] = param_value.strip('"')

    return name.upper(), params, value


def _parse_datetime(
    value: str,
    params: dict[str, str],
    target_zone: ZoneInfo | None,
) -> datetime | str:
    """A naive local datetime, or a string explaining why it cannot be used."""
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return "all-day event"

    match = re.fullmatch(r"(\d{8}T\d{6})(Z?)", value.strip())
    if not match:
        return f"unreadable time '{value}'"

    moment = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S")

    if match.group(2):                                   # UTC
        if target_zone is None:
            return "time is in UTC: pass a timezone (for example Europe/Berlin)"
        return (
            moment.replace(tzinfo=dt_timezone.utc)
            .astimezone(target_zone)
            .replace(tzinfo=None)
        )

    tzid = params.get("TZID")
    if tzid and target_zone is not None:
        try:
            return (
                moment.replace(tzinfo=ZoneInfo(tzid))
                .astimezone(target_zone)
                .replace(tzinfo=None)
            )
        except ZoneInfoNotFoundError:
            pass            # unknown zone name: use the clock time as written

    return moment


def _parse_duration(value: str) -> timedelta | None:
    match = re.fullmatch(
        r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
        value.strip(),
    )
    if not match or not any(match.groups()[1:]):
        return None

    sign, weeks, days, hours, minutes, seconds = match.groups()
    delta = timedelta(
        weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0),
        minutes=int(minutes or 0), seconds=int(seconds or 0),
    )
    return -delta if sign == "-" else delta


def _priority_from_ics(value: str) -> str:
    try:
        number = int(value)
    except ValueError:
        return "medium"
    if 1 <= number <= 4:
        return "high"
    if 6 <= number <= 9:
        return "low"
    return "medium"


def parse_ics(text: str, timezone: str | None = None) -> list[IcsEvent]:
    """Read every VEVENT. Events that cannot become tasks get a skip_reason."""
    if len(text) > MAX_ICS_CHARS:
        raise ValueError("The calendar file is too large (limit 1,000,000 characters).")

    zone = None
    if timezone:
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                f"Unknown timezone '{timezone}'. Use a name like Europe/Berlin."
            )

    lines = _unfold(text)
    if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in lines):
        raise ValueError("This does not look like an .ics calendar file.")

    events: list[IcsEvent] = []
    block: list[tuple[str, dict[str, str], str]] | None = None
    alarm_depth = 0

    for line in lines:
        upper = line.strip().upper()

        if upper == "BEGIN:VEVENT":
            block, alarm_depth = [], 0
            continue

        if block is None:
            continue

        if upper == "BEGIN:VALARM":
            alarm_depth += 1
        elif upper == "END:VALARM":
            alarm_depth -= 1
        elif upper == "END:VEVENT":
            events.append(_build_event(block, zone))
            if len(events) > MAX_EVENTS:
                raise ValueError(f"Too many events (limit {MAX_EVENTS}).")
            block = None
        else:
            parsed = _split_property(line)
            if parsed:
                name, params, value = parsed
                # Keep alarm properties apart from the event's own.
                block.append((f"ALARM:{name}" if alarm_depth else name, params, value))

    return events


def _build_event(block, zone) -> IcsEvent:
    props: dict[str, tuple[dict[str, str], str]] = {}
    for name, params, value in block:
        props.setdefault(name, (params, value))

    summary = _unescape(props["SUMMARY"][1]).strip() if "SUMMARY" in props else ""
    event = IcsEvent(summary=summary or "Untitled event")

    if "DESCRIPTION" in props:
        event.description = _unescape(props["DESCRIPTION"][1]).strip() or None
    if "PRIORITY" in props:
        event.priority = _priority_from_ics(props["PRIORITY"][1])

    trigger = props.get("ALARM:TRIGGER")
    if trigger:
        delta = _parse_duration(trigger[1])
        minutes = int(-delta.total_seconds() // 60) if delta else None
        if minutes in REMINDER_CHOICES:
            event.reminder_minutes = minutes

    if props.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
        event.skip_reason = "cancelled event"
    elif "RRULE" in props or "RDATE" in props:
        event.skip_reason = "repeating event (repeats are not imported)"
    elif "DTSTART" not in props:
        event.skip_reason = "no start time"
    else:
        start = _parse_datetime(props["DTSTART"][1], props["DTSTART"][0], zone)

        if isinstance(start, str):
            event.skip_reason = start
        else:
            event.start = start

            if "DTEND" in props:
                end = _parse_datetime(props["DTEND"][1], props["DTEND"][0], zone)
                if isinstance(end, str):
                    event.skip_reason = end
                else:
                    event.end = end
            elif "DURATION" in props:
                duration = _parse_duration(props["DURATION"][1])
                if duration is None:
                    event.skip_reason = "unreadable duration"
                else:
                    event.end = start + duration
            else:
                event.skip_reason = "no end time"

    if event.skip_reason is None:
        if event.end <= event.start:
            event.skip_reason = "the end is not after the start"
        elif event.end.date() != event.start.date():
            event.skip_reason = "spans more than one day"

    return event


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

def _overlaps(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return a_start < b_end and a_end > b_start


def import_ics(
    db,
    text: str,
    timezone: str | None = None,
    allow_overlap: bool = False,
    dry_run: bool = False,
) -> dict:
    """Turn the events of an .ics file into tasks.

    With dry_run nothing is saved: the result says what would happen.
    A task that already exists (same name, day and time) is skipped, so
    importing the same file twice never creates copies. Events in the past are
    skipped (tasks cannot be scheduled in the past), and so are clashes with
    existing tasks unless allow_overlap is set.
    """
    events = parse_ics(text, timezone)

    created: list[dict] = []
    skipped: list[dict] = []
    accepted: list[IcsEvent] = []          # for clashes inside the file itself

    def skip(event: IcsEvent, reason: str):
        skipped.append({
            "summary": event.summary,
            "start": event.start.isoformat() if event.start else None,
            "reason": reason,
        })

    for event in events:
        if event.skip_reason:
            skip(event, event.skip_reason)
            continue

        day, start, end = event.start.date(), event.start.time(), event.end.time()
        name = event.summary[:120]

        existing = task_repository.get_tasks_by_date(db, day)
        if any(
            t.name.strip().lower() == name.strip().lower()
            and t.start_time == start and t.end_time == end
            for t in existing
        ):
            skip(event, "already in your calendar")
            continue

        try:
            task_service.validate_task_date(day)
        except ValueError as error:
            skip(event, "in the past" if "past" in str(error) else str(error))
            continue

        if not allow_overlap:
            clash = next(
                (a for a in accepted
                 if a.start.date() == day
                 and _overlaps(start, end, a.start.time(), a.end.time())),
                None,
            )
            if clash:
                skip(event, f"overlaps '{clash.summary}' in the same file")
                continue

            clashes = task_service.find_schedule_conflicts(db, day, start, end)
            if clashes:
                skip(event, f"overlaps '{clashes[0].name}'")
                continue

        if dry_run:
            accepted.append(event)
            created.append({"name": name, "date": day.isoformat(),
                            "start_time": start.strftime("%H:%M"),
                            "end_time": end.strftime("%H:%M")})
            continue

        try:
            data = TaskCreate(
                name=name, task_date=day, start_time=start, end_time=end,
                priority=event.priority, notes=event.description,
                reminder_minutes=event.reminder_minutes,
                allow_overlap=allow_overlap,
            )
            task = task_service.create_task(db, data)
        except ScheduleConflictError as error:
            skip(event, f"overlaps '{error.conflicts[0].name}'")
            continue
        except ValueError as error:
            skip(event, str(error))
            continue

        accepted.append(event)
        created.append(task.model_dump(mode="json"))

    return {
        "dry_run": dry_run,
        "events_found": len(events),
        "created_count": len(created),
        "skipped_count": len(skipped),
        "created": created,
        "skipped": skipped,
    }
