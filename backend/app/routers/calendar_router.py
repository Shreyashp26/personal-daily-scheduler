from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.calendar import MonthCalendarResponse, WeekCalendarResponse
from app.services import calendar_service

router = APIRouter(prefix="/calendar", tags=["Calendar"])


@router.get("/week", response_model=WeekCalendarResponse)
def week_calendar(
    date: date,
    preview_limit: int = Query(3, ge=0, le=20),
    db: Session = Depends(get_db),
):
    """Any date inside the wanted week (the server finds Monday)."""
    return calendar_service.get_week(db, date, preview_limit)


@router.get("/month", response_model=MonthCalendarResponse)
def month_calendar(
    year: int = Query(..., ge=1970, le=2100),
    month: int = Query(..., ge=1, le=12),
    preview_limit: int = Query(3, ge=0, le=20),
    db: Session = Depends(get_db),
):
    return calendar_service.get_month(db, year, month, preview_limit)
