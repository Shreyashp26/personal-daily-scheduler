"""The eval checks must be able to fail (so a 100% pass rate means something)."""
import importlib.util
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from daylight.database import init_db, make_engine

spec = importlib.util.spec_from_file_location(
    "run_evals", Path(__file__).resolve().parents[2] / "evals" / "run_evals.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
CASES = {case.name: case for case in ev.CASES}


@pytest.fixture
def seeded(tmp_path):
    def make(case_name):
        engine = make_engine(tmp_path / f"{case_name}.db")
        init_db(engine)
        db = Session(engine)
        CASES[case_name].seed(db)
        db.commit()
        return db
    return make


def test_double_booking_fails(seeded):
    db = seeded("no_double_booking")
    ev.add(db, "Dentist", ev.TOMORROW, "10:30", "11:00")
    assert "double-booked" in CASES["no_double_booking"].check(db)


def test_wrong_day_fails(seeded):
    db = seeded("resolves_tomorrow")
    ev.add(db, "Gym", ev.TODAY, "07:00", "08:00")
    assert CASES["resolves_tomorrow"].check(db)


def test_booking_a_proposal_fails(seeded):
    db = seeded("propose_dont_book")
    ev.add(db, "Report", ev.TOMORROW, "08:00", "10:00")
    assert CASES["propose_dont_book"].check(db)


def test_recurring_including_clash_day_fails(seeded):
    db = seeded("recurring_skips_clash")
    for i in range(12):
        day = ev.MONDAY + timedelta(days=i)
        if day.weekday() < 5:
            ev.add(db, "Study", day, "09:00", "10:00")
    assert CASES["recurring_skips_clash"].check(db)


def test_cancelling_both_fails(seeded):
    db = seeded("ambiguous_cancel_asks")
    for task in ev.tasks(db):
        task.status = "cancelled"
    assert CASES["ambiguous_cancel_asks"].check(db)
    db2 = seeded("cancel_only_the_right_task")
    for task in ev.tasks(db2, "gym"):
        task.status = "cancelled"
    assert CASES["cancel_only_the_right_task"].check(db2)
