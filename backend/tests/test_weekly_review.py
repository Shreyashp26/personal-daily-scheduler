from datetime import date, datetime, time, timedelta

from daylight.models.task import Task
from daylight.services.review_service import build_weekly_review, get_weekly_review

MONDAY = date(2030, 1, 7)
AFTER_WEEK = date(2030, 1, 14)          # a later "today": the week is over
WEDNESDAY = date(2030, 1, 9)            # a "today" in the middle of the week
_ids = iter(range(1, 10_000))


def day(offset):
    return MONDAY + timedelta(days=offset)


def task(offset=0, start="09:00", end="10:00", status="pending", priority="medium",
         name="Task", actual=None):
    """An unsaved Task. `actual` = minutes it really took (completed tasks)."""
    started = finished = None
    if actual is not None:
        started = datetime.combine(day(offset), time(9, 0))
        finished = started + timedelta(minutes=actual)
    return Task(
        id=next(_ids), name=name, task_date=day(offset), status=status,
        priority=priority, start_time=time.fromisoformat(start),
        end_time=time.fromisoformat(end),
        actual_started_at=started, actual_finished_at=finished,
    )


def review(tasks, today=AFTER_WEEK):
    return build_weekly_review(tasks, MONDAY, today)


# ---- basics ------------------------------------------------------------------
def test_empty_week():
    result = review([])

    assert result.total_tasks == 0
    assert result.busiest_day is None
    assert len(result.days) == 7
    assert result.insights == ["Nothing was planned this week."]


def test_week_that_has_not_started_yet():
    result = review([task(2)], today=MONDAY - timedelta(days=3))

    assert result.total_tasks == 1 and result.due_tasks == 0
    assert result.completion_percentage == 0
    assert "not started" in result.insights[0]


def test_completion_only_counts_tasks_that_are_due():
    tasks = [
        task(0, status="completed"),   # Monday, done
        task(1),                       # Tuesday, still pending
        task(4),                       # Friday: not due yet on Wednesday
    ]

    result = review(tasks, today=WEDNESDAY)

    assert result.total_tasks == 3
    assert result.due_tasks == 2
    assert result.completion_percentage == 50.0
    assert result.week_finished is False


def test_cancelled_tasks_are_ignored_everywhere():
    result = review([task(0, status="completed"), task(1, status="cancelled")])

    assert result.total_tasks == 1
    assert result.cancelled_tasks == 1
    assert result.completion_percentage == 100.0
    assert result.slipped_tasks == []


def test_tasks_outside_the_week_do_not_count():
    result = review([task(-1), task(7), task(3, status="completed")])

    assert result.total_tasks == 1


def test_per_day_numbers_and_busiest_day():
    tasks = [
        task(0, "09:00", "10:00", "completed", actual=50),
        task(0, "11:00", "11:30"),
        task(2, "08:00", "12:00"),
    ]

    result = review(tasks)

    monday, tuesday, wednesday = result.days[0], result.days[1], result.days[2]
    assert (monday.task_count, monday.completed_count, monday.planned_minutes) == (2, 1, 90)
    assert monday.actual_minutes == 50
    assert tuesday.task_count == 0
    assert wednesday.planned_minutes == 240
    assert result.busiest_day == day(2)
    assert result.planned_minutes == 330


# ---- slipped tasks -----------------------------------------------------------
def test_slipped_tasks_are_listed_oldest_first():
    tasks = [task(3, name="late"), task(1, name="later", status="in_progress"),
             task(0, status="completed")]

    result = review(tasks)

    assert [t.name for t in result.slipped_tasks] == ["later", "late"]
    assert result.slipped_tasks[0].days_late == (AFTER_WEEK - day(1)).days
    assert "2 task(s) slipped" in " ".join(result.insights)


def test_a_task_due_today_has_not_slipped_yet():
    result = review([task(2)], today=day(2))

    assert result.slipped_tasks == []


# ---- plan vs reality -----------------------------------------------------------
def test_overruns_and_average():
    tasks = [
        task(0, "09:00", "10:00", "completed", actual=90, name="long"),   # +30
        task(1, "09:00", "10:00", "completed", actual=62, name="close"),  # +2 (ignored)
        task(2, "09:00", "10:00", "completed", actual=40, name="short"),  # -20
    ]

    result = review(tasks)

    assert result.average_overrun_minutes == 4.0
    assert [o.name for o in result.biggest_overruns] == ["long"]
    assert result.biggest_overruns[0].difference_minutes == 30


def test_consistent_overruns_produce_advice():
    tasks = [task(i, "09:00", "10:00", "completed", actual=80) for i in range(3)]

    assert any("Add buffer" in line for line in review(tasks).insights)


def test_consistently_finishing_early_produces_advice():
    tasks = [task(i, "09:00", "10:00", "completed", actual=30) for i in range(3)]

    assert any("plan more" in line for line in review(tasks).insights)


def test_no_timing_means_no_average():
    assert review([task(0, status="completed")]).average_overrun_minutes is None


# ---- insights --------------------------------------------------------------------
def test_strong_week():
    tasks = [task(i, status="completed") for i in range(5)]

    assert review(tasks).insights[0].startswith("Strong week: 5 of 5")


def test_eighty_percent_still_counts_as_strong():
    tasks = [task(i, status="completed") for i in range(4)] + [task(4)]

    assert review(tasks).insights[0].startswith("Strong week: 4 of 5")


def test_weak_week_suggests_planning_less():
    tasks = [task(0, status="completed")] + [task(i) for i in range(1, 5)]

    assert "Try planning fewer tasks" in review(tasks).insights[0]


def test_high_priority_neglected():
    tasks = [
        task(0, priority="high"), task(1, priority="high", status="completed"),
        task(2, priority="high"),
        task(3, status="completed"), task(4, status="completed"),
        task(5, status="completed", priority="low"),
    ]

    result = review(tasks)

    assert any("High-priority tasks were finished less often (1 of 3)" in line
               for line in result.insights)
    assert [(p.priority, p.total, p.completed) for p in result.by_priority] == [
        ("high", 3, 1), ("medium", 2, 2), ("low", 1, 1)]


def test_overloaded_day():
    tasks = [task(0, "06:00", "12:00"), task(0, "12:00", "15:00")]   # 9 hours

    assert "Monday was overloaded: 9h 00m planned." in review(tasks).insights


# ---- habits and the previous week --------------------------------------------------
def test_habit_that_keeps_slipping_is_found():
    tasks = [
        task(-14, name="Gym"), task(-7, name="gym", status="completed"), task(0, name=" Gym "),
        task(1, name="Reading"),                         # only once: not a habit
    ]

    result = review(tasks)

    assert [(h.planned_times, h.completed_times) for h in result.habits_at_risk] == [(3, 1)]
    assert "keeps slipping" in " ".join(result.insights)


def test_habit_done_most_of_the_time_is_fine():
    tasks = [task(-14, name="Gym", status="completed"),
             task(-7, name="Gym", status="completed"), task(0, name="Gym")]

    assert review(tasks).habits_at_risk == []


def test_habit_must_appear_in_the_reviewed_week():
    tasks = [task(-21, name="Gym"), task(-14, name="Gym"), task(-7, name="Gym")]

    assert review(tasks).habits_at_risk == []


def test_comparison_with_last_week():
    tasks = [
        task(-7, status="completed"), task(-6), task(-5), task(-4),      # last week: 25%
        task(0, status="completed"), task(1, status="completed"),         # this week: 100%
    ]

    result = review(tasks)

    assert result.vs_previous_week.previous_completion_percentage == 25.0
    assert result.vs_previous_week.completion_change_points == 75.0
    assert result.vs_previous_week.planned_minutes_change == 120 - 240
    assert "Up 75 points" in " ".join(result.insights)


def test_no_comparison_when_last_week_was_empty():
    assert review([task(0)]).vs_previous_week is None


# ---- through the database, REST and MCP -------------------------------------------------
PAST_MONDAY = date(2024, 1, 8)


def fill_past_week(make_task):
    make_task("Done", PAST_MONDAY, "09:00", "10:00", status="completed")
    make_task("Missed", PAST_MONDAY + timedelta(days=1), "09:00", "10:00")
    make_task("Old week", PAST_MONDAY - timedelta(days=7), "09:00", "10:00")


def test_service_reads_the_database(db, make_task):
    fill_past_week(make_task)

    result = get_weekly_review(db, PAST_MONDAY + timedelta(days=3), today=PAST_MONDAY + timedelta(days=9))

    assert result.start_date == PAST_MONDAY
    assert result.total_tasks == 2
    assert result.completion_percentage == 50.0
    assert result.vs_previous_week is not None


def test_rest_endpoint(client, make_task):
    fill_past_week(make_task)

    response = client.get("/reviews/weekly", params={"date": "2024-01-11"})

    assert response.status_code == 200
    body = response.json()
    assert body["start_date"] == "2024-01-08" and body["end_date"] == "2024-01-14"
    assert body["week_finished"] is True
    assert body["completed_tasks"] == 1
    assert len(body["days"]) == 7
    assert body["insights"]


def test_rest_endpoint_needs_a_date(client):
    assert client.get("/reviews/weekly").status_code == 422


def test_review_uses_few_queries(client, make_task, count_queries):
    fill_past_week(make_task)

    with count_queries() as counter:
        client.get("/reviews/weekly", params={"date": "2024-01-11"})

    assert counter.count <= 2
