from datetime import date, timedelta

TODAY = date.today()


def d(offset):
    return TODAY + timedelta(days=offset)


def names(response):
    return [task["name"] for task in response.json()]


def test_no_filters_returns_everything_ordered_by_date_then_start(client, make_task):
    make_task("late-today", d(0), "15:00", "16:00")
    make_task("tomorrow", d(1), "08:00", "09:00")
    make_task("early-today", d(0), "07:00", "08:00")

    response = client.get("/tasks/search")

    assert response.status_code == 200
    assert names(response) == ["early-today", "late-today", "tomorrow"]


def test_response_has_computed_duration_fields(client, make_task):
    make_task("one hour", d(0), "09:00", "10:00")

    task = client.get("/tasks/search").json()[0]

    assert task["planned_duration_minutes"] == 60


def test_date_range_is_inclusive(client, make_task):
    for offset in (-1, 0, 1, 2):
        make_task(f"day{offset}", d(offset))

    response = client.get(
        "/tasks/search",
        params={"date_from": str(d(0)), "date_to": str(d(1))},
    )

    assert sorted(names(response)) == ["day0", "day1"]


def test_date_from_only_and_date_to_only(client, make_task):
    for offset in (-1, 0, 1):
        make_task(f"day{offset}", d(offset))

    only_from = client.get("/tasks/search", params={"date_from": str(d(1))})
    only_to = client.get("/tasks/search", params={"date_to": str(d(-1))})

    assert names(only_from) == ["day1"]
    assert names(only_to) == ["day-1"]


def test_status_filter(client, make_task):
    make_task("a", status="pending")
    make_task("b", status="completed")
    make_task("c", status="cancelled")

    assert names(client.get("/tasks/search", params={"status": "completed"})) == ["b"]
    assert names(client.get("/tasks/search", params={"status": "cancelled"})) == ["c"]


def test_priority_filter(client, make_task):
    make_task("a", priority="high")
    make_task("b", priority="low")

    assert names(client.get("/tasks/search", params={"priority": "high"})) == ["a"]


def test_name_search_is_case_insensitive_contains(client, make_task):
    make_task("Write REPORT outline")
    make_task("Gym")

    response = client.get("/tasks/search", params={"q": "report"})

    assert names(response) == ["Write REPORT outline"]


def test_blank_q_is_ignored(client, make_task):
    make_task("a")
    make_task("b")

    assert len(client.get("/tasks/search", params={"q": "  "}).json()) == 2


def test_filters_combine_with_and(client, make_task):
    make_task("report high today", d(0), priority="high")
    make_task("report low today", d(0), priority="low")
    make_task("report high tomorrow", d(1), priority="high")

    response = client.get(
        "/tasks/search",
        params={
            "q": "report",
            "priority": "high",
            "date_from": str(d(0)),
            "date_to": str(d(0)),
        },
    )

    assert names(response) == ["report high today"]


def test_invalid_status_is_400(client):
    response = client.get("/tasks/search", params={"status": "nonsense"})

    assert response.status_code == 400


def test_invalid_priority_is_400(client):
    response = client.get("/tasks/search", params={"priority": "urgent"})

    assert response.status_code == 400


def test_date_from_after_date_to_is_400(client):
    response = client.get(
        "/tasks/search",
        params={"date_from": str(d(2)), "date_to": str(d(1))},
    )

    assert response.status_code == 400


def test_limit_and_offset_page_through_ordered_results(client, make_task):
    for i in range(5):
        make_task(f"t{i}", d(i))

    first = client.get("/tasks/search", params={"limit": 2, "offset": 0})
    second = client.get("/tasks/search", params={"limit": 2, "offset": 2})

    assert names(first) == ["t0", "t1"]
    assert names(second) == ["t2", "t3"]
