"""Fill the database with sample data so every view has something to show.
Dates are relative to TODAY, so you can re-run it any day.

    python backend/seed.py

WARNING: this WIPES scheduler.db (tasks, notes, daily plans) first.
"""
import sys
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from daylight.database import Base, SessionLocal, engine  # noqa: E402
from daylight.models.note import DailyPlan, PersonalNote  # noqa: E402
from daylight.models.task import Task  # noqa: E402
import daylight.main  # noqa: E402,F401  (runs the table / column setup)


def at(hour: int, minute: int = 0) -> time:
    return time(hour, minute)


def main():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    today = date.today()
    day = lambda offset: today + timedelta(days=offset)  # noqa: E731

    db = SessionLocal()
    tasks: list[Task] = []

    def add(offset, name, start, end, status="pending", priority="medium",
            notes=None, reminder=None, **extra):
        task = Task(
            name=name, task_date=day(offset), start_time=start, end_time=end,
            status=status, priority=priority, notes=notes,
            reminder_minutes=reminder, **extra,
        )
        tasks.append(task)
        return task

    # ---- today -----------------------------------------------------------
    started = datetime.combine(today, at(8, 2))
    add(0, "Morning planning", at(8), at(8, 30), "completed", "medium",
        actual_started_at=started,
        actual_finished_at=started + timedelta(minutes=41))      # ran 11 min over
    add(0, "Deep work: quarterly report", at(9), at(11), "in_progress", "high",
        notes="Phones away. Outline first, then write.",
        actual_started_at=datetime.combine(today, at(9, 5)))
    add(0, "Team stand-up", at(11, 30), at(12), "pending", "medium", reminder=10)
    add(0, "Lunch walk", at(12, 30), at(13), "pending", "low")
    add(0, "Gym", at(18), at(19), "pending", "medium",
        notes="Leg day", reminder=15)
    add(0, "Call mum", at(18, 30), at(19), "pending", "high")   # overlaps Gym!
    add(0, "Dentist (cancelled)", at(15), at(16), "cancelled", "low")

    # ---- yesterday / past ------------------------------------------------
    for offset, name, mins_over in [(-1, "Inbox zero", -5), (-2, "Read chapter 4", 20)]:
        start = datetime.combine(day(offset), at(10))
        add(offset, name, at(10), at(11), "completed", "medium",
            actual_started_at=start,
            actual_finished_at=start + timedelta(minutes=60 + mins_over))
    add(-1, "Forgot to start this", at(14), at(15), "pending", "low")  # overdue

    # ---- upcoming --------------------------------------------------------
    add(1, "Reminder demo", at(9), at(9, 30), "pending", "high",
        notes="Has a 15-minute reminder, so a toast pops up at 08:45.", reminder=15)
    add(1, "Project sync", at(14), at(15), "pending", "medium")
    add(2, "Haircut", at(17), at(17, 45), "pending", "low")
    for hour in range(8, 13):                                     # busy day
        add(3, f"Study block {hour - 7}", at(hour), at(hour + 1), "pending", "medium")
    add(7, "Plan next week", at(16), at(17), "pending", "medium")
    add(12, "Passport appointment", at(10), at(11), "pending", "high", reminder=30)
    add(35, "Far-future task", at(9), at(10), "pending", "low")

    # ---- a weekly recurring series ---------------------------------------
    recurrence_id = str(uuid.uuid4())
    days_to_friday = (4 - today.weekday()) % 7
    first_friday = day(days_to_friday)
    for index in range(4):
        add((first_friday - today).days + 7 * index, "Weekly review",
            at(16), at(16, 45), "pending", "medium",
            recurrence_id=recurrence_id, recurrence_frequency="weekly",
            recurrence_interval=1, recurrence_count=4, recurrence_index=index + 1)

    db.add_all(tasks)

    # ---- notes + daily plan ----------------------------------------------
    db.add_all([
        PersonalNote(title="Groceries", content="Milk, eggs, spinach, coffee", is_pinned=True),
        PersonalNote(title="Book ideas", content="Atomic Habits, Deep Work, Four Thousand Weeks"),
        PersonalNote(title="Gym plan", content="Mon legs, Wed push, Fri pull", is_pinned=True),
        PersonalNote(title="Meeting notes", content="Ask about the budget and the deadline for the report"),
        PersonalNote(title="Gift ideas", content="Mum: scarf. Dad: coffee grinder."),
        PersonalNote(title="Random thought", content="Write the report outline before checking email."),
    ])
    db.add(DailyPlan(plan_date=today, content="1. Finish the report outline\n2. Gym\n3. Call mum"))

    db.commit()
    print(f"Seeded {len(tasks)} tasks, 6 notes and 1 daily plan into {engine.url}")
    db.close()


if __name__ == "__main__":
    main()
