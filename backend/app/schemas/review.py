from datetime import date, time

from pydantic import BaseModel


class DayReview(BaseModel):
    date: date
    task_count: int
    completed_count: int
    planned_minutes: int
    actual_minutes: float           # completed tasks only


class PriorityReview(BaseModel):
    priority: str
    total: int
    completed: int


class SlippedTask(BaseModel):
    """A task whose day has passed and that is still not done."""
    task_id: int
    name: str
    task_date: date
    start_time: time
    status: str
    days_late: int


class Overrun(BaseModel):
    task_id: int
    name: str
    planned_minutes: int
    actual_minutes: float
    difference_minutes: float       # actual - planned (positive = took longer)


class HabitReview(BaseModel):
    """A task name that came up often in the last weeks."""
    name: str
    planned_times: int
    completed_times: int


class WeekComparison(BaseModel):
    previous_start_date: date
    previous_completed_tasks: int
    previous_due_tasks: int
    previous_completion_percentage: float
    completion_change_points: float  # this week minus last week
    planned_minutes_change: int


class WeeklyReviewResponse(BaseModel):
    """GET /reviews/weekly"""
    start_date: date
    end_date: date
    week_finished: bool

    # Cancelled tasks are ignored everywhere in this review.
    total_tasks: int                # planned for the week
    due_tasks: int                  # planned for today or earlier
    completed_tasks: int
    cancelled_tasks: int
    completion_percentage: float    # completed due tasks / due tasks

    planned_minutes: int
    actual_minutes: float
    average_overrun_minutes: float | None   # None when nothing was timed
    busiest_day: date | None

    days: list[DayReview]           # always 7, Monday first
    by_priority: list[PriorityReview]
    slipped_tasks: list[SlippedTask]
    biggest_overruns: list[Overrun]
    habits_at_risk: list[HabitReview]
    vs_previous_week: WeekComparison | None

    insights: list[str]             # plain-language takeaways
