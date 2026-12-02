"""Read-only occurrence calendars, one per shared category and phone."""

from bisect import bisect_left
from datetime import UTC

from homeassistant.components.calendar import CalendarEntity
from homeassistant.util import dt as dt_util

from .calendar_event import DISPLAY_DURATION, calendar_event
from .state_entities import StateEntity, register_state_platform


class CategoryCalendar(StateEntity, CalendarEntity):
    _platform = "calendar"
    _attr_supported_features = 0

    @property
    def available(self):
        phone = self._projection.phones.get(self._stream)
        return bool(phone and phone.forecast and self._category in phone.snapshot.categories)

    def _events(self, start, end=None):
        if not self.available or (end is not None and end <= start):
            return
        phone = self._projection.phones[self._stream]
        rows = phone.rows.get(self._category, ())
        index = bisect_left(rows, start - DISPLAY_DURATION, key=lambda row: row.sound_start)
        generic = "Réveil Horéveil" if self.hass.config.language == "fr" else "Horéveil alarm"
        for index in range(index, len(rows)):
            row = rows[index]
            if end is not None and row.sound_start >= end:
                break
            event = calendar_event(row.sound_start, row.name or generic,
                                   f"{phone.snapshot.installation_id}/{row.occurrence_id}")
            if event.end > start:
                yield event

    @property
    def event(self):
        return next(self._events(dt_util.utcnow()), None)

    async def async_get_events(self, hass, start_date, end_date):
        return list(self._events(start_date.astimezone(UTC), end_date.astimezone(UTC)))


def _calendars(projection, stream, category, device, scope):
    if category is None or "forecast" not in scope:
        return []
    return [CategoryCalendar(projection, stream, category, device, "state_category_calendar")]


def register_calendars(hass, entry_id, add):
    register_state_platform(hass, entry_id, "calendar", add, _calendars)
