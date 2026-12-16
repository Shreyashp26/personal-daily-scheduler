"""Weekly review: what got done, what slipped, and what to change.

Everything is calculated from the tasks themselves, with fixed rules (no
guessing), so the numbers and the insight sentences are easy to test.
The page, the REST endpoint and the MCP tool all use `get_weekly_review`.
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from daylight import clock
from daylight.models.task import Task
from daylight.repositories import task_repository
from daylight.schemas.review import (
    DayReview,
    HabitReview,
    Overrun,
    PriorityReview,
    SlippedTask,
    WeekComparison,
    WeeklyReviewResponse,
)
from daylight.services.calendar_service import week_bounds
from daylight.services.task_service import get_actual_duration, get_planned_duration

LOOKBACK_WEEKS = 3          # extra weeks used to spot habits that keep slipping
OVERRUN_GRACE_MINUTES = 5   # ignore tiny differences between plan and reality
OVERLOAD_MINUTES = 8 * 60   # a day with more than this planned is overloaded
HABIT_MIN_TIMES = 3         # a name needs this many tasks to count as a habit
MAX_ITEMS = 5


def _hm(minutes: float) -> str:
    minutes = round(minutes)
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest:02d}m" if hours else f"{rest}m"


def _percentage(part: int, whole: int) -> float:
    return round(part / whole * 100, 2) if whole else 0.0


def _active(tasks: list[Task]) -> list[Task]:
    return [task for task in tasks if task.status != "cancelled"]


def _due_stats(tasks: list[Task], today: date) -> tuple[int, int]:
    """(due tasks, completed due tasks): only tasks whose day has come."""
    due = [task for task in tasks if task.task_date <= today]
    return len(due), sum(1 for task in due if task.status == "completed")


def build_weekly_review(
    tasks: list[Task],
    start: date,
    today: date,
) -> WeeklyReviewResponse:
    """Build the review from tasks that cover (at least) the week and the weeks
    before it. `start` is the Monday of the week being reviewed."""
    end = start + timedelta(days=6)
    previous_start = start - timedelta(days=7)

    week_all = [t for t in tasks if start <= t.task_date <= end]
    week = _active(week_all)
    previous = _active([t for t in tasks if previous_start <= t.task_date < start])

    completed = [t for t in week if t.status == "completed"]
    due_tasks, completed_due = _due_stats(week, today)
    completion = _percentage(completed_due, due_tasks)

    # ---- per day ---------------------------------------------------------
    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        day_tasks = [t for t in week if t.task_date == day]
        days.append(
            DayReview(
                date=day,
                task_count=len(day_tasks),
                completed_count=sum(1 for t in day_tasks if t.status == "completed"),
                planned_minutes=sum(get_planned_duration(t) for t in day_tasks),
                actual_minutes=round(
                    sum(get_actual_duration(t) or 0 for t in day_tasks
                        if t.status == "completed"),
                    2,
                ),
            )
        )

    busiest = max(days, key=lambda d: d.planned_minutes)
    busiest_day = busiest.date if busiest.planned_minutes > 0 else None

    by_priority = [
        PriorityReview(
            priority=priority,
            total=sum(1 for t in week if t.priority == priority),
            completed=sum(
                1 for t in completed if t.priority == priority
            ),
        )
        for priority in ("high", "medium", "low")
    ]

    # ---- slipped tasks: their day passed and they are not done -----------
    slipped = sorted(
        (
            t for t in week
            if t.task_date < today and t.status in ("pending", "in_progress")
        ),
        key=lambda t: (t.task_date, t.start_time),
    )
    slipped_tasks = [
        SlippedTask(
            task_id=t.id,
            name=t.name,
            task_date=t.task_date,
            start_time=t.start_time,
            status=t.status,
            days_late=(today - t.task_date).days,
        )
        for t in slipped
    ]

    # ---- plan vs reality --------------------------------------------------
    timed = [(t, get_actual_duration(t)) for t in completed]
    timed = [(t, actual) for t, actual in timed if actual is not None]
    overruns = sorted(
        (
            Overrun(
                task_id=t.id,
                name=t.name,
                planned_minutes=get_planned_duration(t),
                actual_minutes=actual,
                difference_minutes=round(actual - get_planned_duration(t), 1),
            )
            for t, actual in timed
        ),
        key=lambda o: o.difference_minutes,
        reverse=True,
    )
    average_overrun = (
        round(sum(o.difference_minutes for o in overruns) / len(overruns), 1)
        if overruns else None
    )
    biggest_overruns = [
        o for o in overruns[:3] if o.difference_minutes > OVERRUN_GRACE_MINUTES
    ]

    # ---- habits that keep slipping (same name, several weeks) ------------
    by_name: dict[str, list[Task]] = defaultdict(list)
    for t in _active(tasks):
        if t.task_date <= min(end, today):
            by_name[t.name.strip().lower()].append(t)

    habits = []
    for name_tasks in by_name.values():
        done = sum(1 for t in name_tasks if t.status == "completed")
        in_this_week = any(start <= t.task_date <= end for t in name_tasks)
        if (
            in_this_week
            and len(name_tasks) >= HABIT_MIN_TIMES
            and done / len(name_tasks) < 0.5
        ):
            latest = max(name_tasks, key=lambda t: t.task_date)
            habits.append(
                HabitReview(
                    name=latest.name,
                    planned_times=len(name_tasks),
                    completed_times=done,
                )
            )
    habits.sort(key=lambda h: (h.completed_times / h.planned_times, -h.planned_times))
    habits_at_risk = habits[:MAX_ITEMS]

    # ---- compared with last week ------------------------------------------
    comparison = None
    if previous:
        previous_due, previous_done = _due_stats(previous, today)
        previous_pct = _percentage(previous_done, previous_due)
        comparison = WeekComparison(
            previous_start_date=previous_start,
            previous_completed_tasks=sum(1 for t in previous if t.status == "completed"),
            previous_due_tasks=previous_due,
            previous_completion_percentage=previous_pct,
            completion_change_points=round(completion - previous_pct, 2),
            planned_minutes_change=(
                sum(d.planned_minutes for d in days)
                - sum(get_planned_duration(t) for t in previous)
            ),
        )

    review = WeeklyReviewResponse(
        start_date=start,
        end_date=end,
        week_finished=end < today,
        total_tasks=len(week),
        due_tasks=due_tasks,
        completed_tasks=len(completed),
        cancelled_tasks=len(week_all) - len(week),
        completion_percentage=completion,
        planned_minutes=sum(d.planned_minutes for d in days),
        actual_minutes=round(sum(d.actual_minutes for d in days), 2),
        average_overrun_minutes=average_overrun,
        busiest_day=busiest_day,
        days=days,
        by_priority=by_priority,
        slipped_tasks=slipped_tasks[:10],
        biggest_overruns=biggest_overruns,
        habits_at_risk=habits_at_risk,
        vs_previous_week=comparison,
        insights=[],
    )
    review.insights = build_insights(review)
    return review


def build_insights(review: WeeklyReviewResponse) -> list[str]:
    """Plain-language takeaways. Every sentence comes from one fixed rule."""
    if review.total_tasks == 0:
        return ["Nothing was planned this week."]

    if review.due_tasks == 0:
        return ["This week has not started yet: nothing is due so far."]

    insights = []
    done, due = review.completed_tasks, review.due_tasks
    when = "this week" if review.week_finished else "so far this week"

    # 1. overall result
    if review.completion_percentage >= 80:
        insights.append(
            f"Strong week: {done} of {due} due tasks completed "
            f"({review.completion_percentage:g}%)."
        )
    elif review.completion_percentage < 50 and due >= 3:
        insights.append(
            f"Only {done} of {due} due tasks were completed {when} "
            f"({review.completion_percentage:g}%). Try planning fewer tasks."
        )
    else:
        insights.append(
            f"{done} of {due} due tasks completed {when} "
            f"({review.completion_percentage:g}%)."
        )

    # 2. slipped tasks
    if review.slipped_tasks:
        names = ", ".join(f"'{t.name}'" for t in review.slipped_tasks[:3])
        extra = len(review.slipped_tasks) - 3
        more = f" and {extra} more" if extra > 0 else ""
        insights.append(
            f"{len(review.slipped_tasks)} task(s) slipped past their day: "
            f"{names}{more}. Reschedule or cancel them."
        )

    # 3. estimates
    if review.average_overrun_minutes is not None:
        average = review.average_overrun_minutes
        if average > 10:
            insights.append(
                f"Tasks take longer than planned: {average:g} minutes over on "
                "average. Add buffer when planning."
            )
        elif average < -10:
            insights.append(
                f"You finish faster than planned: {abs(average):g} minutes "
                "under on average. You could plan more."
            )

    # 4. priorities
    high = next(p for p in review.by_priority if p.priority == "high")
    others_total = sum(p.total for p in review.by_priority if p.priority != "high")
    others_done = sum(p.completed for p in review.by_priority if p.priority != "high")
    if (
        high.total >= 2
        and others_total >= 2
        and high.completed / high.total < others_done / others_total - 0.15
    ):
        insights.append(
            f"High-priority tasks were finished less often ({high.completed} of "
            f"{high.total}) than the rest ({others_done} of {others_total})."
        )

    # 5. overloaded days
    overloaded = [d for d in review.days if d.planned_minutes > OVERLOAD_MINUTES]
    if overloaded:
        worst = max(overloaded, key=lambda d: d.planned_minutes)
        insights.append(
            f"{worst.date:%A} was overloaded: {_hm(worst.planned_minutes)} planned."
        )

    # 6. habits
    if review.habits_at_risk:
        habit = review.habits_at_risk[0]
        insights.append(
            f"'{habit.name}' keeps slipping: planned {habit.planned_times} times "
            f"in the last weeks, completed {habit.completed_times}."
        )

    # 7. trend
    comparison = review.vs_previous_week
    if comparison and comparison.previous_due_tasks > 0:
        change = comparison.completion_change_points
        if change >= 10:
            insights.append(f"Up {change:g} points on last week's completion rate.")
        elif change <= -10:
            insights.append(f"Down {abs(change):g} points on last week's completion rate.")

    return insights


def get_weekly_review(
    db: Session,
    ref_date: date,
    today: date | None = None,
) -> WeeklyReviewResponse:
    """Review of the Monday-to-Sunday week that contains `ref_date`."""
    today = today or clock.today()
    start, end = week_bounds(ref_date)

    # One query covers the week plus the weeks used for the comparison.
    tasks = task_repository.get_tasks_in_range(
        db, start - timedelta(days=7 * LOOKBACK_WEEKS), end
    )

    return build_weekly_review(tasks, start, today)
