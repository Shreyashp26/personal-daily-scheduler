from datetime import date, datetime
from pydantic import BaseModel, ConfigDict


class DailyPlanSave(BaseModel):
    plan_date: date
    content: str = ""


class DailyPlanResponse(BaseModel):
    id: int | None = None  # None until the plan is saved for the first time
    plan_date: date
    content: str
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class PersonalNoteCreate(BaseModel):
    title: str = "Untitled note"
    content: str = ""
    is_pinned: bool = False


class PersonalNoteUpdate(BaseModel):
    title: str
    content: str
    is_pinned: bool = False


class PersonalNoteResponse(BaseModel):
    id: int
    title: str
    content: str
    is_pinned: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)