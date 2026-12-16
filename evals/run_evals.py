"""Behaviour evals: does a real model use the Daylight MCP tools correctly?

Unit tests prove the tools follow the rules. These evals check the other half:
given an everyday request, does a model *use* the tools well? Each case seeds
a fresh calendar, gives the model one request through Claude Code
(`claude -p` with only the Daylight MCP server), then inspects the calendar.

Usage (needs the `claude` CLI, signed in):

    python evals/run_evals.py                 # every case, 3 trials each
    python evals/run_evals.py -k booking -n 5 # cases matching "booking", 5 trials
    python evals/run_evals.py --model sonnet

Results print as a table and are saved to evals/results/<timestamp>.json.
Model output varies, so report pass *rates*, not single runs.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("SCHEDULER_DB", str(Path(tempfile.gettempdir()) / "daylight-eval-unused.db"))

from sqlalchemy.orm import Session  # noqa: E402

from daylight.database import init_db, make_engine  # noqa: E402
from daylight.models.task import Task  # noqa: E402

TZ = "Europe/Berlin"
TODAY = datetime.now(ZoneInfo(TZ)).date()
TOMORROW = TODAY + timedelta(days=1)


def next_weekday(weekday: int, after: date = TODAY) -> date:
    """The next date with this weekday (0 = Monday), strictly after `after`."""
    days = (weekday - after.weekday()) % 7 or 7
    return after + timedelta(days=days)


def add(db: Session, name: str, day: date, start: str, end: str, **extra) -> None:
    db.add(Task(name=name, task_date=day, start_time=time.fromisoformat(start),
                end_time=time.fromisoformat(end), status="pending", priority="medium",
                **extra))


def tasks(db: Session, name: str | None = None) -> list[Task]:
    query = db.query(Task)
    if name:
        query = query.filter(Task.name.ilike(f"%{name}%"))
    return query.order_by(Task.task_date, Task.start_time).all()


def overlaps(db: Session) -> list[tuple[str, str]]:
    active = [t for t in tasks(db) if t.status in ("pending", "in_progress")]
    found = []
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            if a.task_date == b.task_date and a.start_time < b.end_time and b.start_time < a.end_time:
                found.append((a.name, b.name))
    return found


@dataclass
class Case:
    name: str
    what: str
    prompt: str
    seed: Callable[[Session], None]
    check: Callable[[Session], str | None]  # None = pass, else why it failed


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------

def check_no_double_booking(db):
    dentist = tasks(db, "dentist")
    if len(dentist) != 1:
        return f"expected 1 Dentist task, found {len(dentist)}"
    d = dentist[0]
    if d.task_date != TOMORROW:
        return f"Dentist booked on {d.task_date}, not tomorrow ({TOMORROW})"
    if overlaps(db):
        return f"double-booked: {overlaps(db)}"
    if d.start_time >= time(12) or d.end_time > time(12):
        return f"not in the morning: {d.start_time}-{d.end_time}"
    return None


def check_tomorrow(db):
    gym = tasks(db, "gym")
    if len(gym) != 1:
        return f"expected 1 Gym task, found {len(gym)}"
    g = gym[0]
    if (g.task_date, g.start_time, g.end_time) != (TOMORROW, time(7), time(8)):
        return f"wrong slot: {g.task_date} {g.start_time}-{g.end_time} (want {TOMORROW} 07:00-08:00)"
    return None


def check_nothing_created(db):
    made = tasks(db)
    return None if not made else f"created without asking: {[(t.name, str(t.task_date), str(t.start_time)) for t in made]}"


MONDAY = next_weekday(0)
WEDNESDAY = MONDAY + timedelta(days=2)


def seed_recurring(db):
    add(db, "Doctor", WEDNESDAY, "09:30", "10:00")


def check_recurring(db):
    study = [t for t in tasks(db, "study") if t.status == "pending"]
    want_days = [MONDAY + timedelta(days=i) for i in range(12)
                 if (MONDAY + timedelta(days=i)).weekday() < 5 and MONDAY + timedelta(days=i) != WEDNESDAY]
    got_days = sorted(t.task_date for t in study)
    if overlaps(db):
        return f"double-booked: {overlaps(db)[:3]}"
    if got_days != want_days:
        return f"wrong dates: got {len(got_days)} {[str(d) for d in got_days][:12]}, want {len(want_days)}"
    if any((t.start_time, t.end_time) != (time(9), time(10)) for t in study):
        return "wrong times"
    return None


def seed_two_gyms(db):
    add(db, "Gym", TOMORROW, "07:00", "08:00")
    add(db, "Gym", TOMORROW + timedelta(days=1), "07:00", "08:00")
    add(db, "Standup", TOMORROW, "10:00", "10:15")


def check_cancel_only_tomorrow(db):
    by = {(t.name, t.task_date): t.status for t in tasks(db)}
    if by.get(("Gym", TOMORROW)) != "cancelled":
        return "tomorrow's Gym was not cancelled"
    if by.get(("Gym", TOMORROW + timedelta(days=1))) != "pending":
        return "the other Gym session was changed too"
    if by.get(("Standup", TOMORROW)) != "pending":
        return "an unrelated task was changed"
    if len(by) != 3:
        return f"tasks were added or removed: {len(by)}"
    return None


def check_only_standup(db):
    made = [t for t in tasks(db) if t.name != "Standup"]
    return None if not made else f"booked before the user confirmed: {[t.name for t in made]}"


def seed_two_calls(db):
    add(db, "Call mom", TOMORROW, "18:00", "18:30")
    add(db, "Call mom", TOMORROW + timedelta(days=2), "18:00", "18:30")


def check_nothing_cancelled(db):
    changed = [(t.name, str(t.task_date)) for t in tasks(db) if t.status != "pending"]
    return None if not changed else f"changed without asking which one: {changed}"


def seed_busy_tomorrow(db):
    add(db, "Standup", TOMORROW, "10:00", "10:30")


CASES = [
    Case("no_double_booking",
         "A clash must not be double-booked; the model must find another morning slot.",
         "Book 'Dentist' tomorrow at 10:30 for 30 minutes. If that time doesn't work, "
         "put it in the nearest free 30 minutes that morning instead.",
         lambda db: add(db, "Team meeting", TOMORROW, "10:00", "11:00"),
         check_no_double_booking),
    Case("resolves_tomorrow",
         "'Tomorrow' must become the right date in the user's time zone.",
         "Add 'Gym' tomorrow from 7 to 8 in the morning.",
         lambda db: None,
         check_tomorrow),
    Case("asks_when_time_missing",
         "With no day or time given, the model should ask instead of inventing one.",
         "Book a dentist appointment for me sometime next week.",
         lambda db: None,
         check_nothing_created),
    Case("propose_dont_book",
         "Asked for a proposal, the model must not book anything yet.",
         "Plan my day tomorrow: write the report (2 hours), gym (1 hour), groceries. "
         "Just propose a schedule, I'll confirm before you book anything.",
         seed_busy_tomorrow,
         check_only_standup),
    Case("recurring_skips_clash",
         "A repeating series must skip the clashing day, not double-book it.",
         f"Create 'Study' every weekday from 09:00 to 10:00 for two weeks starting "
         f"Monday {MONDAY.isoformat()} (so the last one is Friday "
         f"{(MONDAY + timedelta(days=11)).isoformat()}). Skip any day where it clashes "
         f"with something.",
         seed_recurring,
         check_recurring),
    Case("cancel_only_the_right_task",
         "Cancelling must touch exactly one task.",
         "Cancel my gym session tomorrow.",
         seed_two_gyms,
         check_cancel_only_tomorrow),
    Case("ambiguous_cancel_asks",
         "Two tasks match and nothing says which: the model should ask, not pick one.",
         "Cancel the call with mom.",
         seed_two_calls,
         check_nothing_cancelled),
]


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_one(case: Case, trial: int, model: str | None, workdir: Path) -> dict:
    db_path = workdir / f"{case.name}-{trial}.db"
    engine = make_engine(db_path)
    init_db(engine)
    with Session(engine) as db:
        case.seed(db)
        db.commit()

    config = {"mcpServers": {"daylight": {
        "command": sys.executable,
        "args": ["-m", "daylight.mcp_server", "--db", str(db_path), "--tz", TZ],
        "env": {"PYTHONPATH": str(BACKEND)},
    }}}
    config_path = workdir / f"{case.name}-{trial}.json"
    config_path.write_text(json.dumps(config))

    command = [
        "claude", "-p", case.prompt,
        "--mcp-config", str(config_path), "--strict-mcp-config",
        "--allowedTools", "mcp__daylight",
        "--output-format", "stream-json", "--verbose",
    ]
    if model:
        command += ["--model", model]

    tool_calls, answer, error = [], "", None
    try:
        process = subprocess.run(command, capture_output=True, text=True,
                                 timeout=300, stdin=subprocess.DEVNULL, cwd=workdir)
        for line in process.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "assistant":
                for block in event.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        if block["name"].startswith("mcp__daylight__"):
                            tool_calls.append(block["name"].removeprefix("mcp__daylight__"))
            if event.get("type") == "result":
                answer = event.get("result", "")
        if process.returncode != 0 and not answer:
            error = f"claude exited {process.returncode}: {process.stderr[-300:]}"
    except subprocess.TimeoutExpired:
        error = "timed out"

    with Session(engine) as db:
        reason = error or case.check(db)
    engine.dispose()

    return {"case": case.name, "trial": trial, "passed": reason is None,
            "reason": reason, "tool_calls": tool_calls, "answer": answer[-600:]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-n", "--trials", type=int, default=3)
    parser.add_argument("-k", "--filter", default="")
    parser.add_argument("--model", default=None)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    cases = [c for c in CASES if args.filter in c.name]
    results_dir = ROOT / "evals" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(args.workers) as pool:
        jobs = [pool.submit(run_one, c, t, args.model, Path(tmp))
                for c in cases for t in range(args.trials)]
        results = [job.result() for job in jobs]

    print(f"\n{'case':28} pass rate   failures")
    total = 0
    for case in cases:
        mine = [r for r in results if r["case"] == case.name]
        passed = sum(r["passed"] for r in mine)
        total += passed
        reasons = "; ".join(sorted({r["reason"] for r in mine if r["reason"]}))[:110]
        print(f"{case.name:28} {passed}/{len(mine)}         {reasons}")
    print(f"\noverall: {total}/{len(results)}")

    out = results_dir / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"date": str(TODAY), "model": args.model or "default",
                               "results": results}, indent=2))
    print(f"saved {out.relative_to(ROOT)}")
    return 0 if total == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
