from datetime import date, datetime, timedelta

TODAY = date.today()


def d(offset):
    return TODAY + timedelta(days=offset)


def test_empty_database_gives_zeros(client):
    response = client.get("/tasks/stats")

    assert response.status_code == 200
    body = response.json()
    assert body["total_tasks"] == 0
    assert body["remaining_tasks"] == 0
    assert body["planned_minutes"] == 0
    assert body["actual_minutes"] == 0
    assert body["completion_percentage"] == 0   # no ZeroDivisionError!


def test_counts_by_status(client, make_task):
    make_task("a", status="pending")
    make_task("b", status="pending")
    make_task("c", status="in_progress")
    make_task("d", status="completed")

    body = client.get("/tasks/stats").json()

    assert body["total_tasks"] == 4
    assert body["pending_tasks"] == 2
    assert body["in_progress_tasks"] == 1
    assert body["completed_tasks"] == 1
    assert body["remaining_tasks"] == 3
    assert body["completion_percentage"] == 25.0


def test_cancelled_tasks_are_not_counted_in_totals(client, make_task):
    make_task("a", status="pending", start="09:00", end="10:00")
    make_task("b", status="cancelled", start="10:00", end="12:00")

    body = client.get("/tasks/stats").json()

    assert body["total_tasks"] == 1
    assert body["cancelled_tasks"] == 1
    assert body["remaining_tasks"] == 1
    assert body["planned_minutes"] == 60


def test_planned_and_actual_minutes(client, make_task):
    started = datetime.combine(TODAY, datetime.min.time()).replace(hour=9)
    make_task("done", status="completed", start="09:00", end="10:00",
              actual_started_at=started,
              actual_finished_at=started + timedelta(minutes=45, seconds=30))
    make_task("todo", status="pending", start="11:00", end="11:30")

    body = client.get("/tasks/stats").json()

    assert body["planned_minutes"] == 90
    assert body["actual_minutes"] == 45.5


def test_percentage_is_rounded_to_two_decimals(client, make_task):
    make_task("a", status="completed")
    make_task("b")
    make_task("c")

    assert client.get("/tasks/stats").json()["completion_percentage"] == 33.33


def test_date_range_filters_the_numbers(client, make_task):
    make_task("yesterday", d(-1), status="completed")
    make_task("today", d(0))
    make_task("tomorrow", d(1))

    body = client.get(
        "/tasks/stats",
        params={"date_from": str(d(0)), "date_to": str(d(0))},
    ).json()

    assert body["total_tasks"] == 1
    assert body["completed_tasks"] == 0
    assert body["date_from"] == str(d(0))


def test_open_ended_range(client, make_task):
    make_task("yesterday", d(-1))
    make_task("today", d(0))
    make_task("tomorrow", d(1))

    upcoming = client.get("/tasks/stats", params={"date_from": str(d(1))}).json()

    assert upcoming["total_tasks"] == 1


def test_inverted_range_is_400(client):
    response = client.get(
        "/tasks/stats",
        params={"date_from": str(d(2)), "date_to": str(d(1))},
    )

    assert response.status_code == 400
