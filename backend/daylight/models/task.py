from datetime import date

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Integer,
    String,
    Time,
    Text,
)
from daylight import clock
from daylight.database import Base


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    task_date = Column(Date, nullable=False, default=clock.today)

    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)

    status = Column(String, default="pending", nullable=False)
    priority = Column(String, default="medium", nullable=False)
    reminder_minutes = Column(Integer, nullable=True, default=None)
    reminder_sent_at = Column(DateTime, nullable=True)

    actual_started_at = Column(DateTime, nullable=True)
    actual_finished_at = Column(DateTime, nullable=True)

    notes = Column(Text, nullable=True)

    # Recurring task fields
    recurrence_id = Column(String, nullable=True, index=True)
    recurrence_frequency = Column(String, nullable=True)
    recurrence_interval = Column(Integer, nullable=True, default=1)
    recurrence_days = Column(String, nullable=True)
    recurrence_end_date = Column(Date, nullable=True)
    recurrence_count = Column(Integer, nullable=True)
    recurrence_index = Column(Integer, nullable=True)
