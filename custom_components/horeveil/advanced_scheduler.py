"""Schedule local Horéveil deadlines with one native timer per receiver entry."""

import asyncio
from bisect import bisect_left, bisect_right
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
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from . import advanced_automation as advanced
from .catalog_devices import signal
from .const import CATALOG_ENTRIES, EVENT_RECEIVERS, STATE_ENTRIES
from .device_trigger import _target
from .diagnostic_journal import JOURNAL, observe
from .realtime import event_uuid
from .schedule_runtime import READY, SCHEDULERS, diagnostic_signal, schedule_store
from .state_snapshot import TARGET_RETENTION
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
    generation: int | None = None
    target_epoch: int | None = None


def _target_metadata(phone, row):
    if (item := phone.target_metadata.get(row)) is None:
        target = row.target_at.isoformat()
        sound = getattr(row, "sound_start", None)
        item = _key(row.occurrence_id, row.category_id, target), [target, sound.isoformat() if sound else None]
        phone.target_metadata[row] = item
    return item


def _pack_arms(document):
    """Share wire rows between rules while keeping their arm membership separate."""
    if not (arms := document.get("target_arms")):
        return document
    rows = []
    indexes = {}
    packed = {}
    for key, (stream, generation, epoch, suspended, members) in arms.items():
        ids = []
        for identity, pair in members.items():
            row = (stream, generation, epoch, identity, *pair)
            index = indexes.get(row)
            if index is None:
                index = indexes[row] = len(rows)
                rows.append(list(row))
            ids.append(index)
        packed[key] = [stream, generation, epoch, suspended, ids]
    return document | {"target_arms": packed, "target_rows": rows}


def _unpack_arms(document):
    rows = document.get("target_rows", [])
    for stream, generation, epoch, identity, target, sound in rows:
        event_uuid(stream)
        if (type(generation) is not int or generation <= 0 or type(epoch) is not int or epoch <= 0
                or not isinstance(identity, str) or len(identity) != 64
                or not timedelta(0) <= _read_time(target) - _read_time(sound) <= advanced.DAY):
            raise ValueError
    arms = {}
    for key, (stream, generation, epoch, suspended, indexes) in document.get("target_arms", {}).items():
        event_uuid(stream)
        if (type(generation) is not int or generation <= 0 or type(epoch) is not int or epoch <= 0
                or type(suspended) is not bool or not indexes or not isinstance(indexes, list)):
            raise ValueError
        members = {}
        for index in indexes:
            if type(index) is not int or not 0 <= index < len(rows):
                raise ValueError
            row = rows[index]
            if row[:3] != [stream, generation, epoch] or row[3] in members:
                raise ValueError
            members[row[3]] = row[4:]
        arms[key] = [stream, generation, epoch, suspended, members]
    return arms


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
        self.target_arms = {}
        self.target_resets = set()
        self.spent = {}
        self.events = {}
        self.incoming = {}
        self.skips = {}
        self.incoming_skips = {}
        self.live_events = set()
        self.pending_count = 0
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
            self._set_pending(0)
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
        observe(self.hass, "scheduler", "occurrence_changed", entry=self.entry_id, stream=fact.stream_id,
                sequence=fact.sequence, kind=fact.event_type)
        self.changed()

    def _set_pending(self, pending):
        if self.pending_count != pending:
            self.pending_count = pending
            if JOURNAL in self.hass.data:
                async_dispatcher_send(self.hass, diagnostic_signal(self.entry_id))

    def _note(self, code, binding=None, stream=None, reference=None, **details):
        if JOURNAL not in self.hass.data:
            return
        if binding is not None:
            details.update(kind=binding.kind, offset=int(binding.offset.total_seconds()))
        if reference is not None:
            details["reference"] = int(reference.timestamp())
        observe(self.hass, "scheduler", code, entry=self.entry_id, stream=stream, **details)

    def _note_arms(self, binding, previous, now, reset_streams):
        if JOURNAL not in self.hass.data:
            return
        state = self.hass.data.get(STATE_ENTRIES, {}).get(self.entry_id)
        next_arms = binding.armed
        for stream in previous.keys() | next_arms.keys():
            old_generation, before = previous.get(stream, (None, {}))
            generation, after = next_arms.get(stream, (None, {}))
            if old_generation == generation and before == after:
                continue
            _, sign = advanced.FORECAST_TYPES[binding.kind]
            added = [at for key, at in after.items() if before.get(key) != at or old_generation != generation]
            removed = sum(1 for key, at in before.items() if at > now and key not in after)
            if added:
                self._note("recalculated" if before else "scheduled", binding, stream,
                           min(added) - binding.offset * sign, generation=generation, affected=len(added))
            if removed:
                phone = state.phones.get(stream) if state else None
                reason = "indeterminate"
                if state and state.forecast_streams is not None and stream not in state.forecast_streams:
                    reason = "source_dissociated"
                elif stream in reset_streams:
                    reason = "sharing_changed"
                elif phone is not None:
                    snapshot = phone.snapshot
                    if "forecast" not in snapshot.scope:
                        reason = "sharing_disabled"
                    elif snapshot.forecast_until is None:
                        reason = "coverage_insufficient"
                    elif snapshot.forecast_until <= now:
                        reason = "forecast_expired"
                    elif added:
                        reason = "recalculated"
                self._note("cancelled", binding, stream, affected=removed, generation=old_generation)
                self._note(reason, binding, stream, affected=removed, generation=old_generation)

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
                self._note("handed_off", binding, fact.stream_id, stamp, sequence=fact.sequence)
                continue
            at = stamp + binding.offset
            # Late ingress and local recovery have separate policies.
            if at < now or fact.consent_generation is None:
                self._note("tolerance_exceeded" if at < now else "indeterminate",
                           binding, fact.stream_id, stamp, sequence=fact.sequence)
                continue
            identity = fact.audio_start_episode or fact.event_id
            key = _key(binding.key, fact.stream_id, identity)
            if key not in self.incoming and key not in self.events:
                self._note("already_handled" if key in self.spent else "scheduled", binding, fact.stream_id, stamp,
                           sequence=fact.sequence, generation=fact.consent_generation)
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
            if snapshot.targets is not None and snapshot.generated_at > now:
                next_times.append(snapshot.generated_at)
                continue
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
                    }, snapshot.generation if snapshot.targets is not None else None, snapshot.target_epoch)
            if first is not None:
                binding.armed[stream] = (snapshot.generation, future)
                next_times.append(first)
            if binding.tolerance:
                self.known[known_key] = [
                    snapshot.digest, since.isoformat(), snapshot.forecast_until.isoformat(),
                    {key: at.isoformat() for key, at in future.items()}, snapshot.generation,
                ]
            if binding.kind == "after_target" and snapshot.target_epoch is not None:
                yield from self._continued_due(
                    binding, scope, stream, phone, rows, old, now, next_times, known_key,
                )

    def _continued_due(self, binding, scope, stream, phone, rows, watched, now, next_times, known_key):
        snapshot = phone.snapshot
        previous = self.target_arms.get(known_key)
        identity = [stream, snapshot.generation, snapshot.target_epoch]
        armed = previous[4] if previous is not None and previous[:3] == identity else {}
        suspended = bool(previous and previous[3])
        retained = {}
        generation, live = binding.armed.get(stream, (snapshot.generation, {}))
        next_due = None
        category = advanced.category_selection(binding.config, scope, stream)
        needs_filter = (binding.config.get("mode", advanced.ALL) != advanced.ALL
                        or category is not None and binding.config.get("alarm", advanced.ALL) != advanced.ALL)
        for ref in snapshot.targets.references.values():
            if (ref.status not in {"pending", "passed"} or now >= ref.expires_at
                    or not advanced.authorizes_continuation(binding.config, scope, stream, snapshot, ref)):
                continue
            key, _ = _target_metadata(phone, ref)
            if key not in armed:
                continue
            target, sound = armed[key]
            at = ref.target_at + binding.offset
            spent = _key(binding.key, snapshot.installation_id, ref.occurrence_id)
            if spent in self.spent or at >= min(snapshot.forecast_until, ref.expires_at):
                continue
            if self.superseded(stream, snapshot, ref):
                if at > now or not suspended and now - at <= binding.tolerance:
                    retained[key] = armed[key]
                continue
            if at > now:
                retained[key] = armed[key]
                live[key] = at
                next_due = at if next_due is None else min(next_due, at)
            elif ((watched.get(key, watched.get(spent)) == at and now - at <= advanced.NORMAL_LATENESS)
                  or not suspended and binding.tolerance and now - at <= binding.tolerance):
                yield Due(spent, binding, stream, at, {
                    "occurrence_id": ref.occurrence_id, "alarm_id": ref.alarm_id,
                    "category_id": ref.category_id, "target_at": target, "sound_start": sound,
                }, snapshot.generation, snapshot.target_epoch)
        start = bisect_left(rows, now - binding.offset, key=lambda row: row.target_at)
        for index in range(start, len(rows)):
            row = rows[index]
            at = row.target_at + binding.offset
            if at >= snapshot.forecast_until:
                break
            if needs_filter and not advanced.matches_forecast(binding.config, scope, stream, snapshot, row):
                continue
            if row.target_at > now + advanced.DAY:
                next_times.append(row.target_at - advanced.DAY)
                break
            key, pair = _target_metadata(phone, row)
            if self.superseded(stream, snapshot, row):
                if key in armed and at > now:
                    retained[key] = armed[key]
            elif at > now:
                retained[key] = pair
        if live:
            binding.armed[stream] = (generation, live)
        if next_due is not None:
            next_times.append(next_due)
        if retained:
            self.target_arms[known_key] = [*identity, False, retained]
        else:
            self.target_arms.pop(known_key, None)

    def superseded(self, stream, snapshot, row):
        if not (self.skips or self.incoming_skips):
            return False
        key = _key(stream, row.occurrence_id)
        change = self.incoming_skips.get(key) or self.skips.get(key)
        return change is not None and snapshot.generated_at <= _read_time(change[0])

    def _current_forecast_data(self, due, scope, now):
        state = self.hass.data.get(STATE_ENTRIES, {}).get(self.entry_id)
        phone = state.phones.get(due.stream) if state else None
        if phone is None:
            return None
        snapshot = phone.snapshot
        row = phone.by_id.get(due.data["occurrence_id"])
        clock, sign = advanced.FORECAST_TYPES[due.binding.kind]
        if due.generation is not None:
            if (due.stream in self.target_resets or snapshot.targets is None or snapshot.generation != due.generation
                    or snapshot.target_epoch != due.target_epoch
                    or now < snapshot.generated_at or snapshot.forecast_until is None or now >= snapshot.forecast_until):
                return None
            identity = due.data["occurrence_id"], due.data["category_id"], _read_time(due.data["target_at"])
            if row is None or (row.occurrence_id, row.category_id, row.target_at) != identity:
                if due.binding.kind != "after_target" or due.target_epoch is None:
                    return None
                row = snapshot.targets.references.get(identity)
                if (row is not None and row.status in {"pending", "passed"} and now < row.expires_at
                        and row.target_at + due.binding.offset == due.at
                        and not self.superseded(due.stream, snapshot, row)
                        and advanced.authorizes_continuation(due.binding.config, scope, due.stream, snapshot, row)):
                    return due.data
                return None
        if (snapshot.forecast_until is not None and now < snapshot.forecast_until and row is not None
                and getattr(row, clock) + due.binding.offset * sign == due.at
                and not self.superseded(due.stream, snapshot, row)
                and advanced.matches_forecast(due.binding.config, scope, due.stream, snapshot, row)):
            return due.data | {"category_id": row.category_id, "target_at": row.target_at.isoformat(),
                               "sound_start": row.sound_start.isoformat()}
        return None

    def _event_due(self, bindings, projection, now, next_times):
        for key, event in tuple(self.events.items()):
            at = _read_time(event["at"])
            binding = bindings.get(event["binding"])
            reason = None
            if key in self.spent:
                reason = "already_handled"
            elif now > at + advanced.DAY:
                reason = "event_expired"
            elif not _record_is_authorized(projection, event):
                reason = "sharing_changed"
            if reason is not None:
                self.events.pop(key)
                self.live_events.discard(key)
                self._note(reason, binding, event["stream"], _read_time(event["origin"]))
                continue
            if binding is None:
                next_times.append(at + advanced.DAY + timedelta(seconds=1))
                continue
            _, scope = self.scoped(binding)
            if scope is None or not _event_matches(binding, projection, scope, event):
                self.events.pop(key)
                self.live_events.discard(key)
                self._note("filter_mismatch" if scope is not None else "cancelled",
                           binding, event["stream"], _read_time(event["origin"]))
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
            else:
                self._note("cancelled" if event.get("suspended") else "tolerance_exceeded",
                           binding, event["stream"], _read_time(event["origin"]))

    async def load(self):
        document = await async_load_store(self.store)
        if document is None:
            self.known, self.spent, self.events, self.skips = {}, {}, {}, {}
            self.target_arms = {}
        else:
            fields = {"known", "spent", "events", "skips"}
            if document.keys() not in (fields, fields | {"target_arms", "target_rows"}):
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
            self.target_arms = _unpack_arms(document)
        self.loaded = True

    async def _save_document(self, document):
        stored = _pack_arms(document)
        await self.store.async_save(stored)
        if self.hass.is_stopping or await async_load_store(self.store) != stored:
            raise StoreReadError("indeterminate")

    def _prune_target_arms(self, now, resets, target_resets):
        state = self.hass.data.get(STATE_ENTRIES, {}).get(self.entry_id)
        confirmed = {}
        for key, (stream, generation, epoch, suspended, arms) in tuple(self.target_arms.items()):
            phone = state.phones.get(stream) if state else None
            snapshot = phone.snapshot if phone is not None else None
            if (stream in target_resets or snapshot is None or snapshot.targets is None or snapshot.generation != generation
                    or snapshot.target_epoch != epoch
                    or snapshot.forecast_until is None or now >= snapshot.forecast_until):
                del self.target_arms[key]
                continue
            if stream not in confirmed:
                # Previously armed rows fall within the proof lifetime or the 24-hour arming window.
                lower = bisect_right(phone.by_target, now - TARGET_RETENTION, key=lambda row: row.target_at)
                upper = bisect_right(phone.by_target, now + advanced.DAY, key=lambda row: row.target_at)
                confirmed[stream] = {_target_metadata(phone, row)[0] for row in phone.by_target[lower:upper]}
                confirmed[stream].update(
                    _target_metadata(phone, ref)[0] for ref in snapshot.targets.references.values()
                    if ref.status in {"pending", "passed"} and now < ref.expires_at
                )
            current = confirmed[stream]
            remaining = arms if arms.keys() <= current else {
                identity: pair for identity, pair in arms.items() if identity in current
            }
            if remaining:
                self.target_arms[key] = [stream, generation, epoch, suspended or key.partition("/")[0] in resets, remaining]
            else:
                del self.target_arms[key]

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
            self._set_pending(0)
            self._note("schedule_error")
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
        target_resets = self.target_resets.copy()
        self.target_resets.difference_update(target_resets)
        self._prune_target_arms(now, resets, target_resets)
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
            previous = binding.armed
            projection, scope = self.scoped(binding)
            if scope is None:
                binding.armed = {}
                if previous:
                    self._note("cancelled", binding, affected=sum(len(arms) for _, arms in previous.values()))
                continue
            if binding.kind in advanced.FORECAST_TYPES:
                due.extend(self._forecast_due(binding, projection, scope, now, next_times))
                self._note_arms(binding, previous, now, target_resets)
            else:
                bindings[binding.key] = binding
        projection = self.hass.data.get(CATALOG_ENTRIES, {}).get(self.entry_id)
        if projection is not None and self.entry_id in self.hass.data.get(EVENT_RECEIVERS, {}):
            due.extend(self._event_due(bindings, projection, now, next_times))
        claimed = {}
        for item in sorted(due, key=lambda item: item.at):
            if item.key in self.spent:
                self._note("already_handled", item.binding, item.stream)
                continue
            retention = _SPENT_FORECAST if item.binding.kind in advanced.FORECAST_TYPES else advanced.DAY
            self.spent[item.key] = (now + retention).isoformat()
            claimed[item.key] = item
        document = self.document()
        if document != before:
            if self.hass.is_stopping:
                return
            try:
                await self._save_document(document)
            except BaseException:
                self.target_resets.update(target_resets)
                raise
        for key in incoming:
            self.incoming.pop(key, None)
        for key, change in skips.items():
            if self.incoming_skips.get(key) is change:
                self.incoming_skips.pop(key)
        self.coverage_resets.difference_update(resets)
        self.retried = False
        uncalled = [item.key for item in claimed.values()
                    if not self.validate_and_fire(item) and item.binding.kind == "after_target"]
        if uncalled:
            for key in uncalled:
                self.spent.pop(key)
            if not self.hass.is_stopping:
                await self._save_document(self.document())
                self.dirty = True
        if self.ready and not self.hass.is_stopping:
            pending = sum(len(arms) for binding in self.bindings.values() for _, arms in binding.armed.values())
            pending += sum(key in self.events and not self.events[key].get("suspended") for key in self.live_events)
            self._set_pending(pending)
            next_times.extend(_read_time(stamp) for stamp in self.spent.values())
            next_times.extend(_read_time(row[2]) for row in self.known.values())
            next_times.extend(_read_time(row[1]) for row in self.skips.values())
            if self.target_arms:
                earliest = min(pair[0] for _, _, _, _, arms in self.target_arms.values() for pair in arms.values())
                next_times.append(_read_time(earliest) + TARGET_RETENTION)
            if self.timer is not None:
                self.timer()
            self.timer = (async_track_point_in_utc_time(self.hass, self.wake, min(next_times))
                          if next_times else None)

    def document(self):
        # Never pass live mutable mappings to Store.
        document = {"known": self.known.copy(), "spent": self.spent.copy(), "events": self.events.copy(),
                    "skips": self.skips.copy()}
        if self.target_arms:
            document["target_arms"] = self.target_arms.copy()
        return document

    def validate_and_fire(self, due):
        binding = due.binding
        if not self.ready or self.hass.is_stopping or not any(item is binding for item in self.bindings.values()):
            return False
        projection, scope = self.scoped(binding)
        if scope is None:
            return False
        now = dt_util.utcnow()
        if now < due.at:
            return False
        if binding.kind in advanced.FORECAST_TYPES:
            if (data := self._current_forecast_data(due, scope, now)) is not None:
                self.fire(binding, data | {"scheduled_at": due.at.isoformat()})
                clock, _ = advanced.FORECAST_TYPES[binding.kind]
                self._note("handed_off", binding, due.stream, _read_time(data[clock]), generation=due.generation)
                if now - due.at > advanced.NORMAL_LATENESS:
                    self._note("caught_up", binding, due.stream, _read_time(data[clock]), generation=due.generation)
                return True
        elif (self.entry_id in self.hass.data.get(EVENT_RECEIVERS, {})
              and _record_is_authorized(projection, due.data)
              and _event_matches(binding, projection, scope, due.data)):
            self.fire(binding, self.event_data(due.data) | {"scheduled_at": due.at.isoformat()})
            self._note("handed_off", binding, due.stream, _read_time(due.data["origin"]))
            if now - due.at > advanced.NORMAL_LATENESS:
                self._note("caught_up", binding, due.stream, _read_time(due.data["origin"]))
            return True
        self._note("indeterminate", binding, due.stream)
        return False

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
