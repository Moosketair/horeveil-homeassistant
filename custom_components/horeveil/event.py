"""Expose live native events for a Horéveil entry and its catalogue categories."""

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import ChildDeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HoreveilConfigEntry
from .catalog_devices import CatalogDevices
from .const import CATALOG_ENTRIES, EVENT_RECEIVERS, PAIRING_RUNTIME
from .pairing import PairingError
from .realtime import ALARM_TYPES, EVENT_TYPES, RealtimeEvent


async def async_setup_entry(
    hass: HomeAssistant, entry: HoreveilConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    entity = HoreveilEvents(entry)
    projection = CatalogDevices(hass, entry, async_add_entities, entity, CategoryEvents)
    hass.data.setdefault(CATALOG_ENTRIES, {})[entry.entry_id] = projection
    hass.data.setdefault(EVENT_RECEIVERS, {})[entry.entry_id] = projection.publish
    async_add_entities([entity])
    runtime = hass.data.get(PAIRING_RUNTIME)
    if runtime is not None and runtime.universal:
        try:
            await runtime.registry.async_restore_event_catalogs(
                lambda active: runtime.events.async_restore_catalogs(entry.entry_id, active),
            )
        except (HomeAssistantError, OSError, PairingError):
            pass


class LiveEvents(EventEntity):
    _ready = False
    _last_stream = None
    _last_data = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._ready = True

    async def async_will_remove_from_hass(self) -> None:
        self._ready = False
        await super().async_will_remove_from_hass()

    async def async_get_last_event_data(self) -> None:
        """A platform load never replays a past event."""
        return None

    @property
    def state_attributes(self):
        # Privacy-only updates must not match a native event.received trigger.
        return {} if self._last_data is None else super().state_attributes

    @callback
    def forget(self, stream):
        if self._last_stream != stream or self._last_data is None:
            return
        self._last_data.clear()
        self._last_data = None
        self._last_stream = None
        if self._ready:
            self.async_write_ha_state()

    @callback
    def clear_presentation(self):
        self.forget(self._last_stream)

    @callback
    def set_available(self, available):
        if self._attr_available != available:
            self._attr_available = available
            if self._ready:
                self.async_write_ha_state()

    @callback
    def async_publish(self, event: RealtimeEvent, delivery: str) -> bool:
        if self._ready and self.available:
            self._last_stream = event.stream_id
            self._last_data = event.attributes | {"delivery": delivery}
            self._trigger_event(event.event_type, self._last_data)
            self.async_write_ha_state()
            return True
        return False


class HoreveilEvents(LiveEvents):
    _attr_has_entity_name = True
    _attr_translation_key = "realtime"
    _attr_event_types = list(EVENT_TYPES)

    def __init__(self, entry: HoreveilConfigEntry) -> None:
        self._attr_unique_id = f"{entry.entry_id}_realtime"
        self._attr_translation_placeholders = {"receiver": entry.title}


class CategoryEvents(LiveEvents):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_event_types = [*ALARM_TYPES, "mode_changed"]

    def __init__(self, unique_id, stream, category, device):
        self._attr_unique_id = unique_id
        self.entity_id = f"event.horeveil_{stream[:8]}_{category[:8]}"
        self._attr_device_info = ChildDeviceInfo(identifiers=device.identifiers, parent_device_id=device.parent_device_id)
