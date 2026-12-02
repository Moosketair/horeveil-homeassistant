"""Read-only binary phone and category states."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .state_entities import StateEntity, register_state_platform

_PHONE = {"runtime": ("state_nap",), "absences": ("state_absence",)}
_CATEGORY = {"configuration": ("state_category_enabled", "state_mode_filtering"),
             "runtime": ("state_ringing", "state_snoozed")}


class StateBinarySensor(StateEntity, BinarySensorEntity):
    _platform = "binary_sensor"

    @property
    def is_on(self):
        return self._projection.read(self._stream, self._category, self._key)[1]


def _sensors(projection, stream, category, device, scope):
    mapping = _PHONE if category is None else _CATEGORY
    return [StateBinarySensor(projection, stream, category, device, key)
            for group, keys in mapping.items() if group in scope for key in keys]


async def async_setup_entry(hass, entry, async_add_entities):
    register_state_platform(hass, entry.entry_id, "binary_sensor", async_add_entities, _sensors)
