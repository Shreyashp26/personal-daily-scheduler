from datetime import date, time

from pydantic import BaseModel


class TaskBrief(BaseModel):
    """A small version of a task, used inside calendar cells."""
    id: int
    name: str
    start_time: time
    end_time: time
    status: str
    priority: str


class DayBucket(BaseModel):
    """Everything the frontend needs to draw ONE day card / calendar cell."""
    date: date
    in_current_month: bool = True   # only meaningful for the month grid
    task_count: int                 # non-cancelled tasks on this day
    completed_count: int
    planned_minutes: int            # non-cancelled tasks only
    tasks: list[TaskBrief]          # first `preview_limit` tasks, by start_time
    more_count: int                 # task_count - len(tasks)


class WeekCalendarResponse(BaseModel):
    """GET /calendar/week"""
    start_date: date                # Monday
    end_date: date                  # Sunday
    days: list[DayBucket]           # always 7, Monday first


class MonthCalendarResponse(BaseModel):
    """GET /calendar/month"""
    year: int
    month: int
    month_start: date               # first day of the month
    month_end: date                 # last day of the month
    grid_start: date                # the Monday on/before month_start
    grid_end: date                  # grid_start + 41 days
    days: list[DayBucket]           # always 42 (6 weeks), Monday first
