from app.models.task import Task
from datetime import date, datetime, time, timedelta

from app.repositories import task_repository
from app.schemas.task import TaskResponse, DailySummaryResponse, WeeklySummaryResponse



def validate_task_date(task_date: date):
    if task_date < date.today():
        raise ValueError("You cannot schedule tasks in the past.")
    
def calculate_duration(start: datetime, finish: datetime):
    duration = finish - start
    return round(duration.total_seconds() / 60, 2)


def get_actual_duration(task):
    if task.actual_started_at is None:
        return None

    if task.actual_finished_at is None:
        return None

    return calculate_duration(
        task.actual_started_at,
        task.actual_finished_at
    )

def get_planned_duration(task):
    planned_duration = (
        task.end_time.hour * 60
        + task.end_time.minute
        - task.start_time.hour * 60
        - task.start_time.minute
    )

    return planned_duration



def get_time_difference(task):
    planned = get_planned_duration(task)
    actual = get_actual_duration(task)

    if actual is None:
        return None

    return round(planned - actual, 2)


def build_task_response(task):
    response: TaskResponse = TaskResponse.model_validate(task)

    response.planned_duration_minutes = get_planned_duration(task)
    response.actual_duration_minutes = get_actual_duration(task)
    response.time_difference_minutes = get_time_difference(task)

    return response


from app.repositories import task_repository



def find_schedule_conflict(
    db,
    task_date,
    start_time,
    end_time,
    exclude_task_id=None
):
    active_tasks = task_repository.get_active_tasks(db)

    for task in active_tasks:

        # Skip the task currently being edited
        if task.id == exclude_task_id:
            continue

        # Only check tasks on the same date
        if task.task_date != task_date:
            continue

        # Check whether the time ranges overlap
        if start_time < task.end_time and end_time > task.start_time:
            return task

    return None



def get_daily_summary(db, task_date: date):
    tasks = task_repository.get_tasks_by_date(db, task_date)

    total_tasks = len(tasks)

    completed_tasks = sum(
        1 for task in tasks if task.status == "completed"
    )

    completion_percentage = (
    (completed_tasks / total_tasks) * 100
    if total_tasks > 0
    else 0
    )

    pending_tasks = sum(
        1 for task in tasks if task.status == "pending"
    )

    in_progress_tasks = sum(
        1 for task in tasks if task.status == "in_progress"
    )

    total_planned_duration = sum(
        get_planned_duration(task) for task in tasks
    )

    total_actual_duration = sum(
        get_actual_duration(task) or 0 for task in tasks
    )

    return DailySummaryResponse(
        task_date=task_date,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        total_planned_duration_minutes=total_planned_duration,
        completion_percentage=round(completion_percentage, 2),
        total_actual_duration_minutes=round(
            total_actual_duration, 2
        
        )
    )


def get_weekly_summary(db, start_date: date):
    start_date = start_date - timedelta(days=start_date.weekday())
    end_date = start_date + timedelta(days=6)

    tasks = task_repository.get_tasks_by_date_range(
        db,
        start_date,
        end_date
    )

    total_tasks = len(tasks)
    completed_tasks = sum(1 for task in tasks if task.status == "completed")
    pending_tasks = sum(1 for task in tasks if task.status == "pending")
    in_progress_tasks = sum(1 for task in tasks if task.status == "in_progress")
    cancelled_tasks = sum(1 for task in tasks if task.status == "cancelled")

    total_planned_duration = sum(
        get_planned_duration(task)
        for task in tasks
        if task.status != "cancelled"
    )

    total_actual_duration = sum(
        get_actual_duration(task) or 0
        for task in tasks
    )

    completion_percentage = (
        (completed_tasks / total_tasks) * 100
        if total_tasks > 0
        else 0
    )

    return WeeklySummaryResponse(
        start_date=start_date,
        end_date=end_date,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        in_progress_tasks=in_progress_tasks,
        cancelled_tasks=cancelled_tasks,
        total_planned_duration_minutes=total_planned_duration,
        total_actual_duration_minutes=round(total_actual_duration, 2),
        completion_percentage=round(completion_percentage, 2)
    )