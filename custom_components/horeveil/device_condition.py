"""Native device conditions on the target times in a signed forecast."""

import probatio

from homeassistant.core import callback
from homeassistant.helpers.config_validation import DEVICE_CONDITION_BASE_SCHEMA
from homeassistant.helpers.selector import DurationSelector
from homeassistant.util import dt as dt_util

from . import advanced_automation as advanced
from .const import DOMAIN
from .device_trigger import _advanced_fields, _target

DEFAULT_WINDOW = {"hours": 8, "minutes": 0, "seconds": 0}
CONDITION_SCHEMA = DEVICE_CONDITION_BASE_SCHEMA.extend({
    probatio.Required("type"): probatio.In(advanced.CONDITION_TYPES),
    probatio.Optional("window", default=DEFAULT_WINDOW): lambda value: advanced.duration(
        value, maximum=90 * 86_400, minimum=1,
    ),
    **advanced.filters_schema(forecast=True),
})


async def async_get_conditions(hass, device_id):
    device, projection, scope = _target(hass, device_id)
    if scope is None or device.disabled or not any(advanced.forecasts(hass, projection, scope, dt_util.utcnow())):
        return []
    return [{"condition": "device", "domain": DOMAIN, "device_id": device_id, "type": kind,
             "window": DEFAULT_WINDOW.copy()}
            for kind in advanced.CONDITION_TYPES]


async def async_get_condition_capabilities(hass, config):
    _, projection, scope = _target(hass, config["device_id"])
    if scope is None:
        return {}
    fields = _advanced_fields(hass, projection, scope, config, forecast=True)
    fields[probatio.Required("window", default=DEFAULT_WINDOW)] = DurationSelector({
        "enable_day": True, "enable_second": True,
    })
    return {"extra_fields": probatio.Schema(fields)}


@callback
def async_condition_from_config(hass, config):
    @callback
    def check(hass, variables=None):
        device, projection, scope = _target(hass, config["device_id"])
        return scope is not None and not device.disabled and advanced.evaluate_window(
            hass, projection, scope, config, dt_util.utcnow(),
        )

    return check
