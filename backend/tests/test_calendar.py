from datetime import date, time

from daylight.models.task import Task
from daylight.services import calendar_service as cs


def fake_task(day, start="09:00", end="10:00", status="pending", name="t"):
    """A Task object that is never saved - enough for the pure functions."""
    return Task(
        id=1, name=name, task_date=day, status=status, priority="medium",
        start_time=time.fromisoformat(start), end_time=time.fromisoformat(end),
    )


# ---- pure functions ----------------------------------------------------
def test_week_bounds_midweek():
    assert cs.week_bounds(date(2026, 11, 11)) == (date(2026, 11, 9), date(2026, 11, 15))


def test_week_bounds_monday_and_sunday():
    expected = (date(2026, 11, 9), date(2026, 11, 15))
    assert cs.week_bounds(date(2026, 11, 9)) == expected
    assert cs.week_bounds(date(2026, 11, 15)) == expected


def test_month_grid_when_month_starts_on_sunday():
    assert cs.month_grid_bounds(2026, 11) == (date(2026, 10, 26), date(2026, 12, 6))


def test_month_grid_when_month_starts_on_monday():
    assert cs.month_grid_bounds(2027, 2) == (date(2027, 2, 1), date(2027, 3, 14))


def test_group_tasks_by_date_sorts_by_start_time():
    a = fake_task(date(2026, 11, 9), "14:00", "15:00", name="afternoon")
    b = fake_task(date(2026, 11, 9), "08:00", "09:00", name="morning")
    c = fake_task(date(2026, 11, 10), name="other-day")

    groups = cs.group_tasks_by_date([a, b, c])

    assert [t.name for t in groups[date(2026, 11, 9)]] == ["morning", "afternoon"]
    assert [t.name for t in groups[date(2026, 11, 10)]] == ["other-day"]


def test_build_day_bucket_counts_and_ignores_cancelled():
    day = date(2026, 11, 9)
    tasks = [
        fake_task(day, "09:00", "10:00", "completed"),
        fake_task(day, "10:00", "10:30", "pending"),
        fake_task(day, "11:00", "15:00", "cancelled"),
    ]

    bucket = cs.build_day_bucket(day, tasks)

    assert bucket.task_count == 2
    assert bucket.completed_count == 1
    assert bucket.planned_minutes == 90
    assert len(bucket.tasks) == 2
    assert bucket.more_count == 0


def test_build_day_bucket_preview_limit_and_more_count():
    day = date(2026, 11, 9)
    tasks = [fake_task(day, f"{h:02d}:00", f"{h:02d}:30", name=f"t{h}") for h in range(8, 13)]

    bucket = cs.build_day_bucket(day, tasks, preview_limit=3)

    assert bucket.task_count == 5
    assert [t.name for t in bucket.tasks] == ["t8", "t9", "t10"]
    assert bucket.more_count == 2


def test_build_day_bucket_empty_day():
    bucket = cs.build_day_bucket(date(2026, 11, 9), [])

    assert bucket.task_count == 0
    assert bucket.tasks == []
    assert bucket.planned_minutes == 0


# ---- endpoints -----------------------------------------------------------
def test_week_endpoint_shape(client, make_task):
    make_task("mon", date(2026, 11, 9), "09:00", "10:00")
    make_task("wed", date(2026, 11, 11), "09:00", "11:00")

    body = client.get("/calendar/week", params={"date": "2026-11-12"}).json()

    assert body["start_date"] == "2026-11-09"
    assert body["end_date"] == "2026-11-15"
    assert [day["date"] for day in body["days"]][0] == "2026-11-09"
    assert len(body["days"]) == 7
    assert body["days"][0]["task_count"] == 1
    assert body["days"][2]["planned_minutes"] == 120
    assert body["days"][1]["task_count"] == 0


def test_week_endpoint_ignores_tasks_outside_the_week(client, make_task):
    make_task("before", date(2026, 11, 8))
    make_task("after", date(2026, 11, 16))

    body = client.get("/calendar/week", params={"date": "2026-11-12"}).json()

    assert sum(day["task_count"] for day in body["days"]) == 0


def test_month_endpoint_grid(client, make_task):
    make_task("in-month", date(2026, 11, 20))
    make_task("in-trailing-days", date(2026, 12, 2))

    body = client.get("/calendar/month", params={"year": 2026, "month": 11}).json()

    assert body["month_start"] == "2026-11-01"
    assert body["month_end"] == "2026-11-30"
    assert body["grid_start"] == "2026-10-26"
    assert body["grid_end"] == "2026-12-06"
    assert len(body["days"]) == 42

    flags = {day["date"]: day["in_current_month"] for day in body["days"]}
    assert flags["2026-10-31"] is False
    assert flags["2026-11-01"] is True
    assert flags["2026-11-30"] is True
    assert flags["2026-12-01"] is False

    counts = {day["date"]: day["task_count"] for day in body["days"]}
    assert counts["2026-11-20"] == 1
    assert counts["2026-12-02"] == 1


def test_month_preview_limit(client, make_task):
    for hour in range(8, 13):
        make_task(f"t{hour}", date(2026, 11, 3), f"{hour:02d}:00", f"{hour:02d}:30")

    body = client.get(
        "/calendar/month",
        params={"year": 2026, "month": 11, "preview_limit": 2},
    ).json()

    cell = next(day for day in body["days"] if day["date"] == "2026-11-03")
    assert cell["task_count"] == 5
    assert len(cell["tasks"]) == 2
    assert cell["more_count"] == 3


def test_invalid_month_is_422(client):
    assert client.get("/calendar/month", params={"year": 2026, "month": 13}).status_code == 422


def test_month_uses_few_queries_not_one_per_day(client, count_queries):
    with count_queries() as counter:
        response = client.get("/calendar/month", params={"year": 2026, "month": 11})

    assert response.status_code == 200
    assert counter.count <= 2, f"{counter.count} queries - did you query once per day?"
