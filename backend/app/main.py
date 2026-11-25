from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.database import Base, engine
from app.models.task import Task
from app.models.note import DailyPlan, PersonalNote
from app.routers.task_router import router as task_router
from app.routers.note_router import router as note_router
from app.routers.calendar_router import router as calendar_router
from app.routers.reminder_router import router as reminder_router

Base.metadata.create_all(bind=engine)


def ensure_columns(table_name: str, columns: dict[str, str]):
    """Add any missing columns to an existing SQLite table.

    `create_all` only creates NEW tables. It never adds a column to a table
    that already exists, so when you add a column to a model you also have to
    add it to the real database. (A real project would use Alembic for this.)
    """
    existing_columns = {
        column["name"]
        for column in inspect(engine).get_columns(table_name)
    }

    with engine.begin() as connection:
        for column_name, column_type in columns.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} ADD COLUMN "
                        f"{column_name} {column_type}"
                    )
                )


ensure_columns("tasks", {
    "recurrence_id": "VARCHAR",
    "recurrence_frequency": "VARCHAR",
    "recurrence_interval": "INTEGER",
    "recurrence_days": "VARCHAR",
    "recurrence_end_date": "DATE",
    "recurrence_count": "INTEGER",
    "recurrence_index": "INTEGER",
    "reminder_sent_at": "DATETIME",
})

app = FastAPI(title="Personal Daily Scheduler")

app.add_middleware(
    CORSMiddleware,
    # Local development: any localhost port may call the API, so the
    # frontend can be served on 5500, 5501, ... without touching this file.
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(task_router)
app.include_router(note_router)
app.include_router(calendar_router)
app.include_router(reminder_router)


@app.get("/")
def home():
    return {"message": "Personal Daily Scheduler API is running!"}
