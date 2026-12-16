"""Text and timestamp entities from the negotiated state projection."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory

from .state_entities import FORECAST_VALIDITY, StateEntity, register_state_platform

_PHONE = {"forecast": ("state_next_target", "state_next_name", "state_next_category"),
          "runtime": ("state_nap_phase", "state_nap_until"),
          "absences": ("state_absence_until", "state_next_absence")}
_CATEGORY = {"forecast": ("state_next_target", "state_next_sound", "state_next_name"),
             "configuration": ("state_selected_mode", "state_selected_mode_name"),
             "runtime": ("state_snooze_until",)}
_TIMESTAMPS = {"state_next_target", "state_next_sound", "state_snooze_until", "state_nap_until",
               "state_absence_until", "state_next_absence", "state_received_at", "state_forecast_until"}
_DIAGNOSTICS = ("state_received_at", "state_forecast_validity", "state_forecast_until")


class StateSensor(StateEntity, SensorEntity):
    _platform = "sensor"

    def __init__(self, projection, stream, category, device, key):
        super().__init__(projection, stream, category, device, key)
        if key in _DIAGNOSTICS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if key in _TIMESTAMPS:
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif key in {"state_forecast_validity", "card_forecast"}:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = FORECAST_VALIDITY
        elif key == "state_nap_phase":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["idle", "countdown", "ringing"]
        elif key == "state_selected_mode":
            self._attr_entity_registry_visible_default = False

    @property
    def native_value(self):
        return self._projection.read(self._stream, self._category, self._key)[1]


class CardForecastSensor(StateSensor):
    _unrecorded_attributes = frozenset({"horeveil_card_schema", "phone_name", "generated_at", "received_at",
                                        "forecast_until", "forecast_end", "categories", "coverage", "occurrences", "alarms"})


def _sensors(projection, stream, category, device, scope):
    mapping = _PHONE if category is None else _CATEGORY
    keys = [key for group, members in mapping.items() if group in scope for key in members]
    if category is None:
        keys.extend(("state_phone_name", *_DIAGNOSTICS))
    sensors = [StateSensor(projection, stream, category, device, key) for key in keys]
    if category is None:
        sensors.append(CardForecastSensor(projection, stream, None, device, "card_forecast"))
    return sensors


def register_sensors(hass, entry_id, add):
    register_state_platform(hass, entry_id, "sensor", add, _sensors)
