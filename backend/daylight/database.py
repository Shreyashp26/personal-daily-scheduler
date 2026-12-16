import os
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

# By default the database file lives in the project root, no matter which
# folder you start uvicorn / pytest / seed.py from. Set SCHEDULER_DB to use
# another file (the MCP server defaults to ~/.daylight/scheduler.db).
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "scheduler.db"


def make_engine(db_path):
    return create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )


engine = make_engine(os.environ.get("SCHEDULER_DB") or DEFAULT_DB_PATH)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()

# Columns added after the first release. `create_all` never adds a column to
# a table that already exists, so they are registered here as well.
# (A bigger project would use Alembic migrations instead.)
EXTRA_COLUMNS = {
    "tasks": {
        "recurrence_id": "VARCHAR",
        "recurrence_frequency": "VARCHAR",
        "recurrence_interval": "INTEGER",
        "recurrence_days": "VARCHAR",
        "recurrence_end_date": "DATE",
        "recurrence_count": "INTEGER",
        "recurrence_index": "INTEGER",
        "reminder_sent_at": "DATETIME",
    },
}


def ensure_columns(bind, table_name: str, columns: dict[str, str]):
    """Add any missing columns to an existing SQLite table."""
    existing_columns = {
        column["name"] for column in inspect(bind).get_columns(table_name)
    }

    with bind.begin() as connection:
        for column_name, column_type in columns.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} ADD COLUMN "
                        f"{column_name} {column_type}"
                    )
                )


def init_db(bind=None):
    """Create missing tables and columns. Safe to call on every start."""
    from daylight.models import note, task  # noqa: F401  (registers the tables)

    bind = bind or engine
    Base.metadata.create_all(bind=bind)

    for table_name, columns in EXTRA_COLUMNS.items():
        ensure_columns(bind, table_name, columns)


def use_database(db_path):
    """Point the app at another SQLite file (used by the MCP server)."""
    global engine

    path = Path(db_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    engine = make_engine(path)
    SessionLocal.configure(bind=engine)
    init_db(engine)
    return engine


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
