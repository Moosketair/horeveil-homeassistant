"""Time references and filters shared by Horéveil device automations."""

from bisect import bisect_left
from datetime import timedelta

import probatio

from homeassistant.helpers.selector import DurationSelector, SelectSelector

from .const import STATE_ENTRIES
from .realtime import event_uuid
from .schedule_runtime import SCHEDULERS, forecast_is_current
from .state_snapshot import MAX_SOUND_LEAD

ALL = "all"
NONE = "none"
DAY = timedelta(days=1)
NORMAL_LATENESS = timedelta(seconds=5)

FORECAST_TYPES = {
    "before_target": ("target_at", -1),
    "before_first_sound": ("sound_start", -1),
    "at_target": ("target_at", 0),
    "after_target": ("target_at", 1),
}
REAL_TYPES = {
    "after_ringing": ("alarm_started", "alarm_progressive_started"),
    "after_dismissal": ("alarm_dismissed",),
    "after_snooze": ("alarm_snoozed",),
    "after_nap": ("nap_finished",),
}
CONDITION_TYPES = ("forecast_present", "forecast_absent")
FILTERS = ("category", "alarm", "mode")
REFERENCE_ATTRIBUTES = ("category_id", "alarm_id", "active_mode_id")
DURATION = DurationSelector({"enable_day": False, "enable_second": True})


def choice(value, *, allow_none=False):
    if value == ALL or (allow_none and value == NONE):
        return value
    try:
        source, item = value.split("/")
        event_uuid(source)
        event_uuid(item)
    except (AttributeError, ValueError):
        raise probatio.Invalid("Invalid Horéveil reference") from None
    return value


def duration(value, *, maximum=86_400, minimum=0):
    """Validate a native duration with whole, nonnegative seconds."""
    units = {"days": 86_400, "hours": 3_600, "minutes": 60, "seconds": 1}
    if (not isinstance(value, dict) or value.keys() - units.keys()
            or any(type(amount) is not int or amount < 0 for amount in value.values())):
        raise probatio.Invalid("Invalid Horéveil duration")
    total = sum(units[unit] * amount for unit, amount in value.items())
    if not minimum <= total <= maximum:
        raise probatio.Invalid("Horéveil duration is outside the allowed range")
    return value


def as_delta(value):
    return timedelta(**value)


def filters_schema(*, forecast):
    return {
        probatio.Optional("category"): lambda value: choice(value, allow_none=True),
        probatio.Optional("alarm"): choice,
        probatio.Optional("mode"): lambda value: choice(value, allow_none=forecast),
    }


def filter_field(projection, config, field, choices, *, allow_none, excluded=None):
    options = [{"value": ALL, "label": projection.localized("Tous", "Any")}]
    if allow_none:
        label = ("Sans catégorie", "Uncategorized") if field == "category" else ("Aucun", "None")
        options.append({"value": NONE, "label": projection.localized(*label)})
    options.extend(choices)
    value = config.get(field)
    if value is not None and value not in {option["value"] for option in options}:
        choice(value, allow_none=allow_none)
        options.append({"value": value, "label": excluded or projection.localized("Indisponible", "Unavailable")})
    return SelectSelector({"mode": "dropdown", "options": options})


def forecasts(hass, projection, scope, now):
    state = hass.data.get(STATE_ENTRIES, {}).get(projection.entry.entry_id)
    if state is None:
        return
    source, category = scope
    for stream, phone in state.phones.items():
        snapshot = phone.snapshot
        if ((source is None or stream == source)
                and snapshot.forecast_until is not None and now < snapshot.forecast_until
                and (category is None or category in snapshot.categories)):
            yield stream, phone


def forecast_catalog(projection, snapshot):
    catalog = projection.catalogs.get(snapshot.stream_id)
    if catalog is not None and catalog.installation_id == snapshot.installation_id:
        return catalog
    return None


def forecast_catalog_source(snapshot, category):
    """Check that the forecast authorizes this catalogue item's category."""
    if snapshot.targets is not None:
        return category in (snapshot.targets.coverage or {})
    # V1 has no declaration of the uncategorized source.
    return category in snapshot.categories


def category_selection(config, scope, stream):
    selected = config.get("category", ALL)
    if selected in (ALL, NONE):
        return scope[1] if selected == ALL else NONE if scope[1] is None else False
    source, category = selected.split("/")
    return category if source == stream and scope[1] in (None, category) else False


def matches(config, scope, stream, category, alarm, mode, *, mode_known, category_known=True):
    if scope[0] is not None and scope[0] != stream:
        return False
    selected = category_selection(config, scope, stream)
    if selected is False or (selected is not None and (
        not category_known or category != (None if selected == NONE else selected)
    )):
        return False
    if (selected := config.get("alarm", ALL)) != ALL and selected != f"{stream}/{alarm}":
        return False
    selected = config.get("mode", ALL)
    return selected == ALL or (mode_known and selected == (NONE if mode is None else f"{stream}/{mode}"))


def active_mode(snapshot, category):
    if category is None:
        return True, None
    if (row := snapshot.categories.get(category)) is None or row.configuration is None:
        return False, None
    config = row.configuration
    return True, config["mode_id"] if config["enabled"] and config["mode_filtering"] else None


def matches_forecast(config, scope, stream, snapshot, row):
    known, mode = (False, None) if config.get("mode", ALL) == ALL else active_mode(snapshot, row.category_id)
    return matches(config, scope, stream, row.category_id, row.alarm_id, mode, mode_known=known)


def authorizes_continuation(config, scope, stream, snapshot, reference):
    """Keep the original mode match while checking that its data remains authorized."""
    known, _ = active_mode(snapshot, reference.category_id)
    if config.get("mode", ALL) != ALL and not known:
        return False
    return matches(config | {"mode": ALL}, scope, stream, reference.category_id,
                   reference.alarm_id, None, mode_known=False)


def _condition_streams(hass, entry_id, scope, config):
    streams = {scope[0]} if scope[0] is not None else set()
    streams.update(value.split("/")[0] for field in FILTERS if "/" in (value := config.get(field, ALL)))
    if len(streams) > 1:
        return set()
    if streams:
        return streams
    state = hass.data.get(STATE_ENTRIES, {}).get(entry_id)
    return state.forecast_streams if state is not None else None


def _covers_window(snapshot, category, mode, now, end):
    if snapshot.forecast_end is None or end >= snapshot.forecast_end:
        return False
    if snapshot.targets is None:
        return (category in snapshot.categories and (mode == ALL or active_mode(snapshot, category)[0])
                and snapshot.generated_at + MAX_SOUND_LEAD <= now)
    sources = snapshot.targets.coverage
    if not sources or now < snapshot.generated_at:
        return False
    if category is None:
        if snapshot.categories.keys() - sources.keys():
            return False
        requested = sources.keys()
    else:
        requested = (None if category == NONE else category,)
    return all(
        (lower := sources.get(source)) is not None and lower <= now
        and (mode == ALL or active_mode(snapshot, source)[0])
        for source in requested
    )


def _references_available(projection, phone, category, config):
    snapshot = phone.snapshot
    catalog = forecast_catalog(projection, snapshot)
    alarm = config.get("alarm", ALL)
    mode = config.get("mode", ALL)

    def in_category(item_category):
        return category is None or item_category == (None if category == NONE else category)

    alarm_categories = None
    if alarm != ALL:
        identity = alarm.split("/")[1]
        rows = phone.forecast_rows("target_at", None, identity)
        if rows:
            alarm_categories = {row.category_id for row in rows if in_category(row.category_id)}
            if not alarm_categories:
                return False
        elif (catalog is None or (item := catalog.alarms.get(identity)) is None
              or not in_category(item.category_id) or not forecast_catalog_source(snapshot, item.category_id)):
            return False
        else:
            alarm_categories = {item.category_id}

    if mode not in (ALL, NONE):
        # A complete forecast proves absence only for a compatible filter scope.
        def mode_matches_category(item_category):
            return in_category(item_category) and (alarm_categories is None or item_category in alarm_categories)

        identity = mode.split("/")[1]
        if any(mode_matches_category(row.id) and row.configuration is not None and row.configuration["mode_id"] == identity
               for row in snapshot.categories.values()):
            return True
        return (catalog is not None and catalog.share_modes and (item := catalog.modes.get(identity)) is not None
                and mode_matches_category(item.category_id) and forecast_catalog_source(snapshot, item.category_id))
    return True


def evaluate_window(hass, projection, scope, config, now):
    """Prove existence, or completeness and absence across every requested source."""
    entry_id = projection.entry.entry_id
    if (scheduler := hass.data.get(SCHEDULERS, {}).get(entry_id)) is not None and not scheduler.loaded:
        return False
    end = now + as_delta(config["window"])
    negative = config["type"] == "forecast_absent"
    streams = _condition_streams(hass, entry_id, scope, config) if negative else None
    if negative and not streams:
        return False
    proved = set()
    for stream, phone in forecasts(hass, projection, scope, now):
        if negative and stream not in streams:
            continue
        snapshot = phone.snapshot
        if snapshot.targets is not None and now < snapshot.generated_at:
            continue
        category = category_selection(config, scope, stream)
        if category is False:
            continue
        lower = bisect_left(phone.by_target, now, key=lambda row: row.target_at)
        for index in range(lower, len(phone.by_target)):
            row = phone.by_target[index]
            if row.target_at > end:
                break
            if matches_forecast(config, scope, stream, snapshot, row):
                if negative:
                    return False
                if forecast_is_current(hass, entry_id, stream, snapshot, row):
                    return True
        if (negative and _covers_window(snapshot, category, config.get("mode", ALL), now, end)
                and _references_available(projection, phone, category, config)):
            proved.add(stream)
    return negative and streams == proved
