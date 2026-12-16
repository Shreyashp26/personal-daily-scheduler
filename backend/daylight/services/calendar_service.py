from collections import defaultdict
from datetime import date, timedelta
from calendar import monthrange

from sqlalchemy.orm import Session

from daylight.models.task import Task
from daylight.repositories import task_repository
from daylight.schemas.calendar import (
    DayBucket,
    MonthCalendarResponse,
    TaskBrief,
    WeekCalendarResponse,
)
from daylight.services.task_service import get_planned_duration

GRID_DAYS = 42  # 6 rows x 7 columns


# Pure helpers (no database) ---------------------------------------------------
def week_bounds(ref_date: date) -> tuple[date, date]:
    """(Monday, Sunday) of the week that contains ref_date."""
    monday = ref_date - timedelta(days=ref_date.weekday())
    return monday, monday + timedelta(days=6)


def month_grid_bounds(year: int, month: int) -> tuple[date, date]:
    """(grid_start, grid_end) of the 6-week grid that shows this month.

    grid_start is the Monday on or before the 1st; the grid has 42 cells.
    """
    grid_start, _ = week_bounds(date(year, month, 1))
    return grid_start, grid_start + timedelta(days=GRID_DAYS - 1)


def group_tasks_by_date(tasks: list[Task]) -> dict[date, list[Task]]:
    """{date: [tasks on that date]}, each list sorted by start_time."""
    groups: dict[date, list[Task]] = defaultdict(list)

    for task in tasks:
        groups[task.task_date].append(task)

    for day_tasks in groups.values():
        day_tasks.sort(key=lambda task: task.start_time)

    return groups


def build_day_bucket(
    day: date,
    tasks: list[Task],
    in_current_month: bool = True,
    preview_limit: int = 3,
) -> DayBucket:
    """Turn the tasks of ONE day into a DayBucket. Cancelled tasks are ignored."""
    active = sorted(
        (task for task in tasks if task.status != "cancelled"),
        key=lambda task: task.start_time,
    )
    preview = active[:preview_limit]

    return DayBucket(
        date=day,
        in_current_month=in_current_month,
        task_count=len(active),
        completed_count=sum(1 for task in active if task.status == "completed"),
        planned_minutes=sum(get_planned_duration(task) for task in active),
        tasks=[
            TaskBrief(
                id=task.id,
                name=task.name,
                start_time=task.start_time,
                end_time=task.end_time,
                status=task.status,
                priority=task.priority,
            )
            for task in preview
        ],
        more_count=len(active) - len(preview),
    )


def _build_days(
    tasks: list[Task],
    start: date,
    count: int,
    preview_limit: int,
    month: int | None = None,
) -> list[DayBucket]:
    by_date = group_tasks_by_date(tasks)
    days = []

    for offset in range(count):
        day = start + timedelta(days=offset)
        days.append(
            build_day_bucket(
                day,
                by_date.get(day, []),
                in_current_month=(month is None or day.month == month),
                preview_limit=preview_limit,
            )
        )

    return days


# Endpoint logic: ONE query per request, then group in Python -----------------
def get_week(db: Session, ref_date: date, preview_limit: int = 3) -> WeekCalendarResponse:
    """7 DayBuckets, Monday first, for the week containing ref_date."""
    start, end = week_bounds(ref_date)
    tasks = task_repository.get_tasks_in_range(db, start, end)

    return WeekCalendarResponse(
        start_date=start,
        end_date=end,
        days=_build_days(tasks, start, 7, preview_limit),
    )


def get_month(
    db: Session,
    year: int,
    month: int,
    preview_limit: int = 3,
) -> MonthCalendarResponse:
    """42 DayBuckets for the month grid, Monday first."""
    grid_start, grid_end = month_grid_bounds(year, month)
    tasks = task_repository.get_tasks_in_range(db, grid_start, grid_end)

    return MonthCalendarResponse(
        year=year,
        month=month,
        month_start=date(year, month, 1),
        month_end=date(year, month, monthrange(year, month)[1]),
        grid_start=grid_start,
        grid_end=grid_end,
        days=_build_days(tasks, grid_start, GRID_DAYS, preview_limit, month=month),
    )
