
from datetime import date, time, datetime

from pydantic import BaseModel, ConfigDict, model_validator


class TaskCreate(BaseModel):
    name: str
    task_date: date
    start_time: time
    end_time: time
    priority: str = "medium"

    @model_validator(mode="after")
    def check_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be later than start time.")

        if self.priority not in ["high", "medium", "low"]:
            raise ValueError("Priority must be high, medium, or low.")

        return self



class TaskUpdate(BaseModel):
    name: str
    task_date: date
    start_time: time
    end_time: time
    priority: str = "medium"

    @model_validator(mode="after")
    def check_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be later than start time.")

        if self.priority not in ["high", "medium", "low"]:
            raise ValueError("Priority must be high, medium, or low.")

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
