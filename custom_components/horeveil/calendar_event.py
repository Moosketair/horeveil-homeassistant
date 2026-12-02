"""Calendar event rendering shared by the global and per-category calendars."""

from bisect import bisect_left
from datetime import UTC, datetime, timedelta

from homeassistant.components.calendar import CalendarEvent
from homeassistant.util import dt as dt_util

DISPLAY_DURATION = timedelta(minutes=1)


def calendar_event(start: datetime, summary: str, uid: str, description: str | None = None) -> CalendarEvent:
    """Build a one-minute event while avoiding invalid local times at rollback."""
    end = start + min(DISPLAY_DURATION, datetime.max.replace(tzinfo=UTC) - start)
    local_start = dt_util.as_local(start)
    if dt_util.as_local(end) < local_start:
        # Core validates duration in local wall time. Stop just before a clock rollback.
        offset = local_start.utcoffset()
        microseconds = (end - start) // timedelta(microseconds=1)
        first_changed = bisect_left(
            range(microseconds + 1),
            True,
            key=lambda value: (
                dt_util.as_local(start + timedelta(microseconds=value)).utcoffset() != offset
            ),
        )
        end = start + timedelta(microseconds=max(0, first_changed - 1))
    return CalendarEvent(start=start, end=end, summary=summary, description=description, uid=uid)
