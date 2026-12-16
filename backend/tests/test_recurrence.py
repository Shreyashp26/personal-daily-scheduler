from datetime import date, timedelta

import pytest

from daylight.models.task import Task
from daylight.services.recurrence_service import (
    MAX_OCCURRENCES,
    generate_occurrence_dates,
)

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)


def recurring_body(**extra):
    body = {
        "name": "Series",
        "task_date": str(TOMORROW),
        "start_time": "09:00:00",
        "end_time": "10:00:00",
        "recurrence_frequency": "daily",
        "recurrence_count": 3,
    }
    body.update(extra)
    return body


# ---- guard rails ----------------------------------------------------------
def test_series_of_exactly_max_is_allowed(time_limit):
    with time_limit(5):
        dates = generate_occurrence_dates(TOMORROW, "daily", count=MAX_OCCURRENCES)

    assert len(dates) == MAX_OCCURRENCES


def test_series_over_max_raises_value_error(time_limit):
    with time_limit(5):
        with pytest.raises(ValueError):
            generate_occurrence_dates(TOMORROW, "daily", count=MAX_OCCURRENCES + 1)


def test_huge_count_fails_fast_instead_of_hanging(time_limit):
    with time_limit(2):
        with pytest.raises(ValueError):
            generate_occurrence_dates(TOMORROW, "daily", count=1_000_000_000)


def test_far_end_date_is_rejected(time_limit):
    end = TOMORROW + timedelta(days=5 * 365)

    with time_limit(5):
        with pytest.raises(ValueError):
            generate_occurrence_dates(TOMORROW, "daily", end_date=end)


def test_create_endpoint_answers_4xx_not_500(client, time_limit):
    with time_limit(5):
        response = client.post(
            "/tasks/recurring",
            json=recurring_body(recurrence_count=MAX_OCCURRENCES + 1),
        )

    assert response.status_code in (400, 422)


def test_schema_rejects_huge_count_with_422(client, time_limit):
    """Defence in depth: the request schema itself should cap the count."""
    with time_limit(5):
        response = client.post("/tasks/recurring/preview", json=recurring_body(recurrence_count=100000))

    assert response.status_code == 422


# ---- preview ---------------------------------------------------------------
def test_preview_lists_every_occurrence(client):
    response = client.post("/tasks/recurring/preview", json=recurring_body())

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["conflict_count"] == 0
    assert body["available_count"] == 3
    assert [o["index"] for o in body["occurrences"]] == [1, 2, 3]
    assert body["occurrences"][0]["date"] == str(TOMORROW)
    assert body["occurrences"][1]["date"] == str(TOMORROW + timedelta(days=1))
    assert all(o["has_conflict"] is False for o in body["occurrences"])


def test_preview_flags_conflicting_dates(client, make_task):
    day_two = TOMORROW + timedelta(days=1)
    make_task("Dentist", day_two, "09:30", "10:30")

    body = client.post("/tasks/recurring/preview", json=recurring_body()).json()

    assert body["conflict_count"] == 1
    assert body["available_count"] == 2
    second = body["occurrences"][1]
    assert second["has_conflict"] is True
    assert second["conflicts"][0]["task_name"] == "Dentist"
    assert second["conflicts"][0]["start_time"] == "09:30:00"


def test_preview_saves_nothing(client, db):
    response = client.post("/tasks/recurring/preview", json=recurring_body())

    assert response.status_code == 200
    assert db.query(Task).count() == 0


def test_preview_applies_the_same_validation_as_create(client):
    response = client.post(
        "/tasks/recurring/preview",
        json=recurring_body(start_time="10:00:00", end_time="09:00:00"),
    )

    assert response.status_code == 422


def test_preview_keeps_original_indexes_when_some_dates_conflict(client, make_task):
    make_task("Blocker", TOMORROW, "09:00", "10:00")

    body = client.post("/tasks/recurring/preview", json=recurring_body()).json()

    assert [o["index"] for o in body["occurrences"]] == [1, 2, 3]
    assert body["occurrences"][0]["has_conflict"] is True
