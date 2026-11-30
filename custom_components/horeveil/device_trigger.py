"""Native Horéveil automation triggers and catalogue selectors."""

from collections import defaultdict

import probatio

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.core import HassJob, callback
from homeassistant.helpers import device_registry
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.selector import SelectSelector

from .catalog_devices import label_key, signal, unique_labels
from .const import CATALOG_ENTRIES, DOMAIN
from .realtime import ALARM_TYPES, EVENT_TYPES, event_uuid

ALL = "all"
_ATTRIBUTES = {"category": "category_id", "alarm": "alarm_id", "mode": "active_mode_id", "new_mode": "mode_id"}
_CATEGORY_TYPES = (*ALARM_TYPES, "mode_changed")
_COLLECTIONS = {"category": "categories", "alarm": "alarms", "mode": "modes", "new_mode": "modes"}


def _choice(value):
    if value == ALL:
        return value
    try:
        source, item = value.split("/")
        event_uuid(source)
        event_uuid(item)
    except (AttributeError, ValueError):
        raise probatio.Invalid("Invalid Horéveil reference") from None
    return value


TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend({
    probatio.Required("type"): probatio.In(EVENT_TYPES),
    **{probatio.Optional(field): _choice for field in _ATTRIBUTES},
})


def _target(hass, device_id):
    device = device_registry.async_get(hass).async_get(device_id)
    if device is None:
        return None, None, None
    projection = hass.data.get(CATALOG_ENTRIES, {}).get(device.config_entry_id)
    return device, projection, projection.scope(device) if projection is not None else None


def _fields(kind, category):
    if kind in ALARM_TYPES:
        fields = ("alarm", "mode")
    elif kind == "mode_changed":
        fields = ("new_mode",)
    else:
        return ()
    return ("category", *fields) if category is None else fields


async def async_get_triggers(hass, device_id):
    device, projection, scope = _target(hass, device_id)
    if scope is None or device.disabled:
        return []
    stream, category = scope
    if stream is not None:
        catalogue = projection.catalogs.get(stream)
        if catalogue is None or (category is not None and category not in catalogue.categories):
            return []
    return [{"platform": "device", "domain": DOMAIN, "device_id": device_id, "type": kind}
            for kind in (_CATEGORY_TYPES if category is not None else EVENT_TYPES)]


def _options(projection, field, scope):
    stream, category = scope
    kind = "mode" if field == "new_mode" else field
    labels = {}
    parents = {}
    for source, catalog in projection.catalogs.items():
        if stream is not None and source != stream:
            continue
        for item in getattr(catalog, _COLLECTIONS[field]).values():
            if category is not None and item.category_id != category:
                continue
            key = source, item.id
            labels[key] = projection.item_name(kind, item)
            if category is None and item.category_id is not None:
                parents[key] = projection.item_name("category", catalog.categories[item.category_id])

    def qualify(suffixes):
        groups = defaultdict(list)
        for key, label in labels.items():
            groups[label_key(label)].append(key)
        for group in groups.values():
            if len(group) < 2:
                continue
            suffix_by_key = {key: suffixes(key) for key in group}
            if len({label_key(suffix or "") for suffix in suffix_by_key.values()}) < 2:
                continue
            for key, suffix in suffix_by_key.items():
                if suffix:
                    labels[key] = f"{labels[key]} · {suffix}"

    qualify(parents.get)
    if stream is None and len(projection.catalogs) > 1:
        qualify(lambda key: projection.phone_name(key[0]))
    labels = unique_labels(labels, (projection.localized("Tous", "Any"),
                                    projection.localized("Indisponible", "Unavailable")))
    choices = [{"value": "/".join(key), "label": label} for key, label in labels.items()]
    return sorted(choices, key=lambda choice: (label_key(choice["label"]), choice["value"]))


async def async_get_trigger_capabilities(hass, config):
    _, projection, scope = _target(hass, config["device_id"])
    if scope is None:
        return {}
    fields = {}
    for field in _fields(config["type"], scope[1]):
        options = [{"value": ALL, "label": projection.localized("Tous", "Any")}]
        options.extend(_options(projection, field, scope))
        current = config.get(field)
        if current is not None and current not in {option["value"] for option in options}:
            try:
                _choice(current)
            except probatio.Invalid:
                continue
            options.append({"value": current, "label": projection.localized("Indisponible", "Unavailable")})
        fields[probatio.Optional(field, default=ALL)] = SelectSelector({"mode": "dropdown", "options": options})
    return {"extra_fields": probatio.Schema(fields)}


def _matches(projection, scope, config, event):
    if event.event_type != config["type"]:
        return False
    stream, category = scope
    catalogue = projection.catalogs.get(event.stream_id)
    if event.consent_generation is not None and not projection.current_generation(event):
        return False
    if stream is not None and (stream != event.stream_id or catalogue is None):
        return False
    data = event.attributes
    if category is not None and (category not in catalogue.categories or data.get("category_id") != category):
        return False
    fields = _fields(event.event_type, category)
    for field, attribute in _ATTRIBUTES.items():
        value = config.get(field, ALL)
        if value == ALL:
            continue
        item = data.get(attribute)
        if (field not in fields or catalogue is None or item is None
                or item not in getattr(catalogue, _COLLECTIONS[field]) or value != f"{event.stream_id}/{item}"):
            return False
    return True


async def async_attach_trigger(hass, config, action, trigger_info):
    registry = device_registry.async_get(hass)
    device = registry.async_get(config["device_id"])
    job = HassJob(action)

    @callback
    def accepted(event, delivery):
        target, projection, scope = _target(hass, config["device_id"])
        if scope is None or target.disabled or not _matches(projection, scope, config, event):
            return
        data = event.attributes
        hass.async_run_hass_job(job, {"trigger": trigger_info["trigger_data"] | {
            "platform": "device", "event_type": event.event_type, "event_id": event.event_id, "delivery": delivery,
            **{key: data[key] for key in _ATTRIBUTES.values() if key in data},
        }})

    return async_dispatcher_connect(hass, signal(device.config_entry_id), accepted)
