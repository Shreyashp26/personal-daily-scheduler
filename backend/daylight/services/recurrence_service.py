from calendar import monthrange
from datetime import date, timedelta

# A single series may never create more than this many occurrences.
MAX_OCCURRENCES = 366


def add_months(source_date: date, months: int) -> date:
    month_index = source_date.month - 1 + months
    year = source_date.year + month_index // 12
    month = month_index % 12 + 1

    last_day = monthrange(year, month)[1]
    day = min(source_date.day, last_day)

    return date(year, month, day)


def generate_occurrence_dates(
    start_date: date,
    frequency: str,
    interval: int = 1,
    recurrence_days: list[int] | None = None,
    end_date: date | None = None,
    count: int | None = None,
) -> list[date]:
    """Every date of a recurring series, in order.

    Raises ValueError as soon as the series would exceed MAX_OCCURRENCES,
    while generating (not afterwards), so a huge count or a far end date
    fails fast instead of freezing the server.
    """
    if interval < 1:
        raise ValueError("Interval must be at least 1")

    if count is not None and count > MAX_OCCURRENCES:
        raise ValueError(
            f"A recurring series can have at most {MAX_OCCURRENCES} occurrences."
        )

    dates = _LimitedList(MAX_OCCURRENCES)

    # Daily and weekdays recurrence
    if frequency in ["daily", "weekdays"]:
        current_date = start_date

        while True:
            if end_date and current_date > end_date:
                break

            if frequency == "daily" or current_date.weekday() < 5:
                dates.append(current_date)

                if count and len(dates) >= count:
                    break

            current_date += timedelta(days=interval)

    # Weekly recurrence: same weekday as the first occurrence
    elif frequency == "weekly":
        current_date = start_date
        weeks_added = 0

        while True:
            if end_date and current_date > end_date:
                break

            dates.append(current_date)

            if count and len(dates) >= count:
                break

            weeks_added += interval
            current_date = start_date + timedelta(weeks=weeks_added)

    # Monthly recurrence: same day of month, clamped for shorter months
    elif frequency == "monthly":
        month_offset = 0

        while True:
            current_date = add_months(start_date, month_offset)

            if end_date and current_date > end_date:
                break

            dates.append(current_date)

            if count and len(dates) >= count:
                break

            month_offset += interval

    # Custom weekdays, e.g. Monday, Wednesday, Friday
    elif frequency == "custom":
        if not recurrence_days:
            raise ValueError("Custom recurrence requires weekdays")

        current_date = start_date
        week_start = start_date - timedelta(days=start_date.weekday())

        while True:
            if end_date and current_date > end_date:
                break

            weeks_from_start = (current_date - week_start).days // 7
            active_week = weeks_from_start % interval == 0

            if active_week and current_date.weekday() in recurrence_days:
                dates.append(current_date)

                if count and len(dates) >= count:
                    break

            current_date += timedelta(days=1)

    else:
        raise ValueError("Unsupported recurrence frequency")

    return list(dates)


class _LimitedList(list):
    """A list that refuses to grow past `limit` items."""

    def __init__(self, limit: int):
        super().__init__()
        self.limit = limit

    def append(self, item):
        if len(self) >= self.limit:
            raise ValueError(
                f"A recurring series can have at most {self.limit} occurrences. "
                "Choose an earlier end date or a smaller count."
            )
        super().append(item)
