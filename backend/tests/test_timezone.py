"""'Today' follows the caller's time zone, not the server's."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from mcp.client.client import Client

import daylight.mcp_server as server
from daylight import clock


@pytest.fixture(autouse=True)
def reset_zone(monkeypatch):
    monkeypatch.delenv("SCHEDULER_TZ", raising=False)
    clock.configure(None)
    yield
    clock.configure(None)


def local_date(zone):
    return datetime.now(ZoneInfo(zone)).date()


# Kiritimati (UTC+14) and Pago Pago (UTC-11) are always on different dates.
EAST, WEST = "Pacific/Kiritimati", "Pacific/Pago_Pago"


def test_today_follows_configured_zone():
    clock.configure(EAST)
    assert clock.today() == local_date(EAST)
    clock.configure(WEST)
    assert clock.today() == local_date(WEST)
    assert local_date(EAST) != local_date(WEST)


def test_env_var_is_used_and_bad_value_falls_back(monkeypatch):
    monkeypatch.setenv("SCHEDULER_TZ", EAST)
    assert clock.today() == local_date(EAST)
    monkeypatch.setenv("SCHEDULER_TZ", "Nowhere/Land")
    assert clock.now() is not None  # no crash


def test_configure_rejects_unknown_zone():
    with pytest.raises(ValueError):
        clock.configure("Mars/Base")


def test_header_decides_what_is_the_past(client):
    ahead = local_date(EAST)  # a day ahead of the west
    behind = local_date(WEST)
    task = {"name": "Plan", "task_date": str(behind), "start_time": "09:00", "end_time": "10:00"}

    # For someone in the east, the west's date is yesterday: refused.
    refused = client.post("/tasks", json=task, headers={"X-Timezone": EAST})
    assert refused.status_code == 400 and "past" in refused.text

    # For someone in the west it is today: accepted.
    accepted = client.post("/tasks", json=task, headers={"X-Timezone": WEST})
    assert accepted.status_code in (200, 201), accepted.text
    assert ahead > behind


def test_bad_header_is_ignored(client):
    r = client.get("/tasks", headers={"X-Timezone": "Not/AZone"})
    assert r.status_code == 200


def test_header_does_not_leak_into_next_request(client):
    clock.configure(WEST)
    client.get("/tasks", headers={"X-Timezone": EAST})
    assert clock.today() == local_date(WEST)


def test_mcp_get_current_time(session_factory, monkeypatch):
    monkeypatch.setattr(server, "SessionLocal", session_factory)
    clock.configure(EAST)

    async def run():
        async with Client(server.mcp) as c:
            return await c.call_tool("get_current_time", {})

    out = asyncio.run(run()).structured_content
    assert out["timezone"] == EAST
    assert out["date"] == str(local_date(EAST))
    assert len(out["time"]) == 5


def test_main_rejects_bad_tz():
    with pytest.raises(SystemExit):
        server.main(["--tz", "Mars/Base", "--db", ":memory:"])
