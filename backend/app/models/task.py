from datetime import date

from sqlalchemy import Column, Date, DateTime, Integer, String, Time
from app.database import Base


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    task_date = Column(Date, nullable=False, default=date.today)

    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)

    status = Column(String, default="pending", nullable=False)
    priority = Column(String, default="medium", nullable=False)

    actual_started_at = Column(DateTime, nullable=True)
    actual_finished_at = Column(DateTime, nullable=True)