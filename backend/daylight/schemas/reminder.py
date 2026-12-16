from datetime import date, time

from pydantic import BaseModel


class DueReminder(BaseModel):
    """One reminder that should be shown to the user right now."""
    task_id: int
    task_name: str
    task_date: date
    start_time: time
    reminder_minutes: int
    minutes_until_start: int
    message: str                    # e.g. "Gym starts in 15 minutes."
