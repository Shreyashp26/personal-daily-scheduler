from datetime import date, time, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from daylight.services.recurrence_service import MAX_OCCURRENCES

Priority = Literal["high", "medium", "low"]
Frequency = Literal["daily", "weekdays", "weekly", "monthly", "custom"]

# Trimmed, never blank, at most 120 characters.
TaskName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]

ALLOWED_REMINDER_MINUTES = [None, 5, 10, 15, 30]


class TaskFields(BaseModel):
    """Fields and rules shared by every request that describes a task."""

    name: TaskName
    task_date: date
    start_time: time
    end_time: time
    priority: Priority = "medium"
    notes: str | None = None
    reminder_minutes: int | None = None

    @field_validator("reminder_minutes")
    @classmethod
    def check_reminder_minutes(cls, value):
        if value not in ALLOWED_REMINDER_MINUTES:
            raise ValueError("Reminder must be 5, 10, 15, 30 minutes, or None.")
        return value

    @model_validator(mode="after")
    def check_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be later than start time.")
        return self


class TaskCreate(TaskFields):
    allow_overlap: bool = False


class TaskUpdate(TaskFields):
    pass


class SeriesUpdate(BaseModel):
    """Changes for the upcoming tasks of a recurring series.

    Only the fields you send are changed ("notes": null clears the notes).
    Dates are not changed here: a series keeps its dates.
    """

    name: TaskName | None = None
    start_time: time | None = None
    end_time: time | None = None
    priority: Priority | None = None
    notes: str | None = None
    reminder_minutes: int | None = None
    allow_overlap: bool = False

    @field_validator("reminder_minutes")
    @classmethod
    def check_reminder_minutes(cls, value):
        if value not in ALLOWED_REMINDER_MINUTES:
            raise ValueError("Reminder must be 5, 10, 15, 30 minutes, or None.")
        return value

    @model_validator(mode="after")
    def check_something_changes(self):
        changes = self.model_fields_set - {"allow_overlap"}
        if not changes:
            raise ValueError("Send at least one field to change.")
        for field in ("name", "start_time", "end_time", "priority"):
            if field in changes and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self


class SeriesCancelResult(BaseModel):
    recurrence_id: str
    cancelled_count: int
    kept_count: int  # earlier, completed or running tasks that stay as history
    from_date: date


class RecurringTaskCreate(TaskFields):
    recurrence_frequency: Frequency
    recurrence_interval: int = Field(1, ge=1)
    recurrence_days: list[int] | None = None
    recurrence_end_date: date | None = None
    # Capped in the schema too, so FastAPI answers 422 before any code runs.
    recurrence_count: int | None = Field(None, ge=1, le=MAX_OCCURRENCES)
    skip_conflicts: bool = False
    allow_overlap: bool = False

    @field_validator("recurrence_days")
    @classmethod
    def validate_days(cls, value):
        if value is None:
            return value
        if not value or any(day < 0 or day > 6 for day in value):
            raise ValueError("Days must be numbers from 0 (Monday) to 6 (Sunday)")
        return sorted(set(value))

    @model_validator(mode="after")
    def validate_recurrence(self):
        if (
            self.recurrence_end_date is not None
            and self.recurrence_end_date < self.task_date
        ):
            raise ValueError("Recurrence end date cannot be before the first date")

        if self.recurrence_frequency == "custom" and not self.recurrence_days:
            raise ValueError("Choose at least one weekday for custom recurrence")

        if self.recurrence_frequency != "custom" and self.recurrence_days:
            raise ValueError("Custom weekdays are only used with custom recurrence")

        if self.recurrence_end_date is None and self.recurrence_count is None:
            raise ValueError("Provide an end date or an occurrence count")

        return self


class TaskResponse(BaseModel):
    id: int
    name: str
    task_date: date
    start_time: time
    end_time: time
    status: str
    actual_started_at: datetime | None
    actual_finished_at: datetime | None
    priority: str
    notes: str | None = None
    reminder_minutes: int | None = None


    recurrence_id: str | None = None
    recurrence_frequency: str | None = None
    recurrence_interval: int | None = None
    recurrence_days: str | None = None
    recurrence_end_date: date | None = None
    recurrence_count: int | None = None
    recurrence_index: int | None = None
    actual_duration_minutes: float | None = None
    planned_duration_minutes: int | None = None
    time_difference_minutes: float | None = None

    model_config = ConfigDict(from_attributes=True)


class DailySummaryResponse(BaseModel):
    task_date: date

    total_tasks: int
    completed_tasks: int
    pending_tasks: int
    in_progress_tasks: int
    completion_percentage: float
    total_planned_duration_minutes: int
    total_actual_duration_minutes: float



class WeeklySummaryResponse(BaseModel):
    start_date: date
    end_date: date
    total_tasks: int
    completed_tasks: int
    pending_tasks: int
    in_progress_tasks: int
    cancelled_tasks: int
    total_planned_duration_minutes: int
    total_actual_duration_minutes: float
    completion_percentage: float



class TaskStatsResponse(BaseModel):
    """GET /tasks/stats"""
    date_from: date | None = None
    date_to: date | None = None

    # Cancelled tasks are NOT counted in total_tasks / remaining / planned.
    total_tasks: int
    completed_tasks: int
    pending_tasks: int
    in_progress_tasks: int
    cancelled_tasks: int
    remaining_tasks: int            # pending + in_progress
    planned_minutes: int            # non-cancelled tasks only
    actual_minutes: float           # sum of actual durations, rounded to 2 dp
    completion_percentage: float    # 0 when total_tasks == 0, rounded to 2 dp


class ConflictInfo(BaseModel):
    """One existing task that overlaps a proposed time slot."""
    task_id: int
    task_name: str
    task_date: date
    start_time: time
    end_time: time


class OccurrencePreview(BaseModel):
    index: int                      # 1-based position in the full series
    date: date
    has_conflict: bool
    conflicts: list[ConflictInfo] = []


class RecurrencePreviewResponse(BaseModel):
    """POST /tasks/recurring/preview"""
    total: int
    conflict_count: int
    available_count: int
    occurrences: list[OccurrencePreview]
