from datetime import date, time, timedelta

import pytest

from daylight.services.task_service import find_free_slots

DAY = date.today() + timedelta(days=1)


def slots(db, duration, **kwargs):
    return [
        (s["start_time"], s["end_time"])
        for s in find_free_slots(db, DAY, duration, **kwargs)
    ]


def test_empty_day_is_one_big_slot(db):
    assert slots(db, 30) == [("08:00", "20:00")]


def test_gaps_between_tasks(db, make_task):
    make_task("a", DAY, "09:00", "10:00")
    make_task("b", DAY, "12:00", "13:00")

    assert slots(db, 60) == [("08:00", "09:00"), ("10:00", "12:00"), ("13:00", "20:00")]


def test_gaps_shorter_than_the_task_are_left_out(db, make_task):
    make_task("a", DAY, "09:00", "10:00")
    make_task("b", DAY, "10:30", "11:30")

    # the 30-minute gap at 10:00 does not fit a 45-minute task
    assert ("10:00", "10:30") not in slots(db, 45)
    assert ("10:00", "10:30") in slots(db, 30)


def test_cancelled_and_completed_tasks_do_not_block(db, make_task):
    make_task("cancelled", DAY, "09:00", "10:00", status="cancelled")
    make_task("done", DAY, "10:00", "11:00", status="completed")

    assert slots(db, 60) == [("08:00", "20:00")]


def test_overlapping_tasks_do_not_create_negative_gaps(db, make_task):
    make_task("a", DAY, "09:00", "11:00")
    make_task("b", DAY, "10:00", "10:30")

    assert slots(db, 30) == [("08:00", "09:00"), ("11:00", "20:00")]


def test_tasks_outside_the_working_day_are_clamped(db, make_task):
    make_task("early", DAY, "06:00", "07:00")
    make_task("late", DAY, "21:00", "22:00")

    assert slots(db, 30) == [("08:00", "20:00")]


def test_custom_day_window(db, make_task):
    make_task("a", DAY, "13:00", "14:00")

    assert slots(db, 60, day_start=time(12, 0), day_end=time(15, 0)) == [
        ("12:00", "13:00"),
        ("14:00", "15:00"),
    ]


def test_nothing_fits(db, make_task):
    make_task("all day", DAY, "08:00", "20:00")

    assert slots(db, 15) == []


def test_bad_arguments_are_rejected(db):
    with pytest.raises(ValueError):
        find_free_slots(db, DAY, 0)

    with pytest.raises(ValueError):
        find_free_slots(db, DAY, 30, day_start=time(18, 0), day_end=time(9, 0))
