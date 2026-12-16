import uuid
from datetime import date, datetime, time, timedelta

from daylight import clock
from daylight.repositories import task_repository
from daylight.schemas.task import (
    ConflictInfo,
    DailySummaryResponse,
    OccurrencePreview,
    RecurrencePreviewResponse,
    RecurringTaskCreate,
    SeriesCancelResult,
    SeriesUpdate,
    TaskCreate,
    TaskResponse,
    TaskStatsResponse,
    TaskUpdate,
    WeeklySummaryResponse,
)
from daylight.services.recurrence_service import generate_occurrence_dates


class TaskNotFoundError(LookupError):
    """No task with that id (the router answers 404)."""


class ScheduleConflictError(Exception):
    """The time slot overlaps existing tasks (the router answers 409)."""

    def __init__(self, conflicts):
        super().__init__("Schedule conflict")
        self.conflicts = conflicts


ALLOWED_STATUSES = ["pending", "in_progress", "completed", "cancelled"]
ALLOWED_PRIORITIES = ["high", "medium", "low"]


def validate_task_date(task_date: date):
    if task_date < clock.today():
        raise ValueError("You cannot schedule tasks in the past.")

def calculate_duration(start: datetime, finish: datetime):
    duration = finish - start
    return round(duration.total_seconds() / 60, 2)


def get_actual_duration(task):
    if task.actual_started_at is None:
        return None

    if task.actual_finished_at is None:
        return None

    return calculate_duration(
        task.actual_started_at,
        task.actual_finished_at
    )

def get_planned_duration(task):
    planned_duration = (
        task.end_time.hour * 60
        + task.end_time.minute
        - task.start_time.hour * 60
        - task.start_time.minute
    )

    return planned_duration



def get_time_difference(task):
    planned = get_planned_duration(task)
    actual = get_actual_duration(task)

    if actual is None:
        return None

    return round(planned - actual, 2)


def build_task_response(task):
    response: TaskResponse = TaskResponse.model_validate(task)

    response.planned_duration_minutes = get_planned_duration(task)
    response.actual_duration_minutes = get_actual_duration(task)
    response.time_difference_minutes = get_time_difference(task)

    return response



def find_schedule_conflicts(
    db,
    task_date,
    start_time,
    end_time,
    exclude_task_id=None,
):
    # Only the active tasks on this one date are loaded (filtered in SQL).
    candidates = task_repository.get_active_tasks_on_date(
        db, task_date, exclude_task_id=exclude_task_id
    )

    # Two tasks overlap if their time ranges intersect.
    return [
        task
        for task in candidates
        if start_time < task.end_time and end_time > task.start_time
    ]


def find_schedule_conflict(
    db,
    task_date,
    start_time,
    end_time,
    exclude_task_id=None,
):
    conflicts = find_schedule_conflicts(
        db,
        task_date,
        start_time,
        end_time,
        exclude_task_id=exclude_task_id,
    )

    return conflicts[0] if conflicts else None



def get_daily_summary(db, task_date: date):
    tasks = task_repository.get_tasks_by_date(db, task_date)

    total_tasks = len(tasks)

    completed_tasks = sum(
        1 for task in tasks if task.status == "completed"
    )

    completion_percentage = (
    (completed_tasks / total_tasks) * 100
    if total_tasks > 0
    else 0
    )

    pending_tasks = sum(
        1 for task in tasks if task.status == "pending"
    )

    in_progress_tasks = sum(
        1 for task in tasks if task.status == "in_progress"
    )

    total_planned_duration = sum(
        get_planned_duration(task) for task in tasks
    )

    total_actual_duration = sum(
        get_actual_duration(task) or 0 for task in tasks
    )

    return DailySummaryResponse(
        task_date=task_date,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        total_planned_duration_minutes=total_planned_duration,
        completion_percentage=round(completion_percentage, 2),
        total_actual_duration_minutes=round(
            total_actual_duration, 2

        )
    )


def get_weekly_summary(db, start_date: date):
    start_date = start_date - timedelta(days=start_date.weekday())
    end_date = start_date + timedelta(days=6)

    tasks = task_repository.get_tasks_by_date_range(
        db,
        start_date,
        end_date
    )

    total_tasks = len(tasks)
    completed_tasks = sum(1 for task in tasks if task.status == "completed")
    pending_tasks = sum(1 for task in tasks if task.status == "pending")
    in_progress_tasks = sum(1 for task in tasks if task.status == "in_progress")
    cancelled_tasks = sum(1 for task in tasks if task.status == "cancelled")

    total_planned_duration = sum(
        get_planned_duration(task)
        for task in tasks
        if task.status != "cancelled"
    )

    total_actual_duration = sum(
        get_actual_duration(task) or 0
        for task in tasks
    )

    completion_percentage = (
        (completed_tasks / total_tasks) * 100
        if total_tasks > 0
        else 0
    )

    return WeeklySummaryResponse(
        start_date=start_date,
        end_date=end_date,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        cancelled_tasks=cancelled_tasks,
        total_planned_duration_minutes=total_planned_duration,
        total_actual_duration_minutes=round(total_actual_duration, 2),
        completion_percentage=round(completion_percentage, 2)
    )


# ---------------------------------------------------------------------------
# Search, stats and recurring preview
# ---------------------------------------------------------------------------

def search_tasks(
    db,
    date_from: date | None = None,
    date_to: date | None = None,
    status: str | None = None,
    priority: str | None = None,
    q: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[TaskResponse]:
    """Validate the filters, query the repository, return TaskResponse list.

    Invalid filters raise ValueError, which the router turns into HTTP 400.
    Validating here (instead of letting the DB return nothing) tells the
    client about a typo instead of silently showing an empty list.
    """
    if status is not None and status not in ALLOWED_STATUSES:
        raise ValueError(
            f"Invalid status '{status}'. Use one of: {', '.join(ALLOWED_STATUSES)}."
        )

    if priority is not None and priority not in ALLOWED_PRIORITIES:
        raise ValueError(
            f"Invalid priority '{priority}'. Use one of: {', '.join(ALLOWED_PRIORITIES)}."
        )

    if date_from and date_to and date_from > date_to:
        raise ValueError("date_from cannot be after date_to")

    if q is not None:
        q = q.strip() or None

    tasks = task_repository.search_tasks(
        db,
        date_from=date_from,
        date_to=date_to,
        status=status,
        priority=priority,
        q=q,
        limit=limit,
        offset=offset,
    )

    return [build_task_response(task) for task in tasks]


def get_task_stats(
    db,
    date_from: date | None = None,
    date_to: date | None = None,
) -> TaskStatsResponse:
    """Aggregate numbers for the summary cards.

    Cancelled tasks are counted ONLY in cancelled_tasks. They never inflate
    total_tasks, remaining_tasks or planned_minutes.
    """
    tasks = task_repository.get_tasks_in_range(db, date_from, date_to)

    cancelled_tasks = sum(1 for task in tasks if task.status == "cancelled")
    active = [task for task in tasks if task.status != "cancelled"]

    total_tasks = len(active)
    completed_tasks = sum(1 for task in active if task.status == "completed")
    pending_tasks = sum(1 for task in active if task.status == "pending")
    in_progress_tasks = sum(1 for task in active if task.status == "in_progress")

    planned_minutes = sum(get_planned_duration(task) for task in active)
    actual_minutes = sum(get_actual_duration(task) or 0 for task in active)

    completion_percentage = (
        completed_tasks / total_tasks * 100 if total_tasks else 0
    )

    return TaskStatsResponse(
        date_from=date_from,
        date_to=date_to,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        cancelled_tasks=cancelled_tasks,
        remaining_tasks=pending_tasks + in_progress_tasks,
        planned_minutes=planned_minutes,
        actual_minutes=round(actual_minutes, 2),
        completion_percentage=round(completion_percentage, 2),
    )


def to_conflict_info(task) -> ConflictInfo:
    return ConflictInfo(
        task_id=task.id,
        task_name=task.name,
        task_date=task.task_date,
        start_time=task.start_time,
        end_time=task.end_time,
    )


def occurrence_dates_for(data: RecurringTaskCreate) -> list[date]:
    return generate_occurrence_dates(
        start_date=data.task_date,
        frequency=data.recurrence_frequency,
        interval=data.recurrence_interval,
        recurrence_days=data.recurrence_days,
        end_date=data.recurrence_end_date,
        count=data.recurrence_count,
    )


def preview_recurring_tasks(
    db,
    data: RecurringTaskCreate,
) -> RecurrencePreviewResponse:
    """Dry run of POST /tasks/recurring: list every date and its conflicts.

    Nothing is saved. `index` is 1-based and follows the full series, so it
    matches the recurrence_index the real create would store.
    """
    occurrences = []

    for index, occurrence_date in enumerate(occurrence_dates_for(data), start=1):
        conflicts = find_schedule_conflicts(
            db, occurrence_date, data.start_time, data.end_time
        )
        occurrences.append(
            OccurrencePreview(
                index=index,
                date=occurrence_date,
                has_conflict=bool(conflicts),
                conflicts=[to_conflict_info(task) for task in conflicts],
            )
        )

    conflict_count = sum(1 for o in occurrences if o.has_conflict)

    return RecurrencePreviewResponse(
        total=len(occurrences),
        conflict_count=conflict_count,
        available_count=len(occurrences) - conflict_count,
        occurrences=occurrences,
    )


class RecurringConflictError(Exception):
    """Raised when a recurring series cannot be created as requested.

    `detail` is the JSON body the router sends back with HTTP 409.
    """

    def __init__(self, detail: dict):
        super().__init__(detail.get("message", "Schedule conflict"))
        self.detail = detail


def create_recurring_tasks(db, data: RecurringTaskCreate) -> list[TaskResponse]:
    """Create every occurrence of a recurring task in one transaction.

    - Every date is checked for conflicts BEFORE anything is saved.
    - Conflicts and no choice made  -> RecurringConflictError (HTTP 409).
    - skip_conflicts                -> only the free dates are created.
    - allow_overlap                 -> every date is created.
    - recurrence_index always follows the full series (1, 3 if 2 was skipped).
    """
    validate_task_date(data.task_date)

    occurrence_dates = occurrence_dates_for(data)

    conflicts_by_date: dict[str, list[dict]] = {}
    available_dates: list[date] = []

    for occurrence_date in occurrence_dates:
        conflicts = find_schedule_conflicts(
            db, occurrence_date, data.start_time, data.end_time
        )
        if conflicts:
            conflicts_by_date[occurrence_date.isoformat()] = [
                to_conflict_info(task).model_dump(mode="json")
                for task in conflicts
            ]
        else:
            available_dates.append(occurrence_date)

    if conflicts_by_date and not data.allow_overlap and not data.skip_conflicts:
        raise RecurringConflictError({
            "message": "Recurring task has schedule conflicts",
            "conflicts_by_date": conflicts_by_date,
            "available_dates": [day.isoformat() for day in available_dates],
            "options": ["allow_overlap", "skip_conflicts", "cancel"],
        })

    if not available_dates and not data.allow_overlap:
        raise RecurringConflictError({
            "message": "All recurring occurrences conflict with existing tasks.",
            "conflicts_by_date": conflicts_by_date,
        })

    dates_to_create = occurrence_dates if data.allow_overlap else available_dates
    original_indexes = {
        occurrence_date: index
        for index, occurrence_date in enumerate(occurrence_dates, start=1)
    }

    tasks = task_repository.create_recurring_series(
        db,
        data,
        recurrence_id=str(uuid.uuid4()),
        dates_with_index=[(day, original_indexes[day]) for day in dates_to_create],
    )

    return [build_task_response(task) for task in tasks]


# ---------------------------------------------------------------------------
# Task lifecycle. These rules used to live in the router; they are here so the
# REST API and the MCP server enforce exactly the same behaviour.
# ---------------------------------------------------------------------------

def _get_task_or_raise(db, task_id: int):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise TaskNotFoundError("Task not found")

    return task


def get_task(db, task_id: int) -> TaskResponse:
    return build_task_response(_get_task_or_raise(db, task_id))


def create_task(db, data: TaskCreate) -> TaskResponse:
    """Create one task. Overlaps raise ScheduleConflictError unless allowed."""
    validate_task_date(data.task_date)

    conflicts = find_schedule_conflicts(
        db, data.task_date, data.start_time, data.end_time
    )

    if conflicts and not data.allow_overlap:
        raise ScheduleConflictError(conflicts)

    task = task_repository.create_task(
        db=db,
        name=data.name,
        task_date=data.task_date,
        start_time=data.start_time,
        end_time=data.end_time,
        priority=data.priority,
        notes=data.notes,
        reminder_minutes=data.reminder_minutes,
    )

    return build_task_response(task)


def update_task(
    db,
    task_id: int,
    data: TaskUpdate,
    allow_overlap: bool = False,
) -> TaskResponse:
    task = _get_task_or_raise(db, task_id)

    if task.status != "pending":
        raise ValueError("Only pending tasks can be updated")

    # Only validate the date when it changes, so an overdue task can still
    # be edited (for example to update its notes).
    if data.task_date != task.task_date:
        validate_task_date(data.task_date)

    schedule_changed = (
        task.task_date != data.task_date
        or task.start_time != data.start_time
        or task.end_time != data.end_time
    )

    if schedule_changed:
        conflicts = find_schedule_conflicts(
            db,
            data.task_date,
            data.start_time,
            data.end_time,
            exclude_task_id=task_id,
        )

        if conflicts and not allow_overlap:
            raise ScheduleConflictError(conflicts)

    updated = task_repository.update_task(
        db=db,
        task=task,
        name=data.name,
        task_date=data.task_date,
        start_time=data.start_time,
        end_time=data.end_time,
        priority=data.priority,
        notes=data.notes,
        reminder_minutes=data.reminder_minutes,
    )

    return build_task_response(updated)


def start_task(db, task_id: int) -> TaskResponse:
    task = _get_task_or_raise(db, task_id)

    if task.status != "pending":
        raise ValueError("Only pending tasks can be started")

    if task.task_date > clock.today():
        raise ValueError("You cannot start a task scheduled for a future date")

    return build_task_response(task_repository.start_task(db, task))


def finish_task(db, task_id: int) -> TaskResponse:
    task = _get_task_or_raise(db, task_id)

    if task.status != "in_progress":
        raise ValueError("Only in-progress tasks can be finished")

    return build_task_response(task_repository.finish_task(db, task))


def cancel_task(db, task_id: int) -> TaskResponse:
    task = _get_task_or_raise(db, task_id)

    if task.status not in ("pending", "in_progress"):
        raise ValueError("Only pending or in-progress tasks can be cancelled")

    return build_task_response(task_repository.cancel_task(db, task))


# ---------------------------------------------------------------------------
# Free time
# ---------------------------------------------------------------------------

def find_free_slots(
    db,
    task_date: date,
    duration_minutes: int,
    day_start: time = time(8, 0),
    day_end: time = time(20, 0),
) -> list[dict]:
    """Gaps on `task_date` that are at least `duration_minutes` long.

    Only pending / in-progress tasks block time (cancelled and completed
    ones do not, the same rule as the conflict check).
    """
    if duration_minutes < 1:
        raise ValueError("duration_minutes must be at least 1")

    if day_end <= day_start:
        raise ValueError("day_end must be later than day_start")

    def minutes(value: time) -> int:
        return value.hour * 60 + value.minute

    busy = sorted(
        (minutes(task.start_time), minutes(task.end_time))
        for task in task_repository.get_active_tasks_on_date(db, task_date)
    )

    slots = []
    cursor = minutes(day_start)
    limit = minutes(day_end)

    for busy_start, busy_end in busy:
        gap_end = min(busy_start, limit)
        if gap_end - cursor >= duration_minutes:
            slots.append((cursor, gap_end))
        cursor = max(cursor, busy_end)

    if limit - cursor >= duration_minutes:
        slots.append((cursor, limit))

    return [
        {
            "start_time": f"{start // 60:02d}:{start % 60:02d}",
            "end_time": f"{end // 60:02d}:{end % 60:02d}",
            "minutes": end - start,
        }
        for start, end in slots
    ]


# ---------------------------------------------------------------------------
# Whole recurring series ("this and the following")
# ---------------------------------------------------------------------------

def _upcoming_pending(db, recurrence_id: str, from_date: date | None):
    """(all tasks of the series, the pending ones from `from_date` on)."""
    series = task_repository.get_series_tasks(db, recurrence_id)

    if not series:
        raise TaskNotFoundError(f"Recurring series {recurrence_id} was not found")

    from_date = from_date or clock.today()
    upcoming = [
        task for task in series
        if task.status == "pending" and task.task_date >= from_date
    ]
    return series, upcoming, from_date


def update_series(
    db,
    recurrence_id: str,
    data: SeriesUpdate,
    from_date: date | None = None,
) -> list[TaskResponse]:
    """Change the pending occurrences of a series from `from_date` on
    (default: today). All or nothing: every occurrence is checked first.
    Completed, running, cancelled and earlier tasks are never touched.
    """
    _, upcoming, from_date = _upcoming_pending(db, recurrence_id, from_date)

    if not upcoming:
        raise ValueError(
            f"No pending tasks in this series from {from_date.isoformat()} on."
        )

    changes = data.model_fields_set - {"allow_overlap"}
    new_values = {
        field: getattr(data, field)
        for field in changes
    }

    clashes = []
    for task in upcoming:
        start = new_values.get("start_time", task.start_time)
        end = new_values.get("end_time", task.end_time)

        if end <= start:
            raise ValueError("End time must be later than start time.")

        if not ({"start_time", "end_time"} & changes):
            continue

        found = find_schedule_conflicts(
            db, task.task_date, start, end, exclude_task_id=task.id
        )
        if found:
            clashes.append({
                "task_date": task.task_date.isoformat(),
                "conflicts": [
                    to_conflict_info(other).model_dump(mode="json") for other in found
                ],
            })

    if clashes and not data.allow_overlap:
        raise RecurringConflictError({
            "message": "Series update has schedule conflicts",
            "conflict_dates": clashes,
        })

    for task in upcoming:
        for field, value in new_values.items():
            setattr(task, field, value)
        # Time or reminder may have changed: let the reminder fire again.
        task.reminder_sent_at = None

    db.commit()
    for task in upcoming:
        db.refresh(task)

    return [build_task_response(task) for task in upcoming]


def cancel_series(
    db,
    recurrence_id: str,
    from_date: date | None = None,
) -> SeriesCancelResult:
    """Cancel the pending occurrences from `from_date` on (default: today).

    Nothing is deleted: cancelled tasks stay visible in the history, and
    completed, running and earlier tasks are left exactly as they were.
    """
    series, upcoming, from_date = _upcoming_pending(db, recurrence_id, from_date)

    for task in upcoming:
        task.status = "cancelled"

    db.commit()

    return SeriesCancelResult(
        recurrence_id=recurrence_id,
        cancelled_count=len(upcoming),
        kept_count=len(series) - len(upcoming),
        from_date=from_date,
    )
