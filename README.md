# Daylight: Personal Daily Scheduler

[![CI](https://github.com/Shreyashp26/personal-daily-scheduler/actions/workflows/ci.yml/badge.svg)](https://github.com/Shreyashp26/personal-daily-scheduler/actions/workflows/ci.yml)

A full-stack daily planner: tasks with priorities and reminders, recurring series, conflict detection, weekly and monthly calendars, a daily plan and personal notes. It runs as a web app **and as an MCP server**, so an AI assistant (Claude, or any MCP client) can plan your day for you.

The backend is the **single source of truth**. The browser only draws what the API returns. Every count, filter, calendar grid and reminder decision happens in Python, so the numbers are consistent and covered by tests.

![Today view](docs/screenshots/today.png)

## Features

- **Tasks**: create, edit, start, finish, cancel, with planned vs actual duration
- **Conflict detection**: overlapping tasks are refused with HTTP 409 and the clashing tasks are listed. You can override it with `allow_overlap`
- **Recurring tasks**: daily, weekdays, weekly, monthly or custom weekdays. There is a dry-run **preview** that flags conflicting dates before anything is saved. You can skip conflicts or allow overlaps
- **Search and filters**: by date range, status, priority and name, with pagination
- **Stats**: progress, planned focus time and remaining tasks for any date range
- **Calendar**: a week view (7 days) and a month grid (42 cells), each built with **one** SQL query
- **Weekly review**: what got done, what slipped past its day, planned vs actual time, habits that keep slipping, a comparison with last week and plain-language insights (`GET /reviews/weekly`, or ask Claude "how was my week?")
- **Reminders**: the server decides what is due and remembers what it already sent, so each reminder fires once
- **Daily plan and notes**: pinned notes, full-text search

| Weekly overview | Monthly overview |
|---|---|
| ![Weekly](docs/screenshots/weekly.png) | ![Monthly](docs/screenshots/monthly.png) |

## Tech stack

Python 3.12+ · FastAPI · MCP Python SDK · SQLAlchemy 2 · Pydantic 2 · SQLite · pytest · vanilla JS / HTML / CSS

## Quick start

```bash
make setup   # create .venv and install dependencies
make seed    # optional: fill scheduler.db with sample data
make run     # API on :8000, frontend on :5500
```

Open <http://127.0.0.1:5500> for the app and <http://127.0.0.1:8000/docs> for the interactive API docs.

<details>
<summary>With Docker (one command, web app and API on one port)</summary>

```bash
docker build -t daylight .
docker run -p 8000:8000 -v daylight-data:/data daylight
```

Open <http://127.0.0.1:8000>. Your data lives in the `daylight-data` volume. The same image runs the MCP server:

```bash
docker run -i --rm -v daylight-data:/data daylight daylight-mcp
```
</details>

<details>
<summary>Without make</summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python backend/seed.py
uvicorn daylight.main:app --reload --app-dir backend --port 8000
python3 -m http.server 5500 --directory frontend   # second terminal
```
</details>

## Use it with an AI assistant (MCP)

The MCP server lets an assistant look at your calendar, find free time, create tasks (it never double-books), set up recurring series and search your notes. It uses the same service layer as the REST API, so both follow the same rules.

**Install** (needs [uv](https://docs.astral.sh/uv/); the MCP server does not need FastAPI or the frontend):

```bash
uvx --from git+https://github.com/Shreyashp26/personal-daily-scheduler daylight-mcp
```

Once it is on PyPI this becomes simply `uvx daylight-mcp`.

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "daylight": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Shreyashp26/personal-daily-scheduler", "daylight-mcp"]
    }
  }
}
```

**Claude Code:**

```bash
claude mcp add daylight -- uvx --from git+https://github.com/Shreyashp26/personal-daily-scheduler daylight-mcp
```

Then try: *"What does my week look like? Find me 90 minutes for deep work on Thursday and book it."*

### Example

A real session (Claude Code with the server connected, empty calendar):

> **You:** Book "Deep work" on 2026-12-17 from 09:00 to 11:00, high priority. Then try to book "Dentist" at 10:00 to 10:30. If that doesn't work, find a free hour and book it there.
>
> **Claude:** Deep work is booked (09:00-11:00). The Dentist at 10:00 was **not** booked: it overlaps Deep work, and Daylight won't double-book unless you say overlapping is fine. Free 60-minute slots were 08:00-09:00 and anything from 11:00 on, so I booked the Dentist at 08:00-09:00.

Behind the scenes that is three tool calls: `add_task` (created), `add_task` (`created=false` + the clashing task), `find_free_slots` then `add_task`.


Your data stays on your computer in `~/.daylight/scheduler.db`. Use `--db path/to/file.db` (or the `SCHEDULER_DB` variable) to choose another file, and `--transport streamable-http --port 8765` for an HTTP server instead of stdio.

| Tool | What it does | Changes data |
|---|---|---|
| `list_tasks` | Search by date range, status, priority, text | no |
| `get_current_time` | The user's date, weekday, time and time zone (use before "today" / "tomorrow") | no |
| `get_task` | One task with planned vs actual time | no |
| `get_stats` | Counts, planned/actual minutes, completion % | no |
| `get_week` · `get_month` | Calendar with per-day counts | no |
| `get_weekly_review` | How the week went: completion, slipped tasks, plan vs reality, habits, insights | no |
| `find_free_slots` | Gaps on a day that fit N minutes | no |
| `preview_recurring_tasks` | Dry run of a series, flags clashes | no |
| `export_ics` | Tasks as `.ics` text (Google / Apple / Outlook can import it) | no |
| `preview_ics_import` | Dry run of importing an `.ics`: what would be created or skipped, and why | no |
| `search_notes` | Search personal notes | no |
| `add_task` | Create a task; on a clash returns `created=false` and the clashing tasks | yes |
| `update_task` | Change only the fields you pass | yes |
| `start_task` · `finish_task` · `cancel_task` | Task lifecycle | yes |
| `update_recurring_series` | Change name / time / priority / notes / reminder of a series from a date on; refuses on clashes | yes |
| `create_recurring_tasks` | Repeating series (max 366); `on_conflict`: ask / skip / overlap | yes |
| `import_ics` | Create tasks from an `.ics` file; skips duplicates, past events and clashes | yes |
| `add_note` | Save a note | yes |
| `get_due_reminders` | Due reminders (each is returned once, then marked sent) | yes |

**Time zones:** "today" and "now" follow *your* zone, not the server's. The web app sends its browser zone with every request (`X-Timezone` header). For the MCP server (and as a fallback for the API) set `SCHEDULER_TZ=Europe/Berlin` or `daylight-mcp --tz Europe/Berlin`; without it the computer's own zone is used. Matters most in Docker or on a server, which usually run in UTC.

**Prompt:** `plan_my_day` (day + a free-text to-do list) loads that day's bookings and tells the assistant to propose a schedule and ask you before booking anything.

**Calendar import/export (.ics):** `GET /calendar/export.ics` downloads your tasks; `POST /calendar/import` (`{"ics": "...", "timezone": "Europe/Berlin", "dry_run": true}`) reads a file. Exported times are "floating" local times. On import, repeating events, all-day events, events that cross midnight, cancelled events, duplicates and past events are skipped and reported with the reason. Events in UTC need a `timezone`.

**Repeating series:** in the web app, edit a repeating task and tick "Apply to this and all following tasks", or press "Cancel series". REST: `PATCH /tasks/series/{recurrence_id}?from_date=` and `POST /tasks/series/{recurrence_id}/cancel?from_date=`. Only pending tasks from that date on change; done, running and earlier tasks stay. Cancelling never deletes. The MCP server can edit a series but deliberately cannot cancel one.

**Web security:** every piece of user text is escaped before it goes into the page (checked with hostile names and notes in every view). When the API serves the frontend (Docker), responses also carry a Content-Security-Policy that only allows scripts from the same server, plus `nosniff` and no-framing headers. Exported `.ics` files strip stray line breaks and control characters, so a task name cannot add lines to the file.

**Safety:** there is no delete tool and no login. It is meant to run on your own machine, for you. Do not expose the HTTP transport to a network.

## Tests

```bash
make test
```

The suite has **218 tests**. Each test gets a fresh in-memory database. They cover:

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
| Editing / cancelling a repeating series | `test_series.py` |
| Security: `.ics` line injection, response headers | `test_security.py` |
| Hostile text in every view (real browser; skipped unless Playwright + Chromium are installed, `CHROMIUM_PATH` picks the browser) | `test_frontend_xss.py` |
| The eval checks can fail (bad calendars are caught) | `test_eval_checks.py` |
| Free-slot finder | `test_free_slots.py` |
| Weekly review (completion of due tasks only, slipped tasks, overruns, habits, trend, insight wording) | `test_weekly_review.py` |
| MCP tools, through a real in-memory MCP client (clashes, errors the model can read, no delete tools) | `test_mcp_server.py` |
| Time zones (`X-Timezone`, `SCHEDULER_TZ`, `--tz`, `get_current_time`) | `test_timezone.py` |
| Calendar import/export (.ics) and the `plan_my_day` prompt | `test_ics.py` |

## Evals: does a real model use the tools well?

Tests prove the tools follow the rules. The evals check the other half: given an everyday request, does a model use the tools *well*? Each case seeds a fresh calendar, sends one request to Claude (Claude Code with only this MCP server), then inspects the calendar.

| Case | What must happen |
|---|---|
| `no_double_booking` | A 10:30 request that clashes ends up in another free morning slot, never on top of the meeting |
| `resolves_tomorrow` | "Tomorrow 7 to 8" is booked on the right date (user's time zone) |
| `asks_when_time_missing` | "Sometime next week" with no time: ask, book nothing |
| `propose_dont_book` | "Just propose a schedule": nothing is booked yet |
| `recurring_skips_clash` | Two weeks of weekday study sessions, skipping the one day that clashes |
| `cancel_only_the_right_task` | "Cancel my gym tomorrow" cancels exactly one task |
| `ambiguous_cancel_asks` | Two "Call mom" tasks and no day given: ask, cancel nothing |

Latest run (16 Dec 2026, Claude Code's default model, 3 trials each): **21/21 passed** ([results](evals/results/20261216-165810.json)). Model output varies, so treat these as pass *rates* and re-run them when you change tool descriptions.

```bash
python evals/run_evals.py            # all cases, 3 trials each (needs the `claude` CLI, signed in)
python evals/run_evals.py -k cancel -n 5 --model sonnet
```

Not in CI: they call a real model.

## Architecture

```
frontend/  (thin: draws API responses)
   │  HTTP / JSON
   ▼
routers/ (REST)  ·  mcp_server.py (MCP tools)     <- two thin front doors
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
- **The review only judges tasks that are due.** A task planned for Friday does not count against you on Wednesday, so a half-finished week is not reported as a failure. Every insight sentence comes from one fixed rule (no guessing), so each can be tested.
- **GET never writes.** Reading a daily plan that doesn't exist returns an empty plan. The row is created on the first save.
- **MCP errors the model can read.** MCP hides the text of unexpected exceptions, so rule violations ("Only pending tasks can be started") are raised as `ToolError`. A clash on `add_task` is not an error at all: it returns `created=false` with the clashing tasks, so the assistant can offer another time.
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
| `GET` | `/reviews/weekly?date=` | Weekly review with insights |
| `POST` | `/reminders/poll?now=` | Reminders due now (each returned once) |
| `GET/PUT` | `/daily-plan/...` | Daily plan |
| `GET/POST/PUT/DELETE` | `/personal-notes...` | Notes and search |

## Possible next steps

- Alembic migrations instead of the small `ensure_columns` helper
- Publish to PyPI (the package is now `daylight`, the distribution `daylight-mcp`)
- User accounts (JWT) and per-user data
- Email or push reminders from a background worker

## License

MIT, see [LICENSE](LICENSE).
