"""Persist one coherent state projection for each authorized phone route."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
import re

from homeassistant.exceptions import HomeAssistantError

from .catalog import positive_number
from .const import DOMAIN, STATE_ENTRIES
from .diagnostic_journal import observe
from .pairing import _BackupExcludedStore
from .realtime import event_uuid
from .state_snapshot import SCOPES, decode_state
from .storage import StoreReadError, async_load_store

CLOCK_SKEW = timedelta(seconds=30)
TARGETS_CAPABILITY = "Horeveil-States-Forecast-Targets"
_DIGEST = re.compile(r"[a-f0-9]{64}", re.ASCII)
_GUARD_FIELDS = {"entry_id", "stream_id", "received_at", "revision", "generation", "scope", "digest"}


def _purge_quarantine(path):
    for copy in path.parent.glob(path.name + ".corrupt.*"):
        copy.unlink(missing_ok=True)


class StateReceiver:
    def __init__(self, hass, routes, *, clock=lambda: datetime.now(UTC), retire_devices=None):
        self._hass = hass
        self._routes = routes
        self._clock = clock
        self._retire_devices = retire_devices

    def _store(self, pairing_id, *, guard=False):
        prefix = "states_guard" if guard else "states"
        return _BackupExcludedStore(
            self._hass, 1, f".cache/{DOMAIN}.{prefix}_{event_uuid(pairing_id)}", private=True, atomic_writes=True,
        )

    async def _read(self, entry_id, pairing_id, stream):
        guard = await async_load_store(self._store(pairing_id, guard=True))
        document = await async_load_store(self._store(pairing_id))
        if guard is None and document is None:
            return None, None
        try:
            if (guard is None or not _GUARD_FIELDS <= guard.keys() <= _GUARD_FIELDS | {"target_epoch"}
                    or guard["entry_id"] != entry_id or guard["stream_id"] != stream
                    or not positive_number(guard["revision"]) or not positive_number(guard["generation"])
                    or not isinstance(guard["scope"], list) or not SCOPES.issuperset(guard["scope"])
                    or sorted(set(guard["scope"])) != guard["scope"] or not _DIGEST.fullmatch(guard["digest"])):
                raise ValueError
            epoch = guard.get("target_epoch")
            if "target_epoch" in guard and (not positive_number(epoch) or epoch > guard["revision"]):
                raise ValueError
            received = datetime.fromisoformat(guard["received_at"])
            if received.tzinfo is None:
                raise ValueError
            if document is None:
                return guard, None
            if document.keys() != {"body"}:
                raise ValueError
            snapshot = decode_state(document["body"].encode("utf-8"))
            if snapshot.stream_id != stream:
                raise ValueError
            if snapshot.digest != guard["digest"]:
                if snapshot.revision < guard["revision"]:
                    return guard, None  # The guard was committed ahead of its payload.
                raise ValueError
            if (snapshot.generated_at > received + CLOCK_SKEW
                    or snapshot.revision != guard["revision"] or snapshot.generation != guard["generation"]
                    or snapshot.scope != frozenset(guard["scope"])
                    or epoch is not None and (snapshot.targets is None or snapshot.forecast_until is None)):
                raise ValueError
            return guard, (replace(snapshot, target_epoch=epoch), received.astimezone(UTC))
        except (AttributeError, TypeError, ValueError, OverflowError):
            raise StoreReadError("invalid") from None

    async def _write(self, store, record):
        if self._hass.is_stopping:
            raise StoreReadError("unavailable")
        await store.async_save(record)
        if self._hass.is_stopping or await async_load_store(store) != record or self._hass.is_stopping:
            raise StoreReadError("indeterminate")

    def _project(self, entry_id, stream, record):
        if projection := self._hass.data.get(STATE_ENTRIES, {}).get(entry_id):
            projection.update(stream, record)

    def invalidate_route(self, grant):
        self._project(grant["entry_id"], grant["stream_id"], None)

    async def async_restore(self, entry_id, active):
        routes = await self._routes.async_state_routes(entry_id, active)
        for pairing_id, stream in routes:
            try:
                _, record = await self._read(entry_id, pairing_id, stream)
            except StoreReadError:
                record = None
            self._project(entry_id, stream, record)

    async def async_status(self, pairing_id):
        route = await self._routes.async_state_route(pairing_id)
        if route is None:
            return {"Horeveil-States-Access": "disabled"}
        entry_id, stream = route
        try:
            guard, record = await self._read(entry_id, str(pairing_id), stream)
        except StoreReadError:
            self._project(entry_id, stream, None)
            raise
        self._project(entry_id, stream, record)
        result = {"Horeveil-States-Access": "enabled", "Horeveil-States-Status": "empty"}
        if not self._hass.is_stopping and entry_id in self._hass.data.get(STATE_ENTRIES, {}):
            result[TARGETS_CAPABILITY] = "1"
        if guard is not None:
            result.update({"Horeveil-States-Status": "available" if record is not None else "missing",
                           "Horeveil-States-Revision": str(guard["revision"]),
                           "Horeveil-States-Consent-Generation": str(guard["generation"]),
                           "Horeveil-States-Digest": guard["digest"]})
        return result

    async def async_receive(self, association, snapshot, body):
        if snapshot.installation_id != str(association.installation_id):
            return HTTPStatus.FORBIDDEN, {"result": "installation_mismatch"}
        route = await self._routes.async_state_route(association.pairing_id)
        if route is None:
            return HTTPStatus.FORBIDDEN, {"result": "states_not_authorized"}
        entry_id, stream = route
        if stream != snapshot.stream_id:
            return HTTPStatus.CONFLICT, {"result": "stream_mismatch"}
        if self._hass.is_stopping or entry_id not in self._hass.data.get(STATE_ENTRIES, {}):
            return HTTPStatus.SERVICE_UNAVAILABLE, {"result": "receiver_unavailable"}
        received = self._clock()
        if snapshot.generated_at > received + CLOCK_SKEW:
            return HTTPStatus.BAD_REQUEST, {"result": "invalid_state_clock"}
        pairing = str(association.pairing_id)
        result = "accepted"
        epoch = None
        try:
            guard, record = await self._read(entry_id, pairing, stream)
            if record is None:
                self._project(entry_id, stream, None)
            if guard is not None:
                if snapshot.revision < guard["revision"]:
                    return HTTPStatus.CONFLICT, {"result": "state_revision_old"}
                if snapshot.revision == guard["revision"]:
                    if snapshot.digest != guard["digest"]:
                        return HTTPStatus.CONFLICT, {"result": "state_revision_conflict"}
                    received = datetime.fromisoformat(guard["received_at"])
                    result = "duplicate" if record is not None else "restored"
                if (snapshot.generation < guard["generation"]
                        or snapshot.generation == guard["generation"] and snapshot.scope != frozenset(guard["scope"])):
                    return HTTPStatus.CONFLICT, {"result": "state_consent_generation_conflict"}
            if result == "accepted":
                if snapshot.targets is not None and snapshot.forecast_until is not None:
                    prior = guard.get("target_epoch") if guard and guard["generation"] == snapshot.generation else None
                    epoch = prior or snapshot.revision
                updated_guard = {
                    "entry_id": entry_id, "stream_id": stream, "received_at": received.isoformat(),
                    "revision": snapshot.revision, "generation": snapshot.generation,
                    "scope": sorted(snapshot.scope), "digest": snapshot.digest,
                }
                if epoch is not None:
                    updated_guard["target_epoch"] = epoch
                await self._write(self._store(pairing, guard=True), updated_guard)
            else:
                epoch = guard.get("target_epoch")
            if result != "duplicate":
                await self._write(self._store(pairing), {"body": body.decode("utf-8")})
        except (HomeAssistantError, OSError):
            self._project(entry_id, stream, None)
            raise
        self._project(entry_id, stream, (replace(snapshot, target_epoch=epoch), received))
        if result == "accepted":
            details = {"entry": entry_id, "phone": pairing, "stream": stream,
                       "revision": snapshot.revision, "generation": snapshot.generation}
            if not snapshot.scope or (guard is not None and set(guard["scope"]) - snapshot.scope):
                observe(self._hass, "states", "sharing_disabled" if not snapshot.scope else "sharing_changed", **details)
            if guard is not None and guard["generation"] != snapshot.generation:
                observe(self._hass, "states", "generation_changed", **details)
        return HTTPStatus.OK, {"result": result, "revision": snapshot.revision,
                               "consent_generation": snapshot.generation, "digest": snapshot.digest}

    async def async_retire(self, pairing_id, grant=None):
        guard_store = self._store(pairing_id, guard=True)
        if grant is None:
            try:
                guard = await async_load_store(guard_store)
                if guard is not None and isinstance(guard["entry_id"], str):
                    grant = {"entry_id": guard["entry_id"], "stream_id": event_uuid(guard["stream_id"])}
            except (StoreReadError, KeyError, ValueError):
                pass
        if grant is not None:
            entry_id, stream = grant["entry_id"], grant["stream_id"]
            self._project(entry_id, stream, None)
            if self._retire_devices is not None:
                self._retire_devices(entry_id, stream)
        for store in (self._store(pairing_id), guard_store):
            await store.async_remove()
            await asyncio.to_thread(_purge_quarantine, Path(store.path))
