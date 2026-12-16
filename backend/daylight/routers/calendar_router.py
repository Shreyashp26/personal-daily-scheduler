from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from daylight.database import get_db
from daylight.schemas.calendar import MonthCalendarResponse, WeekCalendarResponse
from daylight.repositories import task_repository
from daylight.services import calendar_service, ics_service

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


@router.get("/export.ics")
def export_calendar(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
):
    """Download tasks (optionally inside a date range) as an .ics file."""
    tasks = task_repository.get_tasks_in_range(db, date_from, date_to)
    return Response(
        content=ics_service.export_ics(tasks),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="daylight.ics"'},
    )


class IcsImportRequest(BaseModel):
    ics: str = Field(..., description="The text of the .ics file")
    timezone: str | None = Field(None, examples=["Europe/Berlin"])
    allow_overlap: bool = False
    dry_run: bool = False


@router.post("/import")
def import_calendar(body: IcsImportRequest, db: Session = Depends(get_db)):
    """Turn events of an .ics file into tasks (dry_run=true only previews)."""
    try:
        return ics_service.import_ics(
            db,
            body.ics,
            timezone=body.timezone,
            allow_overlap=body.allow_overlap,
            dry_run=body.dry_run,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
