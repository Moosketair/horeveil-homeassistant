"""Expose one live native event entity for each Horéveil entry."""

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HoreveilConfigEntry
from .const import EVENT_RECEIVERS
from .realtime import EVENT_TYPES, RealtimeEvent


async def async_setup_entry(
    hass: HomeAssistant, entry: HoreveilConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([HoreveilEvents(entry)])


class HoreveilEvents(EventEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "realtime"
    _attr_event_types = list(EVENT_TYPES)

    def __init__(self, entry: HoreveilConfigEntry) -> None:
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_realtime"
        self._attr_translation_placeholders = {"receiver": entry.title}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        receivers = self.hass.data.setdefault(EVENT_RECEIVERS, {})
        receivers[self._entry_id] = self.async_publish

        @callback
        def unregister() -> None:
            if receivers.get(self._entry_id) == self.async_publish:
                receivers.pop(self._entry_id, None)

        self.async_on_remove(unregister)

    async def async_get_last_event_data(self) -> None:
        """Every platform load starts without an event."""
        return None

    @callback
    def async_publish(self, event: RealtimeEvent, delivery: str) -> None:
        self._trigger_event(event.event_type, event.attributes | {"delivery": delivery})
        self.async_write_ha_state()
