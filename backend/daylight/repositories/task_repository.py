import json
from datetime import date, datetime, time

from sqlalchemy.orm import Session

from daylight import clock
from daylight.models.task import Task

ACTIVE_STATUSES = ["pending", "in_progress"]


def create_task(
    db: Session,
    name: str,
    task_date: date,
    start_time: time,
    end_time: time,
    priority: str = "medium",
    notes: str | None = None,
    reminder_minutes: int | None = None
):
    task = Task(
        name=name,
        task_date=task_date,
        start_time=start_time,
        end_time=end_time,
        priority=priority,
        notes=notes,
        reminder_minutes=reminder_minutes
    )

    db.add(task)
    db.commit()
    db.refresh(task)

    return task



def get_all_tasks(db: Session) -> list[Task]:
    return db.query(Task).order_by(Task.start_time).all()


def get_task_by_id(db: Session, task_id: int) -> Task | None:
    return db.query(Task).filter(Task.id == task_id).first()


def delete_task(db: Session, task: Task) -> None:
    db.delete(task)
    db.commit()


def start_task(db: Session, task: Task) -> Task:
    task.status = "in_progress"
    task.actual_started_at = clock.now()

    db.commit()
    db.refresh(task)

    return task


def finish_task(db: Session, task: Task) -> Task:
    task.status = "completed"
    task.actual_finished_at = clock.now()

    db.commit()
    db.refresh(task)

    return task



def get_tasks_by_date(db: Session, task_date: date):
    return (
        db.query(Task)
        .filter(Task.task_date == task_date)
        .order_by(Task.start_time)
        .all()
    )



def update_task(
    db: Session,
    task: Task,
    name: str,
    task_date: date,
    start_time: time,
    end_time: time,
    priority: str = "medium",
    notes: str | None = None,
    reminder_minutes: int | None = None
):
    task.name = name
    task.task_date = task_date
    task.start_time = start_time
    task.end_time = end_time
    task.priority = priority
    task.notes = notes
    task.reminder_minutes = reminder_minutes

    # The schedule or reminder may have changed, so let the reminder fire again.
    task.reminder_sent_at = None

    db.commit()
    db.refresh(task)

    return task




def get_tasks_by_status(db: Session, status: str):
    return (
        db.query(Task)
        .filter(Task.status == status)
        .order_by(Task.task_date, Task.start_time)
        .all()
    )


def cancel_task(db: Session, task: Task):
    task.status = "cancelled"
    db.commit()
    db.refresh(task)
    return task


def get_tasks_by_date_range(db: Session, start_date: date, end_date: date):
    return (
        db.query(Task)
        .filter(Task.task_date >= start_date, Task.task_date <= end_date)
        .order_by(Task.task_date, Task.start_time)
        .all()
    )


def search_tasks(
    db: Session,
    date_from: date | None = None,
    date_to: date | None = None,
    status: str | None = None,
    priority: str | None = None,
    q: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[Task]:

    query = db.query(Task)

    # Filter by starting date
    if date_from is not None:
        query = query.filter(Task.task_date >= date_from)

    # Filter by ending date
    if date_to is not None:
        query = query.filter(Task.task_date <= date_to)

    # Filter by status
    if status is not None:
        query = query.filter(Task.status == status)

    # Filter by priority
    if priority is not None:
        query = query.filter(Task.priority == priority)

    # Search task name
    if q is not None:
        query = query.filter(Task.name.ilike(f"%{q}%"))

    # Sort tasks by date and then start time
    query = query.order_by(
        Task.task_date.asc(),
        Task.start_time.asc()
    )

    # Pagination
    query = query.offset(offset).limit(limit)

    return query.all()


def get_tasks_in_range(
    db: Session,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[Task]:
    """Return all tasks inside the optional date range."""

    query = db.query(Task)

    if date_from is not None:
        query = query.filter(Task.task_date >= date_from)

    if date_to is not None:
        query = query.filter(Task.task_date <= date_to)

    return query.order_by(
        Task.task_date.asc(),
        Task.start_time.asc()
    ).all()


def get_active_tasks_on_date(
    db: Session,
    task_date: date,
    exclude_task_id: int | None = None,
) -> list[Task]:
    """Pending / in_progress tasks on ONE date (optionally excluding one id).

    Used by the conflict check. Filtering in SQL means we never load the
    whole table just to throw most of it away in Python.
    """
    query = db.query(Task).filter(
        Task.task_date == task_date,
        Task.status.in_(ACTIVE_STATUSES),
    )

    if exclude_task_id is not None:
        query = query.filter(Task.id != exclude_task_id)

    return query.order_by(Task.start_time).all()


def get_reminder_candidates(
    db: Session,
    date_from: date,
    date_to: date,
) -> list[Task]:
    """Pending tasks with an unsent reminder whose date is in the range.

    The exact minute-level window check happens in reminder_service; this
    query only narrows the rows down cheaply in SQL.
    """
    return (
        db.query(Task)
        .filter(
            Task.status == "pending",
            Task.reminder_minutes.isnot(None),
            Task.reminder_sent_at.is_(None),
            Task.task_date >= date_from,
            Task.task_date <= date_to,
        )
        .order_by(Task.task_date, Task.start_time)
        .all()
    )


def mark_reminders_sent(db: Session, tasks: list[Task], sent_at: datetime) -> None:
    for task in tasks:
        task.reminder_sent_at = sent_at
    db.commit()


def get_series_tasks(db: Session, recurrence_id: str) -> list[Task]:
    return (
        db.query(Task)
        .filter(Task.recurrence_id == recurrence_id)
        .order_by(Task.task_date.asc(), Task.start_time.asc())
        .all()
    )


def create_recurring_series(
    db: Session,
    data,
    recurrence_id: str,
    dates_with_index: list[tuple[date, int]],
) -> list[Task]:
    """Insert every occurrence of a series in ONE commit (all or nothing)."""
    recurrence_days_json = (
        json.dumps(data.recurrence_days) if data.recurrence_days else None
    )

    tasks = [
        Task(
            name=data.name,
            task_date=occurrence_date,
            start_time=data.start_time,
            end_time=data.end_time,
            priority=data.priority,
            notes=data.notes,
            reminder_minutes=data.reminder_minutes,
            status="pending",
            recurrence_id=recurrence_id,
            recurrence_frequency=data.recurrence_frequency,
            recurrence_interval=data.recurrence_interval,
            recurrence_days=recurrence_days_json,
            recurrence_end_date=data.recurrence_end_date,
            recurrence_count=data.recurrence_count,
            recurrence_index=index,
        )
        for occurrence_date, index in dates_with_index
    ]

    db.add_all(tasks)
    db.commit()

    for task in tasks:
        db.refresh(task)

    return tasks
