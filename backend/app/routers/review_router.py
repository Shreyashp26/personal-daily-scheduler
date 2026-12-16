from datetime import date as Date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.review import WeeklyReviewResponse
from app.services import review_service

router = APIRouter(prefix="/reviews", tags=["Reviews"])


@router.get("/weekly", response_model=WeeklyReviewResponse)
def weekly_review(date: Date, db: Session = Depends(get_db)):
    """Review of the week containing `date` (any day of that week)."""
    return review_service.get_weekly_review(db, date)
