from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from daylight.database import get_db
from daylight.repositories import task_repository
from daylight.schemas.task import (
    DailySummaryResponse,
    RecurrencePreviewResponse,
    RecurringTaskCreate,
    SeriesCancelResult,
    SeriesUpdate,
    TaskCreate,
    TaskResponse,
    TaskStatsResponse,
    TaskUpdate,
    WeeklySummaryResponse,
)
from daylight.services import task_service
from daylight.services.task_service import (
    RecurringConflictError,
    ScheduleConflictError,
    TaskNotFoundError,
    build_task_response,
    find_schedule_conflicts,
    get_daily_summary,
    get_weekly_summary,
    to_conflict_info,
    validate_task_date,
)


def conflict_detail(conflicts) -> dict:
    """The 409 body for a single-task conflict (JSON-safe, never raw ORM rows)."""
    return {
        "message": "Schedule conflict",
        "conflicts": [
            to_conflict_info(task).model_dump(mode="json") for task in conflicts
        ],
    }


router = APIRouter(prefix="/tasks", tags=["Tasks"])


def call_service(function, *args):
    """Run a service function and translate its errors into HTTP errors."""
    try:
        return function(*args)
    except TaskNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ScheduleConflictError as error:
        raise HTTPException(status_code=409, detail=conflict_detail(error.conflicts))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


# CREATE TASK
@router.post("/", response_model=TaskResponse, status_code=201)
def create_task(
    task_data: TaskCreate,
    db: Session = Depends(get_db)
):
    return call_service(task_service.create_task, db, task_data)


# Route order matters: fixed paths ("/search", "/stats") must be declared
# BEFORE "/{task_id}", or FastAPI would try to read "search" as a task id.

# SEARCH / FILTER TASKS
@router.get("/search", response_model=list[TaskResponse])
def search_tasks(
    date_from: date | None = None,
    date_to: date | None = None,
    status: str | None = None,
    priority: str | None = None,
    q: str | None = None,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return task_service.search_tasks(
            db,
            date_from=date_from,
            date_to=date_to,
            status=status,
            priority=priority,
            q=q,
            limit=limit,
            offset=offset,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


# SUMMARY NUMBERS FOR ANY DATE RANGE
@router.get("/stats", response_model=TaskStatsResponse)
def task_stats(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=400,
            detail="date_from cannot be after date_to"
        )

    return task_service.get_task_stats(db, date_from, date_to)


# PREVIEW A RECURRING SERIES (dry run, nothing is saved)
@router.post("/recurring/preview", response_model=RecurrencePreviewResponse)
def preview_recurring_tasks(
    task_data: RecurringTaskCreate,
    db: Session = Depends(get_db),
):
    try:
        return task_service.preview_recurring_tasks(db, task_data)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/recurring", response_model=list[TaskResponse])
def create_recurring_tasks(
    task_data: RecurringTaskCreate,
    db: Session = Depends(get_db),
):
    try:
        return task_service.create_recurring_tasks(db, task_data)
    except RecurringConflictError as error:
        raise HTTPException(status_code=409, detail=error.detail)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


# EDIT / CANCEL THE UPCOMING TASKS OF A SERIES
# `from_date` (default: today) makes it "this and the following".
@router.patch("/series/{recurrence_id}", response_model=list[TaskResponse])
def update_series(
    recurrence_id: str,
    changes: SeriesUpdate,
    from_date: date | None = None,
    db: Session = Depends(get_db),
):
    try:
        return call_service(
            task_service.update_series, db, recurrence_id, changes, from_date
        )
    except RecurringConflictError as error:
        raise HTTPException(status_code=409, detail=error.detail)


@router.post("/series/{recurrence_id}/cancel", response_model=SeriesCancelResult)
def cancel_series(
    recurrence_id: str,
    from_date: date | None = None,
    db: Session = Depends(get_db),
):
    return call_service(task_service.cancel_series, db, recurrence_id, from_date)


# CANCEL TASK
@router.patch("/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(task_id: int, db: Session = Depends(get_db)):
    return call_service(task_service.cancel_task, db, task_id)


# WEEKLY SUMMARY
@router.get(
    "/weekly-summary/{start_date}",
    response_model=WeeklySummaryResponse
)
def weekly_summary(
    start_date: date,
    db: Session = Depends(get_db)
):
    return get_weekly_summary(db, start_date)

# GET ALL TASKS
@router.get("/", response_model=list[TaskResponse])
def get_tasks(db: Session = Depends(get_db)):
    tasks = task_repository.get_all_tasks(db)

    return [
        build_task_response(task)
        for task in tasks
    ]


# GET DAILY SUMMARY
@router.get("/summary/{task_date}", response_model=DailySummaryResponse)
def daily_summary(
    task_date: date,
    db: Session = Depends(get_db)
):
    return get_daily_summary(db, task_date)

# GET TASK BY ID
@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    return build_task_response(task)


# GET TASKS BY STATUS
@router.get("/status/{status}", response_model=list[TaskResponse])
def get_tasks_by_status(
    status: str,
    db: Session = Depends(get_db)
):
    allowed_statuses = ["pending", "in_progress", "completed", "cancelled"]

    if status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail="Invalid status. Use pending, in_progress or completed."
        )

    tasks = task_repository.get_tasks_by_status(db, status)

    return [
        build_task_response(task)
        for task in tasks
    ]


# UPDATE TASK
@router.put("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    task_data: TaskUpdate,
    allow_overlap: bool = False,
    db: Session = Depends(get_db)
):
    return call_service(
        task_service.update_task, db, task_id, task_data, allow_overlap
    )


@router.get("/date/{task_date}", response_model=list[TaskResponse])
def get_tasks_by_date(
    task_date: date,
    db: Session = Depends(get_db)
):
    tasks = task_repository.get_tasks_by_date(db, task_date)

    return [
        build_task_response(task)
        for task in tasks
    ]


# DELETE TASK
@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    task_repository.delete_task(db, task)

    return {
        "message": f"Task {task_id} deleted successfully"
    }


# START TASK
@router.patch("/{task_id}/start", response_model=TaskResponse)
def start_task(task_id: int, db: Session = Depends(get_db)):
    return call_service(task_service.start_task, db, task_id)


# FINISH TASK
@router.patch("/{task_id}/finish", response_model=TaskResponse)
def finish_task(task_id: int, db: Session = Depends(get_db)):
    return call_service(task_service.finish_task, db, task_id)
