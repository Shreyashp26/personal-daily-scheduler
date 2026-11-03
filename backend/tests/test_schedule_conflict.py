def has_time_conflict(
    new_start,
    new_end,
    existing_start,
    existing_end
):
    return new_start < existing_end and new_end > existing_start


def test_overlapping_tasks_conflict():
    assert has_time_conflict(
        10, 11,
        10.5, 12
    )


def test_adjacent_tasks_do_not_conflict():
    assert not has_time_conflict(
        10, 11,
        11, 12
    )


def test_non_overlapping_tasks_do_not_conflict():
    assert not has_time_conflict(
        10, 11,
        12, 13
    )