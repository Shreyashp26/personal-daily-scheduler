# What changed in this version, and why

This is a study note, so you can explain every part of this project in an interview.

## 1. Business logic moved from the browser to the backend

**Before:** `app.js` filtered tasks, counted totals, built calendar grids and decided when to show reminders.
**After:** the frontend only calls the API and draws the result.

**Why:** you get one source of truth. The old frontend and backend disagreed about cancelled tasks. Logic in Python can be tested. Reminders no longer depend on a browser tab being open and awake.

## 2. New endpoints and how they work

| Endpoint | Key idea to explain |
|---|---|
| `GET /tasks/search` | Build the query step by step, adding a filter only when it's given. Order by date and start time *before* `offset`/`limit`, or the pages are random. Bad `status`/`priority` values give a 400 instead of a silent empty list. |
| `GET /tasks/stats` | Cancelled tasks are counted only in `cancelled_tasks`. Guard against dividing by zero. Open-ended ranges (`date_from` only) power "Upcoming". |
| `GET /calendar/week`, `/month` | Monday-first weeks (`weekday()`: Mon = 0). The month grid is always 42 cells. **One query** for the whole range, then grouped with `defaultdict(list)`. One query per day would be the N+1 problem: 42 round trips. |
| `POST /tasks/recurring/preview` | A dry run: list every date with its conflicts and save nothing. `index` follows the full series, so it matches `recurrence_index`. |
| `POST /reminders/poll` | Due when `start - reminder <= now < start`. Marks `reminder_sent_at`, so each reminder fires once (that's why it's POST, not GET). Editing a task resets it. Minutes are rounded **up**, so it never says "starts in 0 minutes". |

## 3. Bugs fixed

1. **500 when editing into a conflict.** The 409 response contained raw SQLAlchemy objects, which can't be turned into JSON. Now both create and update use the same `conflict_detail()` helper.
2. **Overdue tasks couldn't be edited.** "No past dates" was checked even when the date didn't change. Now it's checked only when the date changes.
3. **Conflict check loaded the whole table.** It now uses `get_active_tasks_on_date()`, which filters by date, status and excluded id in SQL.
4. **GET `/daily-plan/{date}` inserted rows.** A GET must be safe to repeat. Now it returns an empty plan, and the PUT creates the row.

## 4. Guard rails

- `recurrence_count=1_000_000_000` used to freeze the server. Now there are two layers:
  1. Pydantic `Field(le=366)` → 422 before any code runs.
  2. The generator raises `ValueError` the moment it would pass 366 dates (it doesn't build the list first). This also catches "daily for 5 years" set with an end date.
- Task names are trimmed, must not be blank, and are at most 120 characters (`StringConstraints`).

## 5. Refactors

- Around 100 lines of recurring-creation logic moved from the router to `task_service.create_recurring_tasks`. The router now only maps errors to HTTP codes (409 or 400). Saving goes through `task_repository.create_recurring_series` in **one commit**.
- `TaskCreate` and `TaskUpdate` were copy-pasted. They (and `RecurringTaskCreate`) now share a `TaskFields` base class. Priority is `Literal["high","medium","low"]` instead of manual `if` checks.

## 6. The migration trap (good interview story)

Adding `reminder_sent_at` to the model is not enough. `create_all()` never adds columns to an **existing** table, so the real app would crash with `no such column` while the tests (fresh in-memory DB) pass. The fix here is `ensure_columns()` in `main.py`. In a bigger project you'd use **Alembic**.

## 7. Clean-up

- Removed the exercise file, the practice status page, the fake clock and the "Level N" banners.
- The error banners still exist, but they now say what failed, in plain words.
- Tests were renamed by feature. The two old tests that only re-tested copied logic now test the real `find_schedule_conflicts` and `get_weekly_summary`.
- Pinned dependency versions. Added a `Makefile` (`make setup / seed / run / test`).
