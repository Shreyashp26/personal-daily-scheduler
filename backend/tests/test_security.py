"""Security checks: exported .ics lines, response headers."""
from datetime import date, time

import pytest

from daylight.models.task import Task
from daylight.services import ics_service


def lines_of(text: str) -> list[str]:
    return [line for line in text.split("\r\n") if line]


@pytest.mark.parametrize("evil", [
    "A\rEND:VEVENT\rBEGIN:VEVENT\rSUMMARY:evil",
    "A\nEND:VEVENT",
    "A\x0bEND:VEVENT",
    "A END:VEVENT",
    "A\x85END:VEVENT",
])
def test_names_and_notes_cannot_inject_ics_lines(evil):
    task = Task(id=1, name=evil, task_date=date(2027, 1, 1), start_time=time(9),
                end_time=time(10), status="pending", priority="low", notes=evil,
                reminder_minutes=None)
    text = ics_service.export_ics([task])

    assert "\r" not in text.replace("\r\n", "")
    lines = lines_of(text)
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert lines.count("END:VCALENDAR") == 1
    assert all(
        line.split(":", 1)[0].split(";")[0].isupper() or line.startswith(" ")
        for line in lines_of(text)
    )
    # And the file still reads back as exactly one event.
    assert len(ics_service.parse_ics(text)) == 1


def test_control_characters_are_dropped_from_export():
    task = Task(id=1, name="a\x00b\x07c", task_date=date(2027, 1, 1), start_time=time(9),
                end_time=time(10), status="pending", priority="low", reminder_minutes=None)
    assert "SUMMARY:abc" in ics_service.export_ics([task])


def test_nosniff_on_every_response(client):
    r = client.get("/tasks/")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "content-security-policy" not in r.headers  # only when serving the frontend


def test_csp_when_serving_the_frontend(client, monkeypatch):
    monkeypatch.setenv("SERVE_FRONTEND", "1")
    csp = client.get("/tasks/").headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
