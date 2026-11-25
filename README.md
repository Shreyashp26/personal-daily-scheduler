# Daylight: Personal Daily Scheduler

A full-stack daily planner: tasks with priorities and reminders, recurring series, conflict detection, weekly and monthly calendars, a daily plan and personal notes.

The backend is the **single source of truth**. The browser only draws what the API returns. Every count, filter, calendar grid and reminder decision happens in Python, so the numbers are consistent and covered by tests.

![Today view](docs/screenshots/today.png)

## Features

- **Tasks**: create, edit, start, finish, cancel, with planned vs actual duration
- **Conflict detection**: overlapping tasks are refused with HTTP 409 and the clashing tasks are listed. You can override it with `allow_overlap`
- **Recurring tasks**: daily, weekdays, weekly, monthly or custom weekdays. There is a dry-run **preview** that flags conflicting dates before anything is saved. You can skip conflicts or allow overlaps
- **Search and filters**: by date range, status, priority and name, with pagination
- **Stats**: progress, planned focus time and remaining tasks for any date range
- **Calendar**: a week view (7 days) and a month grid (42 cells), each built with **one** SQL query
- **Reminders**: the server decides what is due and remembers what it already sent, so each reminder fires once
- **Daily plan and notes**: pinned notes, full-text search

| Weekly overview | Monthly overview |
|---|---|
| ![Weekly](docs/screenshots/weekly.png) | ![Monthly](docs/screenshots/monthly.png) |

## Tech stack

Python 3.12+ · FastAPI · SQLAlchemy 2 · Pydantic 2 · SQLite · pytest · vanilla JS / HTML / CSS

## Quick start

```bash
make setup   # create .venv and install dependencies
make seed    # optional: fill scheduler.db with sample data
make run     # API on :8000, frontend on :5500
```

Open <http://127.0.0.1:5500> for the app and <http://127.0.0.1:8000/docs> for the interactive API docs.

<details>
<summary>Without make</summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python backend/seed.py
uvicorn app.main:app --reload --app-dir backend --port 8000
python3 -m http.server 5500 --directory frontend   # second terminal
```
</details>

## Tests

```bash
make test
```

The suite has **104 tests**. Each test gets a fresh in-memory database. They cover:

| Area | File |
|---|---|
| Task CRUD and lifecycle | `test_task_api.py` |
| Search, filters, pagination | `test_task_search.py` |
| Stats (cancelled tasks excluded, empty DB, open ranges) | `test_task_stats.py` |
| Calendar week and month grid (with a query-count check against N+1) | `test_calendar.py` |
| Editing, conflicts, overdue tasks | `test_task_update_and_conflicts.py`, `test_schedule_conflict.py` |
| Recurrence limits and preview (with timeouts against runaway loops) | `test_recurrence.py` |
| Recurring creation and input validation | `test_recurring_create_and_validation.py` |
| Reminders (window, once-only, across midnight, re-arm on edit) | `test_reminders.py` |
| Notes search, weekly summary | `test_notes_search.py`, `test_weekly_summary.py` |

## Architecture

```
frontend/  (thin: draws API responses)
   │  HTTP / JSON
   ▼
routers/       HTTP only: params, status codes, error mapping
   ▼
services/      business rules: validation, conflicts, recurrence, stats, reminders
   ▼
repositories/  SQL only (SQLAlchemy queries)
   ▼
SQLite (scheduler.db)
```

### Design decisions

- **Filtering happens in SQL, not Python.** The conflict check loads only active tasks on the one date it needs, not the whole table.
- **One query per calendar view.** The month grid fetches all 42 days at once and groups them in Python. A test fails if it ever does one query per day.
- **Recurring series are capped twice.** Pydantic rejects `recurrence_count > 366` with a 422. The generator also stops as soon as it passes the limit, so a far end date can't freeze the server.
- **Recurring creation is all or nothing.** Every date is checked before any row is written, and the series is saved in one commit.
- **Reminders use the client's clock.** The browser sends its local "now", which avoids server timezone bugs. Polling is a `POST` because it marks reminders as sent.
- **GET never writes.** Reading a daily plan that doesn't exist returns an empty plan. The row is created on the first save.
- **Shared request schema.** `TaskCreate`, `TaskUpdate` and `RecurringTaskCreate` inherit one `TaskFields` base with the trimmed name (1 to 120 chars), the `Literal` priority and the time validation.

## API overview

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/tasks/` | Create a task (409 on conflict) |
| `PUT` | `/tasks/{id}` | Edit a pending task |
| `PATCH` | `/tasks/{id}/start` · `/finish` · `/cancel` | Lifecycle |
| `GET` | `/tasks/search` | Filter by date range, status, priority, text |
| `GET` | `/tasks/stats` | Summary numbers for a date range |
| `POST` | `/tasks/recurring` | Create a recurring series |
| `POST` | `/tasks/recurring/preview` | Dry-run a series and list conflicts |
| `GET` | `/calendar/week` · `/calendar/month` | Calendar buckets |
| `POST` | `/reminders/poll?now=` | Reminders due now (each returned once) |
| `GET/PUT` | `/daily-plan/...` | Daily plan |
| `GET/POST/PUT/DELETE` | `/personal-notes...` | Notes and search |

## Possible next steps

- Alembic migrations instead of the small `ensure_columns` helper
- User accounts (JWT) and per-user data
- Email or push reminders from a background worker
- Docker image and CI with GitHub Actions
