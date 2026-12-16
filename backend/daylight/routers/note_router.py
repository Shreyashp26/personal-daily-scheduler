from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from daylight.database import get_db
from daylight.models.note import DailyPlan, PersonalNote
from daylight.schemas.note import (
    DailyPlanSave,
    DailyPlanResponse,
    PersonalNoteCreate,
    PersonalNoteUpdate,
    PersonalNoteResponse,
)
from daylight.services import note_service

router = APIRouter(tags=["Notes"])


# Daily plan for a date. A GET never writes: when no plan exists yet we
# return an empty one, and the row is created on the first save (PUT).
@router.get("/daily-plan/{plan_date}", response_model=DailyPlanResponse)
def get_daily_plan(plan_date: date, db: Session = Depends(get_db)):
    plan = db.query(DailyPlan).filter(DailyPlan.plan_date == plan_date).first()

    if not plan:
        return DailyPlanResponse(id=None, plan_date=plan_date, content="")

    return plan


@router.put("/daily-plan", response_model=DailyPlanResponse)
def save_daily_plan(data: DailyPlanSave, db: Session = Depends(get_db)):
    plan = db.query(DailyPlan).filter(
        DailyPlan.plan_date == data.plan_date
    ).first()

    if plan:
        plan.content = data.content
    else:
        plan = DailyPlan(plan_date=data.plan_date, content=data.content)
        db.add(plan)

    db.commit()
    db.refresh(plan)
    return plan


# Personal notes
@router.get("/personal-notes", response_model=list[PersonalNoteResponse])
def get_personal_notes(db: Session = Depends(get_db)):
    return (
        db.query(PersonalNote)
        .order_by(PersonalNote.is_pinned.desc(), PersonalNote.updated_at.desc())
        .all()
    )


# Search notes by title or content
@router.get("/personal-notes/search", response_model=list[PersonalNoteResponse])
def search_personal_notes(
    q: str | None = None,
    limit: int | None = Query(None, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return note_service.search_notes(db, q=q, limit=limit)


@router.post("/personal-notes", response_model=PersonalNoteResponse)
def create_personal_note(data: PersonalNoteCreate, db: Session = Depends(get_db)):
    note = PersonalNote(
        title=data.title,
        content=data.content,
        is_pinned=data.is_pinned,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.put("/personal-notes/{note_id}", response_model=PersonalNoteResponse)
def update_personal_note(
    note_id: int,
    data: PersonalNoteUpdate,
    db: Session = Depends(get_db),
):
    note = db.query(PersonalNote).filter(PersonalNote.id == note_id).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")

    note.title = data.title
    note.content = data.content
    note.is_pinned = data.is_pinned

    db.commit()
    db.refresh(note)
    return note


@router.delete("/personal-notes/{note_id}")
def delete_personal_note(note_id: int, db: Session = Depends(get_db)):
    note = db.query(PersonalNote).filter(PersonalNote.id == note_id).first()

    if not note:
        raise HTTPException(status_code=404, detail="Note not found")

    db.delete(note)
    db.commit()
    return {"message": "Note deleted successfully"}
