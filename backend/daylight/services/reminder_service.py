from datetime import datetime, timedelta
from math import ceil

from sqlalchemy.orm import Session

from daylight.repositories import task_repository
from daylight.schemas.reminder import DueReminder


def get_due_reminders(db: Session, now: datetime) -> list[DueReminder]:
    """Find reminders that are due at `now`, mark them as sent, return them.

    A reminder is due when the task is pending, has reminder_minutes, has not
    been sent yet, and  start - reminder_minutes <= now < start.

    `now` is the browser's local time, so the server never relies on its own
    clock or timezone. Marking the rows as sent is why this is a POST.
    """
    # Narrow down in SQL: yesterday..tomorrow covers reminders across midnight
    # (the longest reminder is 30 minutes).
    candidates = task_repository.get_reminder_candidates(
        db,
        date_from=(now - timedelta(days=1)).date(),
        date_to=(now + timedelta(days=1)).date(),
    )

    due_tasks = []
    reminders = []

    for task in candidates:
        start = datetime.combine(task.task_date, task.start_time)
        remind_at = start - timedelta(minutes=task.reminder_minutes)

        if not (remind_at <= now < start):
            continue

        # Round up: 9 min 30 s left reads as "10 minutes", never "0 minutes".
        minutes_left = ceil((start - now).total_seconds() / 60)

        due_tasks.append(task)
        reminders.append(
            DueReminder(
                task_id=task.id,
                task_name=task.name,
                task_date=task.task_date,
                start_time=task.start_time,
                reminder_minutes=task.reminder_minutes,
                minutes_until_start=minutes_left,
                message=f"{task.name} starts in {minutes_left} minutes.",
            )
        )

    if due_tasks:
        task_repository.mark_reminders_sent(db, due_tasks, now)

    return reminders
