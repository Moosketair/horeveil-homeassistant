"""Schedule local Horéveil deadlines with one native timer per receiver entry."""

import asyncio
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from inspect import unwrap
import json
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HassJob, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from . import advanced_automation as advanced
from .catalog_devices import signal
from .const import CATALOG_ENTRIES, EVENT_RECEIVERS, STATE_ENTRIES
from .device_trigger import _target
from .realtime import event_uuid
from .schedule_runtime import READY, SCHEDULERS, schedule_store
from .storage import StoreReadError, async_load_store

_LOG = logging.getLogger(__name__)
_SPENT_FORECAST = timedelta(days=92)
_RETRY_DELAY = timedelta(seconds=1)


def _key(*parts):
    return sha256(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _read_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError
    return parsed.astimezone(UTC)


@dataclass(slots=True)
class Binding:
    config: dict
    job: HassJob
    trigger_data: dict
    key: str
    offset: timedelta
    tolerance: timedelta
    armed: dict = field(default_factory=dict)

    @property
    def kind(self):
        return self.config["type"]


@dataclass(frozen=True, slots=True)
class Due:
    key: str
    binding: Binding
    stream: str
    at: datetime
    data: dict


def _record_is_authorized(projection, event):
    stream = event["stream"]
    catalog = projection.catalogs.get(stream)
    if (applied := projection._applied.get(stream)) is None or applied[1] != event["generation"]:
        return False
    if catalog is None:
        return True  # A negotiated catalogue with presentation disabled is still a grant.
    kind, data = event["kind"], event["data"]
    family = "naps" if kind == "nap_finished" else "ringing"
    if family not in catalog.families:
        return False
    if kind == "nap_finished":
        return True
    alarm = catalog.alarms.get(data["alarm_id"])
    mode = data.get("active_mode_id")
    return (alarm is not None and alarm.category_id == data.get("category_id")
            and (mode is None or catalog.share_modes and mode in catalog.modes))


def _event_matches(binding, projection, scope, event):
    stream, data = event["stream"], event["data"]
    if event["kind"] not in advanced.REAL_TYPES[binding.kind]:
        return False
    if binding.kind == "after_nap":
        return scope[1] is None and scope[0] in (None, stream)
    catalog = projection.catalogs.get(stream)
    category, alarm, mode = (data.get(key) for key in advanced.REFERENCE_ATTRIBUTES)
    # A missing category can prove "uncategorized" only with a negotiated catalogue.
    if binding.config.get("alarm", advanced.ALL) != advanced.ALL and (catalog is None or alarm not in catalog.alarms):
        return False
    return advanced.matches(binding.config, scope, stream, category, alarm, mode,
                            mode_known=mode is not None, category_known=catalog is not None)


class Scheduler:
    def __init__(self, hass, entry_id):
        self.hass = hass
        self.entry_id = entry_id
        self.store = schedule_store(hass, entry_id)
        self.bindings = {}
        self.ready = False
        self.closed = False
        self.timer = None
        self.task = None
        self.retried = False
        self.dirty = False
        self.known = {}
        self.spent = {}
        self.events = {}
        self.incoming = {}
        self.skips = {}
        self.incoming_skips = {}
        self.live_events = set()
        self.coverage_resets = set()
        self.loaded = False
        self.unlisten = None
        self.unlisten_device = None
        self.remove_stop = hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.stop)

    @callback
    def stop(self, _event):
        self.closed = True
        self.set_ready(False)

    async def async_close(self):
        self.stop(None)
        self.remove_stop()
        if self.task is not None:
            await asyncio.shield(self.task)

    @callback
    def set_ready(self, ready):
        if self.ready == ready:
            return
        self.ready = ready
        if ready:
            self.unlisten = async_dispatcher_connect(self.hass, signal(self.entry_id), self.accepted)
            self.unlisten_device = self.hass.bus.async_listen(
                device_registry.EVENT_DEVICE_REGISTRY_UPDATED, self.device_updated,
            )
        else:
            for name in ("unlisten", "unlisten_device", "timer"):
                if remove := getattr(self, name):
                    remove()
                    setattr(self, name, None)
            for binding in self.bindings.values():
                binding.armed.clear()
            self.live_events.clear()
        self.changed()

    @callback
    def device_updated(self, event):
        if any(binding.config["device_id"] == event.data["device_id"] for binding in self.bindings.values()):
            self.changed()

    @callback
    def attach(self, binding):
        token = object()
        self.bindings[token] = binding
        self.changed()

        @callback
        def detach():
            del self.bindings[token]
            self.live_events.difference_update(key for key, row in self.events.items() if row["binding"] == binding.key)
            if not self.closed and not self.hass.is_stopping:
                self.coverage_resets.add(binding.key)
            self.changed()

        return detach

    @callback
    def changed(self):
        self.dirty = True
        if self.ready and not self.closed and self.task is None:
            # A refresh without Store I/O can finish synchronously. Publish its task first.
            self.task = self.hass.async_create_task(self.run(), "Horéveil local deadlines", eager_start=False)

    @callback
    def wake(self, _now):
        self.timer = None
        self.changed()

    def scoped(self, binding):
        device, projection, scope = _target(self.hass, binding.config["device_id"])
        if scope is not None and not device.disabled and projection.entry.entry_id == self.entry_id:
            return projection, scope
        return None, None

    @callback
    def invalidate_occurrence(self, fact):
        key = _key(fact.stream_id, fact.attributes["occurrence_id"])
        self.incoming_skips[key] = [
            fact.occurred_at.isoformat(), (fact.occurred_at + _SPENT_FORECAST).isoformat(),
        ]
        self.changed()

    @callback
    def accepted(self, fact, delivery):
        if not self.ready or self.hass.is_stopping:
            return
        stamp = (_read_time(fact.attributes["sound_started_at"].replace("Z", "+00:00"))
                 if fact.audio_start_episode is not None else fact.occurred_at)
        now = dt_util.utcnow()
        event = {
            "stream": fact.stream_id, "generation": fact.consent_generation, "kind": fact.event_type,
            "data": {key: fact.attributes[key] for key in (
                *advanced.REFERENCE_ATTRIBUTES, "occurrence_id", "episode_id", "segment_id",
            ) if key in fact.attributes},
            "event_id": fact.event_id, "delivery": delivery, "origin": stamp.isoformat(),
        }
        for binding in tuple(self.bindings.values()):
            if binding.kind not in advanced.REAL_TYPES:
                continue
            projection, scope = self.scoped(binding)
            if scope is None or not _event_matches(binding, projection, scope, event):
                continue
            if fact.consent_generation is not None and not _record_is_authorized(projection, event):
                continue
            if not binding.offset:
                self.fire(binding, self.event_data(event))
                continue
            at = stamp + binding.offset
            # Late ingress and local recovery have separate policies.
            if at < now or fact.consent_generation is None:
                continue
            identity = fact.audio_start_episode or fact.event_id
            key = _key(binding.key, fact.stream_id, identity)
            self.incoming.setdefault(key, event | {"binding": binding.key, "at": at.isoformat()})
            self.live_events.add(key)
        if self.incoming:
            self.changed()

    @staticmethod
    def event_data(event):
        return event["data"] | {
            "event_type": event["kind"], "event_id": event["event_id"],
            "delivery": event["delivery"], "event_at": event["origin"],
        }

    def _forecast_due(self, binding, projection, scope, now, next_times):
        clock, sign = advanced.FORECAST_TYPES[binding.kind]
        shift = binding.offset * sign
        old_armed = binding.armed
        binding.armed = {}
        for stream, phone in advanced.forecasts(self.hass, projection, scope, now):
            category = advanced.category_selection(binding.config, scope, stream)
            source, _, alarm = binding.config.get("alarm", advanced.ALL).partition("/")
            if category is False or source not in (advanced.ALL, stream):
                continue
            snapshot = phone.snapshot
            known_key = f"{binding.key}/{_key(stream)}"
            since = now
            recover = {}
            if binding.tolerance:
                known = self.known.get(known_key)
                if known is not None and known[4] == snapshot.generation:
                    recover = known[3]
                    if known[0] == snapshot.digest:
                        since = _read_time(known[1])
            generation, watched = old_armed.get(stream, (None, {}))
            old = watched if generation == snapshot.generation else {}
            earliest = min(old.values(), default=now)
            start = min(now, max(since, now - binding.tolerance), max(earliest, now - advanced.NORMAL_LATENESS))
            if recover:
                start = min(start, now - binding.tolerance)
            rows = phone.forecast_rows(clock, category, alarm or None)
            index = bisect_left(rows, start - shift, key=lambda row: getattr(row, clock))
            future = {}
            first = None
            for index in range(index, len(rows)):
                row = rows[index]
                at = getattr(row, clock) + shift
                if at >= snapshot.forecast_until or (first is not None and at > first + max(
                    binding.tolerance, advanced.NORMAL_LATENESS,
                )):
                    break
                if (not advanced.matches_forecast(binding.config, scope, stream, snapshot, row)
                        or self.superseded(stream, snapshot, row)):
                    continue
                key = _key(binding.key, snapshot.installation_id, row.occurrence_id)
                if key in self.spent:
                    continue
                if at > now:
                    if first is None:
                        first = at
                    future[key] = at
                elif ((old.get(key) == at and now - at <= advanced.NORMAL_LATENESS)
                      or (now - at <= binding.tolerance and (
                          since < at or recover.get(key) == at.isoformat()
                      ))):
                    yield Due(key, binding, stream, at, {
                        "occurrence_id": row.occurrence_id, "alarm_id": row.alarm_id,
                        "category_id": row.category_id, "target_at": row.target_at.isoformat(),
                        "sound_start": row.sound_start.isoformat(),
                    })
            if first is not None:
                binding.armed[stream] = (snapshot.generation, future)
                next_times.append(first)
            if binding.tolerance:
                self.known[known_key] = [
                    snapshot.digest, since.isoformat(), snapshot.forecast_until.isoformat(),
                    {key: at.isoformat() for key, at in future.items()}, snapshot.generation,
                ]

    def superseded(self, stream, snapshot, row):
        if not (self.skips or self.incoming_skips):
            return False
        key = _key(stream, row.occurrence_id)
        change = self.incoming_skips.get(key) or self.skips.get(key)
        return change is not None and snapshot.generated_at <= _read_time(change[0])

    def _current_forecast(self, due, projection, scope, now):
        state = self.hass.data.get(STATE_ENTRIES, {}).get(self.entry_id)
        phone = state.phones.get(due.stream) if state else None
        if phone is None:
            return False
        snapshot = phone.snapshot
        row = phone.by_id.get(due.data["occurrence_id"])
        clock, sign = advanced.FORECAST_TYPES[due.binding.kind]
        return (snapshot.forecast_until is not None and now < snapshot.forecast_until and row is not None
                and getattr(row, clock) + due.binding.offset * sign == due.at
                and not self.superseded(due.stream, snapshot, row)
                and advanced.matches_forecast(due.binding.config, scope, due.stream, snapshot, row))

    def _event_due(self, bindings, projection, now, next_times):
        for key, event in tuple(self.events.items()):
            at = _read_time(event["at"])
            binding = bindings.get(event["binding"])
            if (key in self.spent or now > at + advanced.DAY or not _record_is_authorized(projection, event)):
                self.events.pop(key)
                self.live_events.discard(key)
                continue
            if binding is None:
                next_times.append(at + advanced.DAY + timedelta(seconds=1))
                continue
            _, scope = self.scoped(binding)
            if scope is None or not _event_matches(binding, projection, scope, event):
                self.events.pop(key)
                self.live_events.discard(key)
                continue
            if at > now:
                if event.get("suspended"):
                    self.events[key] = event | {"suspended": False}
                self.live_events.add(key)
                next_times.append(at)
                continue
            maximum_lateness = max(binding.tolerance, advanced.NORMAL_LATENESS if key in self.live_events else timedelta(0))
            self.events.pop(key)
            self.live_events.discard(key)
            if not event.get("suspended") and maximum_lateness and now - at <= maximum_lateness:
                yield Due(key, binding, event["stream"], at, event)

    async def load(self):
        document = await async_load_store(self.store)
        if document is None:
            self.known, self.spent, self.events, self.skips = {}, {}, {}, {}
        else:
            if document.keys() != {"known", "spent", "events", "skips"}:
                raise ValueError
            for digest, since, expires, predicted, generation in document["known"].values():
                if not isinstance(digest, str) or len(digest) != 64 or type(generation) is not int or generation <= 0:
                    raise ValueError
                _read_time(since)
                _read_time(expires)
                for stamp in predicted.values():
                    _read_time(stamp)
            for expires in document["spent"].values():
                _read_time(expires)
            for seen, expires in document["skips"].values():
                if _read_time(expires) - _read_time(seen) != _SPENT_FORECAST:
                    raise ValueError
            for event in document["events"].values():
                event_uuid(event["stream"])
                event_uuid(event["event_id"])
                if (type(event["generation"]) is not int or event["generation"] <= 0
                        or event["delivery"] not in {"normal", "late"}
                        or event["kind"] not in {kind for kinds in advanced.REAL_TYPES.values() for kind in kinds}
                        or event["data"].keys() - set((*advanced.REFERENCE_ATTRIBUTES, "occurrence_id", "episode_id", "segment_id"))):
                    raise ValueError
                if not _read_time(event["origin"]) < _read_time(event["at"]) <= _read_time(event["origin"]) + advanced.DAY:
                    raise ValueError
            self.known, self.spent, self.events = document["known"], document["spent"], document["events"]
            self.skips = document["skips"]
        self.loaded = True

    async def run(self):
        try:
            if not self.loaded:
                await self.load()
            while self.dirty and self.ready and not self.hass.is_stopping:
                self.dirty = False
                await self.refresh()
        except (HomeAssistantError, OSError, AttributeError, KeyError, TypeError, ValueError, OverflowError) as err:
            if self.timer is not None:
                self.timer()
                self.timer = None
            self.loaded = False
            for binding in self.bindings.values():
                binding.armed.clear()
            self.live_events.clear()
            _LOG.warning("Horéveil local deadlines suspended after a scheduling or storage error")
            recoverable = isinstance(err, (HomeAssistantError, OSError)) and getattr(
                err, "reason", None,
            ) not in {"invalid", "quarantined"}
            if recoverable and not self.retried and self.ready and not self.hass.is_stopping:
                self.retried = True
                self.timer = async_track_point_in_utc_time(self.hass, self.wake, dt_util.utcnow() + _RETRY_DELAY)
        finally:
            self.task = None

    async def refresh(self):
        now = dt_util.utcnow()
        before = self.document()
        next_times = []
        due = []
        self.spent = {key: stamp for key, stamp in self.spent.items() if _read_time(stamp) > now}
        self.skips = {key: row for key, row in self.skips.items() if _read_time(row[1]) > now}
        skips = self.incoming_skips.copy()
        self.skips.update(skips)
        resets = self.coverage_resets.copy()
        self.known = {key: row for key, row in self.known.items()
                      if _read_time(row[2]) > now and key.partition("/")[0] not in resets}
        incoming = self.incoming.copy()
        for key, event in incoming.items():
            self.events.setdefault(key, event)
        if resets:
            for key, event in self.events.items():
                if event["binding"] in resets:
                    self.events[key] = event | {"suspended": True}
        bindings = {}
        for binding in self.bindings.values():
            projection, scope = self.scoped(binding)
            if scope is None:
                binding.armed.clear()
                continue
            if binding.kind in advanced.FORECAST_TYPES:
                due.extend(self._forecast_due(binding, projection, scope, now, next_times))
            else:
                bindings[binding.key] = binding
        projection = self.hass.data.get(CATALOG_ENTRIES, {}).get(self.entry_id)
        if projection is not None and self.entry_id in self.hass.data.get(EVENT_RECEIVERS, {}):
            due.extend(self._event_due(bindings, projection, now, next_times))
        claimed = {}
        for item in due:
            if item.key in self.spent:
                continue
            retention = _SPENT_FORECAST if item.binding.kind in advanced.FORECAST_TYPES else advanced.DAY
            self.spent[item.key] = (now + retention).isoformat()
            claimed[item.key] = item
        document = self.document()
        if document != before:
            if self.hass.is_stopping:
                return
            await self.store.async_save(document)
            if self.hass.is_stopping or await async_load_store(self.store) != document:
                raise StoreReadError("indeterminate")
        for key in incoming:
            self.incoming.pop(key, None)
        for key, change in skips.items():
            if self.incoming_skips.get(key) is change:
                self.incoming_skips.pop(key)
        self.coverage_resets.difference_update(resets)
        self.retried = False
        for item in claimed.values():
            self.validate_and_fire(item)
        if self.ready and not self.hass.is_stopping:
            next_times.extend(_read_time(stamp) for stamp in self.spent.values())
            next_times.extend(_read_time(row[2]) for row in self.known.values())
            next_times.extend(_read_time(row[1]) for row in self.skips.values())
            if self.timer is not None:
                self.timer()
            self.timer = (async_track_point_in_utc_time(self.hass, self.wake, min(next_times))
                          if next_times else None)

    def document(self):
        # Never pass live mutable mappings to Store.
        return {"known": self.known.copy(), "spent": self.spent.copy(), "events": self.events.copy(),
                "skips": self.skips.copy()}

    def validate_and_fire(self, due):
        binding = due.binding
        if not self.ready or self.hass.is_stopping or not any(item is binding for item in self.bindings.values()):
            return
        projection, scope = self.scoped(binding)
        if scope is None:
            return
        now = dt_util.utcnow()
        if now < due.at:
            return
        if binding.kind in advanced.FORECAST_TYPES:
            if self._current_forecast(due, projection, scope, now):
                self.fire(binding, due.data | {"scheduled_at": due.at.isoformat()})
        elif (self.entry_id in self.hass.data.get(EVENT_RECEIVERS, {})
              and _record_is_authorized(projection, due.data)
              and _event_matches(binding, projection, scope, due.data)):
            self.fire(binding, self.event_data(due.data) | {"scheduled_at": due.at.isoformat()})

    def fire(self, binding, data):
        self.hass.async_run_hass_job(binding.job, {"trigger": binding.trigger_data | {
            "platform": "device", "type": binding.kind, **data,
        }})


@callback
def scheduler_for(hass, entry_id):
    schedulers = hass.data.setdefault(SCHEDULERS, {})
    if (scheduler := schedulers.get(entry_id)) is None:
        scheduler = schedulers[entry_id] = Scheduler(hass, entry_id)
        if entry_id in hass.data.get(READY, ()):
            scheduler.set_ready(True)
    return scheduler


async def async_attach(hass, config, action, trigger_info):
    device = device_registry.async_get(hass).async_get(config["device_id"])
    if device is None:
        raise HomeAssistantError("Horéveil device unavailable")
    scheduler = scheduler_for(hass, device.config_entry_id)
    trigger_data = trigger_info["trigger_data"]
    state = (trigger_info.get("variables") or {}).get("this") or {}
    automation = getattr(unwrap(action), "__self__", None)
    owner = (getattr(automation, "unique_id", None) or state.get("attributes", {}).get("id")
             or getattr(automation, "entity_id", None) or state.get("entity_id") or trigger_info["name"])
    offset = advanced.as_delta(config.get("offset", {}))
    tolerance = advanced.as_delta(config.get("catch_up", {}))
    key = _key(trigger_info["domain"], owner, config.get("id"),
               config["device_id"], config["type"], *(config.get(field, advanced.ALL) for field in advanced.FILTERS),
               offset.total_seconds())
    return scheduler.attach(Binding(config, HassJob(action), trigger_data, key, offset, tolerance))
