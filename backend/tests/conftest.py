"""Shared test fixtures.

Every test gets its own empty in-memory database, plus:
  client        - a FastAPI TestClient wired to that database
  db            - a SQLAlchemy session on the same database (to insert rows)
  make_task     - insert a Task row directly (skips API validation)
  make_note     - insert a PersonalNote row directly
  count_queries - counts SQL statements (to catch N+1 queries)
  time_limit    - fail a test that runs too long (catches infinite loops)
"""
import signal
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from daylight.database import Base, get_db
from daylight.main import app
from daylight.models.note import PersonalNote
from daylight.models.task import Task


@pytest.fixture
def engine():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    yield test_engine
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def session_factory(engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def client(session_factory):
    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


@pytest.fixture
def make_task(db):
    def _make_task(
        name="Task",
        task_date=None,
        start="09:00",
        end="10:00",
        status="pending",
        priority="medium",
        **extra,
    ):
        task = Task(
            name=name,
            task_date=task_date or date.today(),
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
            status=status,
            priority=priority,
            **extra,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    return _make_task


@pytest.fixture
def make_note(db):
    def _make_note(title="Note", content="", is_pinned=False, updated_at=None):
        note = PersonalNote(
            title=title,
            content=content,
            is_pinned=is_pinned,
            updated_at=updated_at or datetime.utcnow(),
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        return note

    return _make_note


@pytest.fixture
def count_queries(engine):
    """Usage:  with count_queries() as counter: ...;  counter.count"""

    class Counter:
        count = 0

    @contextmanager
    def _count():
        counter = Counter()

        def before(conn, cursor, statement, parameters, context, executemany):
            counter.count += 1

        event.listen(engine, "before_cursor_execute", before)
        try:
            yield counter
        finally:
            event.remove(engine, "before_cursor_execute", before)

    return _count


@contextmanager
def _time_limit(seconds):
    def handler(signum, frame):
        raise TimeoutError(
            f"Took longer than {seconds}s - is there an unbounded loop?"
        )

    previous = signal.signal(signal.SIGALRM, handler)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@pytest.fixture
def time_limit():
    return _time_limit


@pytest.fixture
def tomorrow():
    return date.today() + timedelta(days=1)
