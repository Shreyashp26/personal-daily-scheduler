from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from daylight.database import get_db
from daylight.schemas.reminder import DueReminder
from daylight.services import reminder_service

router = APIRouter(prefix="/reminders", tags=["Reminders"])


# Why POST and not GET? Polling this endpoint CHANGES data (it marks the
# reminders as sent). GET requests should be safe to repeat.
@router.post("/poll", response_model=list[DueReminder])
def poll_due_reminders(
    now: datetime,
    db: Session = Depends(get_db),
):
    """`now` is the browser's local time, e.g. 2026-11-09T08:45:00."""
    return reminder_service.get_due_reminders(db, now)
