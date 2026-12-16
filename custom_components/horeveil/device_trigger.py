"""Native Horéveil automation triggers and catalogue selectors."""

from collections import defaultdict
from dataclasses import dataclass

import probatio

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.core import HassJob, callback
from homeassistant.helpers import device_registry
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.selector import SelectSelector
from homeassistant.util import dt as dt_util

from . import advanced_automation as advanced
from .catalog_devices import label_key, signal, unique_labels
from .const import CATALOG_ENTRIES, DOMAIN
from .realtime import ALARM_TYPES, EVENT_TYPES, event_uuid

ALL = "all"
_ATTRIBUTES = {"category": "category_id", "alarm": "alarm_id", "mode": "active_mode_id", "new_mode": "mode_id"}
_CATEGORY_TYPES = (*ALARM_TYPES, "mode_changed")
_COLLECTIONS = {"category": "categories", "alarm": "alarms", "mode": "modes", "new_mode": "modes"}
_CATEGORY_FILTERS = ("alarm", "mode", "new_mode")
_OUTSIDE_CATEGORY = ("Hors de la catégorie choisie", "Outside the selected category")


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


_REALTIME_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend({
    probatio.Required("type"): probatio.In(EVENT_TYPES),
    **{probatio.Optional(field): _choice for field in _ATTRIBUTES},
})


def _validate_type(kind):
    forecast = kind in advanced.FORECAST_TYPES
    fields = advanced.filters_schema(forecast=forecast) if kind != "after_nap" else {}
    if kind != "at_target":
        fields[probatio.Optional("offset")] = advanced.duration
    return DEVICE_TRIGGER_BASE_SCHEMA.extend({
        probatio.Required("type"): kind,
        probatio.Optional("catch_up"): advanced.duration,
        **fields,
    })


_ADVANCED_SCHEMAS = {kind: _validate_type(kind) for kind in (*advanced.FORECAST_TYPES, *advanced.REAL_TYPES)}


def _validate(config):
    return _ADVANCED_SCHEMAS.get(config.get("type"), _REALTIME_SCHEMA)(config)


TRIGGER_SCHEMA = probatio.Schema(_validate)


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
    kinds = []
    catalogue = projection.catalogs.get(stream)
    if stream is None or catalogue is not None and (category is None or category in catalogue.categories):
        kinds.append("after_ringing")
        kinds.extend(_CATEGORY_TYPES if category is not None else EVENT_TYPES)
        kinds.extend(kind for kind in advanced.REAL_TYPES
                     if kind != "after_ringing" and (category is None or kind != "after_nap"))
    if any(advanced.forecasts(hass, projection, scope, dt_util.utcnow())):
        kinds.extend(advanced.FORECAST_TYPES)
    return [{"platform": "device", "domain": DOMAIN, "device_id": device_id, "type": kind}
            for kind in kinds]


def _options(projection, field, scope, sources=None):
    stream, category = scope
    kind = "mode" if field == "new_mode" else field
    labels = {}
    parents = {}
    categories = set()
    advanced_choices = sources is not None
    if sources is None:
        sources = projection.catalogs.items()
    for source, catalog in sources:
        if stream is not None and source != stream:
            continue
        if category is None and field in _CATEGORY_FILTERS:
            categories.update(catalog.categories)
        for item in getattr(catalog, _COLLECTIONS[field]).values():
            if category is not None and item.category_id != (None if category == advanced.NONE else category):
                continue
            key = source, item.id
            labels[key] = projection.item_name(kind, item)
            if category is None and field in _CATEGORY_FILTERS:
                categories.add(item.category_id)
                parents[key] = (projection.item_name("category", catalog.categories[item.category_id])
                                if item.category_id is not None
                                else projection.localized("Sans catégorie", "Uncategorized"))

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

    if len(categories) > 1:
        for key, parent in parents.items():
            labels[key] = f"{labels[key]} · {parent}"
    else:
        qualify(parents.get)
    if stream is None and (advanced_choices or len(projection.catalogs) > 1):
        qualify(lambda key: projection.phone_name(key[0]))
    reserved = [projection.localized("Tous", "Any"), projection.localized("Indisponible", "Unavailable"),
                projection.localized(*_OUTSIDE_CATEGORY)]
    if advanced_choices:
        reserved.extend([projection.localized("Sans catégorie", "Uncategorized"),
                         projection.localized("Aucun", "None")])
    labels = unique_labels(labels, reserved)
    choices = [{"value": "/".join(key), "label": label} for key, label in labels.items()]
    return sorted(choices, key=lambda choice: (label_key(choice["label"]), choice["value"]))


def _filter_choices(projection, field, scope, config, sources=None):
    """Keep the saved reference visible when a selected category rules it out."""
    options = _options(projection, field, scope, sources)
    selected = config.get("category", ALL)
    if field not in _CATEGORY_FILTERS or scope[1] is not None or not isinstance(selected, str) or selected == ALL:
        return options, None
    if selected == advanced.NONE:
        restricted = (scope[0], advanced.NONE)
    else:
        stream, _, category = selected.partition("/")
        catalogs = projection.catalogs.items() if sources is None else sources
        if scope[0] not in (None, stream) or not any(
            source == stream and category in catalog.categories for source, catalog in catalogs
        ):
            return options, None
        restricted = (stream, category)
    compatible = _options(projection, field, restricted, sources)
    current = config.get(field)
    incompatible = any(option["value"] == current for option in options)
    return compatible, projection.localized(*_OUTSIDE_CATEGORY) if incompatible else None


@dataclass(frozen=True, slots=True)
class _ForecastChoice:
    id: str
    label: str | None
    category_id: str | None = None


@dataclass(slots=True)
class _ForecastChoices:
    categories: dict
    alarms: dict
    modes: dict


def _forecast_choices(hass, projection, scope):
    for stream, phone in advanced.forecasts(hass, projection, scope, dt_util.utcnow()):
        snapshot = phone.snapshot
        categories = {key: _ForecastChoice(key, row.label) for key, row in snapshot.categories.items()}
        alarms = {row.alarm_id: _ForecastChoice(row.alarm_id, row.name, row.category_id)
                  for row in snapshot.occurrences}
        modes = {}
        if (catalog := advanced.forecast_catalog(projection, snapshot)) is not None:
            names_allowed = catalog.share_names and "labels" in snapshot.scope
            for key, item in catalog.alarms.items():
                if not advanced.forecast_catalog_source(snapshot, item.category_id):
                    continue
                label = item.label if names_allowed else None
                current = alarms.get(key)
                if current is None or (current.label is None and label is not None
                                       and current.category_id == item.category_id):
                    alarms[key] = _ForecastChoice(key, label, item.category_id)
            if catalog.share_modes:
                modes.update({key: _ForecastChoice(key, item.label if names_allowed else None, item.category_id)
                              for key, item in catalog.modes.items()
                              if advanced.forecast_catalog_source(snapshot, item.category_id)})
        for key, row in snapshot.categories.items():
            if (config := row.configuration) is not None and (mode := config["mode_id"]) is not None:
                if mode not in modes or modes[mode].label is None:
                    modes[mode] = _ForecastChoice(mode, config["mode_label"], key)
        yield stream, _ForecastChoices(categories, alarms, modes)


def _advanced_fields(hass, projection, scope, config, *, forecast):
    fields = {}
    if config["type"] != "after_nap":
        sources = list(_forecast_choices(hass, projection, scope) if forecast else projection.catalogs.items())
        for field in advanced.FILTERS:
            if field == "category" and scope[1] is not None:
                continue
            options, excluded = _filter_choices(projection, field, scope, config, sources)
            fields[probatio.Optional(field, default=ALL)] = advanced.filter_field(
                projection, config, field, options, allow_none=field == "category" or forecast and field == "mode",
                excluded=excluded,
            )
    return fields


async def async_get_trigger_capabilities(hass, config):
    _, projection, scope = _target(hass, config["device_id"])
    if scope is None:
        return {}
    kind = config["type"]
    if kind in _ADVANCED_SCHEMAS:
        fields = _advanced_fields(hass, projection, scope, config, forecast=kind in advanced.FORECAST_TYPES)
        if kind != "at_target":
            fields[probatio.Optional("offset", default={"hours": 0, "minutes": 0, "seconds": 0})] = advanced.DURATION
        fields[probatio.Optional("catch_up")] = advanced.DURATION
        return {"extra_fields": probatio.Schema(fields)}
    fields = {}
    for field in _fields(config["type"], scope[1]):
        choices, excluded = _filter_choices(projection, field, scope, config)
        options = [{"value": ALL, "label": projection.localized("Tous", "Any")}, *choices]
        current = config.get(field)
        if current is not None and current not in {option["value"] for option in options}:
            try:
                _choice(current)
            except probatio.Invalid:
                continue
            options.append({"value": current, "label": excluded or projection.localized("Indisponible", "Unavailable")})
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
    if config["type"] in _ADVANCED_SCHEMAS:
        from .advanced_scheduler import async_attach

        return await async_attach(hass, config, action, trigger_info)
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
