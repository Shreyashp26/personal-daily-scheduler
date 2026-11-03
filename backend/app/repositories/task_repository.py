
from datetime import datetime, time, timedelta
from datetime import date
from sqlalchemy.orm import Session

from app.models.task import Task



def create_task(
    db: Session,
    name: str,
    task_date: date,
    start_time: time,
    end_time: time,
    priority: str = "medium"
):
    task = Task(
        name=name,
        task_date=task_date,
        start_time=start_time,
        end_time=end_time,
        priority=priority
        
    )

    db.add(task)
    db.commit()
    db.refresh(task)

    return task



def get_all_tasks(db: Session) -> list[Task]:
    return db.query(Task).order_by(Task.start_time).all()


def get_task_by_id(db: Session, task_id: int) -> Task | None:
    return db.query(Task).filter(Task.id == task_id).first()


def delete_task(db: Session, task: Task) -> None:
    db.delete(task)
    db.commit()


def start_task(db: Session, task: Task) -> Task:
    task.status = "in_progress"
    task.actual_started_at = datetime.now()

    db.commit()
    db.refresh(task)

    return task


def finish_task(db: Session, task: Task) -> Task:
    task.status = "completed" # type: ignore
    task.actual_finished_at = datetime.now() # type: ignore

    db.commit()
    db.refresh(task)

    return task


def get_active_tasks(db: Session) -> list[Task]:
    return db.query(Task).filter(
        Task.status.in_(["pending", "in_progress"])
    ).all()



def get_tasks_by_date(db: Session, task_date: date):
    return (
        db.query(Task)
        .filter(Task.task_date == task_date)
        .order_by(Task.start_time)
        .all()
    )



def update_task(
    db: Session,
    task: Task,
    name: str,
    task_date: date,
    start_time: time,
    end_time: time,
    priority: str = "medium"
):
    task.name = name
    task.task_date = task_date
    task.start_time = start_time
    task.end_time = end_time
    task.priority = priority

    db.commit()
    db.refresh(task)

    return task




def get_tasks_by_status(db: Session, status: str):
    return (
        db.query(Task)
        .filter(Task.status == status)
        .order_by(Task.task_date, Task.start_time)
        .all()
    )


def cancel_task(db: Session, task: Task):
    task.status = "cancelled"
    db.commit()
    db.refresh(task)
    return task


def get_tasks_by_date_range(db: Session, start_date: date, end_date: date):
    return (
        db.query(Task)
        .filter(Task.task_date >= start_date, Task.task_date <= end_date)
        .order_by(Task.task_date, Task.start_time)
        .all()
    )