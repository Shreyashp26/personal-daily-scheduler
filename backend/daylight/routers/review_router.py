from datetime import date as Date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from daylight.database import get_db
from daylight.schemas.review import WeeklyReviewResponse
from daylight.services import review_service

router = APIRouter(prefix="/reviews", tags=["Reviews"])


@router.get("/weekly", response_model=WeeklyReviewResponse)
def weekly_review(date: Date, db: Session = Depends(get_db)):
    """Review of the week containing `date` (any day of that week)."""
    return review_service.get_weekly_review(db, date)
