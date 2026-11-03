
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import date
from app.database import get_db
from app.repositories import task_repository
from app.schemas.task import (
    TaskCreate,
    TaskUpdate,
    TaskResponse,
    DailySummaryResponse,
    WeeklySummaryResponse
)
from app.services.task_service import (
    build_task_response,
    find_schedule_conflict,
    get_daily_summary,
    get_weekly_summary,
    validate_task_date
)


router = APIRouter(prefix="/tasks", tags=["Tasks"])


# CREATE TASK
@router.post("/", response_model=TaskResponse, status_code=201)
def create_task(
    task_data: TaskCreate,
    db: Session = Depends(get_db)
):
    try:
        validate_task_date(task_data.task_date)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


    conflicting_task = find_schedule_conflict(
        db,
        task_data.task_date,
        task_data.start_time,
        task_data.end_time
    )

    if conflicting_task:
        raise HTTPException(
            status_code=409,
            detail=f"Schedule conflict with '{conflicting_task.name}'"
        )

    task = task_repository.create_task(
        db=db,
        priority=task_data.priority,
        name=task_data.name,
        task_date=task_data.task_date,
        start_time=task_data.start_time,
        end_time=task_data.end_time
    )

    return build_task_response(task)


# CANCEL TASK
@router.patch("/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    task_id: int,
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    if task.status not in ["pending", "in_progress"]:
        raise HTTPException(
            status_code=400,
            detail="Only pending or in-progress tasks can be cancelled"
        )

    task = task_repository.cancel_task(db, task)

    return build_task_response(task)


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
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    try:
        validate_task_date(task_data.task_date)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    if task.status != "pending":
        raise HTTPException(
            status_code=400,
            detail="Only pending tasks can be updated"
        )

    conflicting_task = find_schedule_conflict(
        db,
        task_data.task_date,
        task_data.start_time,
        task_data.end_time,
        exclude_task_id=task_id
    )

    if conflicting_task:
        raise HTTPException(
            status_code=409,
            detail=f"Schedule conflict with '{conflicting_task.name}'"
        )

    updated_task = task_repository.update_task(
        db=db,
        task=task,
        priority=task_data.priority,
        name=task_data.name,
        task_date=task_data.task_date,
        start_time=task_data.start_time,
        end_time=task_data.end_time
    )

    return build_task_response(updated_task)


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
def start_task(
    task_id: int,
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    if task.status != "pending":
        raise HTTPException(
            status_code=400,
            detail="Only pending tasks can be started"
        )

    if task.task_date > date.today():
        raise HTTPException(
            status_code=400,
            detail="You cannot start a task scheduled for a future date"
        )

    task = task_repository.start_task(db, task)

    return build_task_response(task)


# FINISH TASK
@router.patch("/{task_id}/finish", response_model=TaskResponse)
def finish_task(
    task_id: int,
    db: Session = Depends(get_db)
):
    task = task_repository.get_task_by_id(db, task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found"
        )

    if task.status != "in_progress":
        raise HTTPException(
            status_code=400,
            detail="Only in-progress tasks can be finished"
        )

    task = task_repository.finish_task(db, task)

    return build_task_response(task)
