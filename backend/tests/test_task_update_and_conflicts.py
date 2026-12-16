from datetime import date, timedelta

from daylight.repositories import task_repository

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)
YESTERDAY = TODAY - timedelta(days=1)


def task_body(name, day, start, end, **extra):
    return {
        "name": name,
        "task_date": str(day),
        "start_time": start,
        "end_time": end,
        **extra,
    }


# ---- editing a task into a conflict answers 409 with JSON details, not 500 ----
def test_update_into_conflict_returns_409_with_details(client):
    client.post("/tasks/", json=task_body("A", TOMORROW, "10:00:00", "11:00:00"))
    second = client.post("/tasks/", json=task_body("B", TOMORROW, "13:00:00", "14:00:00"))
    second_id = second.json()["id"]

    response = client.put(
        f"/tasks/{second_id}",
        json=task_body("B", TOMORROW, "10:30:00", "11:30:00"),
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["message"] == "Schedule conflict"
    assert detail["conflicts"][0]["task_name"] == "A"
    assert detail["conflicts"][0]["start_time"] == "10:00:00"


def test_update_into_conflict_with_allow_overlap_succeeds(client):
    client.post("/tasks/", json=task_body("A", TOMORROW, "10:00:00", "11:00:00"))
    second = client.post("/tasks/", json=task_body("B", TOMORROW, "13:00:00", "14:00:00"))
    second_id = second.json()["id"]

    response = client.put(
        f"/tasks/{second_id}",
        params={"allow_overlap": True},
        json=task_body("B", TOMORROW, "10:30:00", "11:30:00"),
    )

    assert response.status_code == 200


# ---- an overdue pending task can still be edited ----------------------------
def test_can_edit_notes_of_overdue_pending_task(client, make_task):
    task = make_task("overdue", YESTERDAY, "14:00", "15:00")

    response = client.put(
        f"/tasks/{task.id}",
        json=task_body("overdue", YESTERDAY, "14:00:00", "15:00:00", notes="updated"),
    )

    assert response.status_code == 200
    assert response.json()["notes"] == "updated"


def test_cannot_move_a_task_to_a_past_date(client, make_task):
    task = make_task("future", TOMORROW, "14:00", "15:00")

    response = client.put(
        f"/tasks/{task.id}",
        json=task_body("future", YESTERDAY, "14:00:00", "15:00:00"),
    )

    assert response.status_code == 400


# ---- the conflict check queries only the one date ---------------------------
def test_get_active_tasks_on_date_filters_in_sql(db, make_task):
    keep = make_task("keep", TOMORROW, status="pending")
    make_task("other-day", TODAY, status="pending")
    make_task("cancelled", TOMORROW, status="cancelled")
    make_task("done", TOMORROW, status="completed")
    in_progress = make_task("running", TOMORROW, "11:00", "12:00", status="in_progress")

    result = task_repository.get_active_tasks_on_date(db, TOMORROW)

    assert {t.id for t in result} == {keep.id, in_progress.id}


def test_get_active_tasks_on_date_can_exclude_one_task(db, make_task):
    first = make_task("first", TOMORROW)
    second = make_task("second", TOMORROW, "11:00", "12:00")

    result = task_repository.get_active_tasks_on_date(
        db, TOMORROW, exclude_task_id=first.id
    )

    assert [t.id for t in result] == [second.id]


def test_conflict_check_only_queries_the_one_date(client, make_task, count_queries):
    make_task("existing", TOMORROW, "10:00", "11:00")
    for offset in range(2, 30):
        make_task(f"other-{offset}", TODAY + timedelta(days=offset), "10:00", "11:00")

    with count_queries() as counter:
        response = client.post(
            "/tasks/", json=task_body("new", TOMORROW, "10:30:00", "11:30:00")
        )

    assert response.status_code == 409
    assert [c["task_name"] for c in response.json()["detail"]["conflicts"]] == ["existing"]
    assert counter.count <= 2
