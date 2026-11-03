from datetime import date, timedelta


def test_weekly_date_range_starts_monday():
    supplied_date = date(2026, 10, 29)  # Thursday

    start_date = supplied_date - timedelta(days=supplied_date.weekday())
    end_date = start_date + timedelta(days=6)

    assert start_date == date(2026, 10, 26)
    assert end_date == date(2026, 11, 1)