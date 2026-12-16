"""One place that knows what "today" and "now" mean.

Tasks are plain local dates and clock times, so "today" must be the user's
today, not the server's. Which time zone is used, first match wins:

1. the zone set for the current request (REST: the `X-Timezone` header, which
   the web app sends from the browser),
2. `SCHEDULER_TZ` (or `daylight-mcp --tz`), e.g. "Europe/Berlin",
3. this computer's own time zone.

An unknown zone name is an error for the setting and is ignored for a header.
"""
import os
from contextvars import ContextVar
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_request_zone: ContextVar[ZoneInfo | None] = ContextVar("request_zone", default=None)
_configured_zone: ZoneInfo | None = None


def parse_zone(name: str | None) -> ZoneInfo | None:
    """ZoneInfo for an IANA name, or None for empty. Raises ValueError if unknown."""
    if not name or not name.strip():
        return None
    try:
        return ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError(
            f"Unknown time zone {name!r}. Use a name like 'Europe/Berlin'."
        )


def configure(name: str | None) -> None:
    """Set the default zone (None goes back to SCHEDULER_TZ / this computer)."""
    global _configured_zone
    _configured_zone = parse_zone(name)


def set_request_zone(name: str | None):
    """Use `name` for the current request. Bad names are ignored. Returns a reset token."""
    try:
        zone = parse_zone(name)
    except ValueError:
        zone = None
    return _request_zone.set(zone)


def reset_request_zone(token) -> None:
    _request_zone.reset(token)


def current_zone() -> ZoneInfo | None:
    zone = _request_zone.get() or _configured_zone
    if zone is None:
        try:
            zone = parse_zone(os.environ.get("SCHEDULER_TZ"))
        except ValueError:
            zone = None
    return zone


def now() -> datetime:
    """Local date and time in the active zone, without tzinfo (like the database)."""
    zone = current_zone()
    if zone is None:
        return datetime.now()
    return datetime.now(zone).replace(tzinfo=None)


def today() -> date:
    return now().date()
