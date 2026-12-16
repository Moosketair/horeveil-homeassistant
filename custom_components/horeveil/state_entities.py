"""Push projections and time boundaries for the native phone and category entities."""

from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from itertools import accumulate

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from .calendar_event import DISPLAY_DURATION
from .card_forecast import CardForecast
from .const import CATALOG_ENTRIES, DOMAIN, STATE_ENTRIES
from .diagnostic_journal import observe
from .schedule_runtime import schedule_changed, schedule_forget_targets
from .state_snapshot import RUNTIME_TTL

UNKNOWN = (False, None, None)
_TIMESTAMP_TRIGGER_GRACE = timedelta(seconds=1)
FORECAST_VALIDITY = ["valid", "expired", "not_shared", "unknown_coverage", "not_yet_valid"]
_CONFIGURATION_KEYS = {
    "state_category_enabled", "state_mode_filtering", "state_selected_mode", "state_selected_mode_name",
}


def _known(value, attributes=None):
    return True, value, attributes


def _period_details(periods):
    return [{"kind": item.kind, "name": item.name, "category_ids": list(item.category_ids),
             "starts_at": item.starts_at.isoformat(), "ends_at": item.ends_at.isoformat()}
            for item in periods]


class PhoneProjection:
    def __init__(self, snapshot, received):
        self.snapshot = snapshot
        self.received = received
        self.card_forecast = CardForecast(snapshot, received)
        self.by_target = tuple(sorted(snapshot.occurrences, key=lambda row: (row.target_at, row.occurrence_id)))
        self.by_id = {row.occurrence_id: row for row in snapshot.occurrences}
        self._forecast_indexes = {}
        self.target_metadata = {}
        self.forecast = None
        self.forecast_validity = None
        self.rows = defaultdict(list)
        for row in snapshot.occurrences:
            if row.category_id is not None:
                self.rows[row.category_id].append(row)
        # A later sound can have an earlier target. Prefix maxima find the first
        # still-relevant target without changing the order of the sound starts.
        self.targets = {
            identity: (rows, tuple(accumulate((row.target_at for row in rows), max)))
            for identity, rows in [(None, snapshot.occurrences), *self.rows.items()]
        }

    def forecast_rows(self, clock, category, alarm):
        rows = self.by_target if clock == "target_at" else self.snapshot.occurrences
        if category is None and alarm is None:
            return rows
        if clock not in self._forecast_indexes:
            by_category, by_alarm = defaultdict(list), defaultdict(list)
            for row in rows:
                by_category[row.category_id].append(row)
                by_alarm[row.alarm_id].append(row)
            self._forecast_indexes[clock] = by_category, by_alarm
        categories, alarms = self._forecast_indexes[clock]
        if alarm is not None:
            return alarms.get(alarm, ())
        return categories.get(None if category == "none" else category, ())

    def current(self, now):
        self.config = {identity: item.configuration for identity, item in self.snapshot.categories.items()}
        self.deadlines = []
        self.next = {}
        self.runtime = {}
        self.nap = None
        self.absences = None
        self.forecast = self.snapshot.forecast_until is not None and now < self.snapshot.forecast_until
        self.forecast_validity = self.diagnostic_validity(now)
        if self.forecast_validity == "not_yet_valid":
            self.deadlines.append(self.snapshot.generated_at)
        if self.forecast:
            self.deadlines.append(self.snapshot.forecast_until)
            self._schedule_forecast(now)
        runtime_until = self.snapshot.generated_at + RUNTIME_TTL
        if "runtime" in self.snapshot.scope and now < runtime_until:
            self.deadlines.append(runtime_until)
            self._schedule_runtime(now)
        if self.snapshot.absences_until is not None and now < self.snapshot.absences_until:
            self.deadlines.append(self.snapshot.absences_until)
            self._schedule_absences(now)

    def diagnostic_validity(self, now):
        snapshot = self.snapshot
        if "forecast" not in snapshot.scope:
            return "not_shared"
        if snapshot.forecast_until is None:
            return "unknown_coverage"
        if now >= snapshot.forecast_until:
            return "expired"
        if snapshot.targets is not None and now < snapshot.generated_at:
            return "not_yet_valid"
        return "valid"

    def _schedule_forecast(self, now):
        for identity, (rows, target_limits) in self.targets.items():
            index = bisect_right(target_limits, now - _TIMESTAMP_TRIGGER_GRACE)
            if index < len(rows):
                self.next[identity] = rows[index]
                # The time trigger still needs this timestamp when its deadline fires.
                self.deadlines.append(rows[index].target_at + _TIMESTAMP_TRIGGER_GRACE)
        for rows in self.rows.values():
            index = bisect_right(rows, now, key=lambda row: row.sound_start)
            if index < len(rows):
                self.deadlines.append(rows[index].sound_start)
            if index:
                end = rows[index - 1].sound_start + DISPLAY_DURATION
                if end > now:
                    self.deadlines.append(end)

    def _schedule_runtime(self, now):
        for identity, category in self.snapshot.categories.items():
            if category.runtime is None:
                continue
            snoozes = category.runtime["snoozes"]
            pending = bisect_right(snoozes, now) if snoozes else 0
            deadline = snoozes[pending] if snoozes and pending < len(snoozes) else None
            count = len(snoozes) - pending if snoozes is not None else None
            snoozed = True if count else False if snoozes == () else None
            self.runtime[identity] = (category.runtime["ringing"], snoozed, deadline, count)
            if deadline:
                self.deadlines.append(deadline)
        if (nap := self.snapshot.nap) is not None:
            if nap["ends_at"] is None or now < nap["ends_at"]:
                self.nap = nap
                if nap["ends_at"] is not None:
                    self.deadlines.append(nap["ends_at"])

    def _schedule_absences(self, now):
        active = []
        upcoming = []
        for period in self.snapshot.periods:
            if period.starts_at > now:
                if upcoming and period.starts_at != upcoming[0].starts_at:
                    break
                upcoming.append(period)
                self.deadlines.append(period.starts_at)
            elif now < period.ends_at:
                active.append(period)
                self.deadlines.append(period.ends_at)
        self.absences = active, upcoming

    def read(self, category, key, language=None):
        if category is not None and category not in self.snapshot.categories:
            return UNKNOWN
        if key in _CONFIGURATION_KEYS:
            if (config := self.config.get(category)) is None:
                return UNKNOWN
            details = {"confirmed_at": self.snapshot.generated_at.isoformat()}
            if key == "state_selected_mode":
                details["mode_name"] = config["mode_label"]
                return _known(config["mode_id"] or "none", details)
            if key == "state_selected_mode_name":
                if config["mode_id"] is None:
                    return _known("no_mode_selected", {"selection_status": "no_mode_selected"})
                if (name := config["mode_label"]) is None:
                    return _known("mode_name_not_shared", {"selection_status": "mode_name_not_shared"})
                # The attributes distinguish literal names from HA's reserved state strings.
                return _known(name, {"selection_status": "named", "mode_name": name})
            return _known(config["enabled" if key == "state_category_enabled" else "mode_filtering"], details)
        if key in {"state_ringing", "state_snoozed", "state_snooze_until"}:
            if (runtime := self.runtime.get(category)) is None:
                return UNKNOWN
            ringing, snoozed, deadline, count = runtime
            if key == "state_ringing":
                return UNKNOWN if ringing is None else _known(ringing)
            if snoozed is None:
                return UNKNOWN
            return _known(snoozed if key == "state_snoozed" else deadline, {"pending_deadlines": count})
        if key in {"state_next_target", "state_next_sound", "state_next_name", "state_next_category"}:
            if not self.forecast:
                return UNKNOWN
            alarm = self.next.get(category)
            if alarm is None:
                return _known(None)
            target_category = self.snapshot.categories.get(alarm.category_id)
            category_name = (target_category.label or target_category.id) if target_category else (
                "Sans catégorie" if language == "fr" else "Uncategorized"
            )
            values = {"state_next_target": alarm.target_at, "state_next_sound": alarm.sound_start,
                      "state_next_name": alarm.name, "state_next_category": category_name}
            return _known(values[key], {"occurrence_id": alarm.occurrence_id, "forecast_until": self.snapshot.forecast_until.isoformat()})
        if key in {"state_nap", "state_nap_phase", "state_nap_until"}:
            if self.nap is None:
                return UNKNOWN
            phase = self.nap["phase"]
            values = {"state_nap": phase == "countdown", "state_nap_phase": phase,
                      "state_nap_until": self.nap["ends_at"] if phase == "countdown" else None}
            return _known(values[key])
        if key in {"state_absence", "state_absence_until", "state_next_absence"}:
            if self.absences is None:
                return UNKNOWN
            active, upcoming = self.absences
            if key == "state_next_absence":
                return _known(upcoming[0].starts_at if upcoming else None, {"periods": _period_details(upcoming)})
            value = bool(active) if key == "state_absence" else min((item.ends_at for item in active), default=None)
            return _known(value, {"periods": _period_details(active)})
        if key == "state_received_at":
            return _known(self.received)
        if key == "state_forecast_validity":
            return _known(self.forecast_validity)
        if key == "state_forecast_until":
            return _known(self.snapshot.forecast_until)
        return UNKNOWN


class StateProjection:
    """Keep one timer per entry and create entities against the shared device registry."""

    def __init__(self, hass, entry_id):
        self.hass = hass
        self.entry_id = entry_id
        self.phones = {}
        self.withdrawals = {}
        self.forecast_streams = None
        self._platforms = {}
        self._pending = set()
        self._timer = None
        self._closed = False
        self._unlisten = hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._device_updated)

    @property
    def devices(self):
        return self.hass.data.get(CATALOG_ENTRIES, {}).get(self.entry_id)

    def signal(self, stream):
        return f"{DOMAIN}.states.{self.entry_id}.{stream}"

    @callback
    def _device_updated(self, event):
        if not {"name", "name_by_user", "disabled_by"}.intersection(event.data.get("changes", ())):
            return
        if self.devices is not None and (device := dr.async_get(self.hass).async_get(event.data.get("device_id"))):
            scope = self.devices.scope(device)
            if scope is not None and (stream := scope[0]) in self.phones:
                self._ensure_entities(stream)
                async_dispatcher_send(self.hass, self.signal(stream))

    @callback
    def add_platform(self, platform, add, factory):
        self._platforms[platform] = (add, factory)

    @callback
    def update(self, stream, record):
        current = self.phones.get(stream)
        if record is not None and not record[0].scope:
            snapshot, received = record
            self.withdrawals[stream] = (received, snapshot.revision, snapshot.generation, snapshot.targets is not None)
        else:
            self.withdrawals.pop(stream, None)
        if record is not None and record[0].scope:
            snapshot, received = record
            if current is not None and current.snapshot.digest == snapshot.digest:
                return
            self.phones[stream] = PhoneProjection(snapshot, received)
        else:
            if current is None:
                return
            self.phones.pop(stream)
        if current is not None and current.snapshot.targets is not None and (
            stream not in self.phones or snapshot.targets is None or snapshot.forecast_until is None
            or snapshot.generation != current.snapshot.generation
        ):
            schedule_forget_targets(self.hass, self.entry_id, stream)
        if self.devices is not None:
            self.devices.update_states(stream, self.phones[stream].snapshot if stream in self.phones else None)
        self._refresh()
        self._ensure_entities(stream)
        if stream not in self.phones:
            async_dispatcher_send(self.hass, self.signal(stream))
        schedule_changed(self.hass, self.entry_id)

    @callback
    def invalidate(self):
        self.forecast_streams = None
        self.withdrawals.clear()
        for stream in tuple(self.phones):
            self.update(stream, None)

    @callback
    def close(self):
        self._closed = True
        self._unlisten()
        if self._timer is not None:
            self._timer()
            self._timer = None

    @callback
    def _expired(self, _now):
        self._timer = None
        self._refresh()

    @callback
    def _refresh(self):
        if self._closed:
            return
        if self._timer is not None:
            self._timer()
            self._timer = None
        now = dt_util.utcnow()
        deadlines = []
        for stream, phone in self.phones.items():
            prior_forecast = phone.forecast
            phone.current(now)
            if prior_forecast is True and not phone.forecast:
                observe(self.hass, "states", "forecast_expired", entry=self.entry_id, stream=stream,
                        revision=phone.snapshot.revision, generation=phone.snapshot.generation)
            deadlines.extend(phone.deadlines)
            async_dispatcher_send(self.hass, self.signal(stream))
        if deadlines:
            self._timer = async_track_point_in_utc_time(self.hass, self._expired, min(deadlines))

    @callback
    def _ensure_entities(self, stream):
        if self._closed or self.devices is None or (phone := self.phones.get(stream)) is None:
            return
        registry = er.async_get(self.hass)
        for category in (None, *phone.snapshot.categories):
            device = self.devices.device(stream, category)
            if device is None or device.disabled:
                continue
            for platform, (add, factory) in self._platforms.items():
                entities = []
                for entity in factory(self, stream, category, device, phone.snapshot.scope):
                    key = platform, entity.unique_id
                    if key in self._pending:
                        continue
                    registered = registry.async_get_entity_id(platform, DOMAIN, entity.unique_id)
                    if registered and (previous := registry.async_get(registered)) and previous.disabled:
                        continue
                    self._pending.add(key)
                    entity.async_on_remove(lambda key=key: self._pending.discard(key))
                    entities.append(entity)
                if entities:
                    add(entities)

    def read(self, stream, category, key):
        if key == "card_forecast":
            phone = self.phones.get(stream)
            attributes = {"horeveil_card_schema": 1}
            if phone is None:
                if stream in self.withdrawals:
                    return _known("not_shared", attributes)
                return False, None, attributes
            validity = phone.forecast_validity
            if validity == "valid":
                devices = self.devices
                attributes = phone.card_forecast.with_catalog(devices.catalogs.get(stream) if devices else None)
            return _known(validity, attributes)
        if (phone := self.phones.get(stream)) is None:
            return UNKNOWN
        if key == "state_phone_name":
            device = self.devices.device(stream)
            if device is not None:
                name = device.name_by_user or device.name
                if name is not None and len(name) > 255:
                    return _known(self.devices.phone_alias(stream), {"phone_name": name})
                return _known(name)
            return UNKNOWN
        return phone.read(category, key, self.hass.config.language)


def register_state_platform(hass, entry_id, platform, add, factory):
    if projection := hass.data.get(STATE_ENTRIES, {}).get(entry_id):
        projection.add_platform(platform, add, factory)


class StateEntity:
    """Attach an entity to the 0.5.1 device identity and listen for local updates."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"mode_name", "selection_status", "occurrence_id", "periods", "phone_name"})

    def __init__(self, projection, stream, category, device, key):
        self._projection = projection
        self._stream = stream
        self._category = category
        self._key = key
        self._attr_translation_key = key
        address = f"{projection.entry_id}/state/{stream}"
        object_id = f"horeveil_{stream[:8]}"
        if category is None:
            self._attr_unique_id = f"{address}/{key}"
            self._attr_device_info = dr.DeviceInfo(identifiers=device.identifiers)
        else:
            object_id += f"_{category[:8]}"
            self._attr_unique_id = f"{address}/{category}/{key}"
            self._attr_device_info = dr.ChildDeviceInfo(identifiers=device.identifiers, parent_device_id=device.parent_device_id)
        self.entity_id = f"{self._platform}.{object_id}_{key.removeprefix('state_')}"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self._projection.signal(self._stream), self.async_write_ha_state,
        ))

    @property
    def available(self):
        return self._projection.read(self._stream, self._category, self._key)[0]

    @property
    def extra_state_attributes(self):
        return self._projection.read(self._stream, self._category, self._key)[2]
