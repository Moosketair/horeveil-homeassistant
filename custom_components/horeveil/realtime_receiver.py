"""Durable grants and cursors for the signed realtime receiver."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http import HTTPStatus
import json
from pathlib import Path
import re
from time import monotonic
from uuid import UUID, uuid4

from homeassistant.exceptions import HomeAssistantError

from .catalog import Catalog, parse_catalog, positive_number
from .const import CATALOG_ENTRIES, DOMAIN, EVENT_RECEIVERS, STATE_ENTRIES
from .diagnostic_journal import observe
from .pairing import Association, _BackupExcludedStore
from .realtime import MAX_SEQUENCE, RealtimeEvent, event_uuid
from .state_receiver import StateReceiver
from .storage import StoreReadError, async_load_store

_MAX_GRANTS = 64
_RECENT = 128
_ENTRY_ID = re.compile(r"[0-9a-zA-Z_]{1,64}", re.ASCII)
_FINGERPRINT = re.compile(r"[a-f0-9]{64}", re.ASCII)
_GRANT_FIELDS = {"entry_id", "stream_id", "allow_late", "cursor", "recent"}
_CHECKPOINT_FIELDS = {"revision", "generation", "digest", "scope"}


def _remove_quarantined_catalogs(path):
    for copy in path.parent.glob(path.name + ".corrupt.*"):
        copy.unlink(missing_ok=True)


def _validate_checkpoint(checkpoint):
    if (not isinstance(checkpoint, dict) or checkpoint.keys() != _CHECKPOINT_FIELDS
            or not all(positive_number(checkpoint[field]) for field in ("revision", "generation"))
            or not all(_FINGERPRINT.fullmatch(checkpoint[field]) for field in ("digest", "scope"))):
        raise ValueError


def _validate_cursor(cursor, recent):
    if (type(cursor) is not int or not 0 <= cursor <= MAX_SEQUENCE
            or not isinstance(recent, list) or len(recent) > _RECENT):
        raise ValueError
    previous = 0
    ids = set()
    episodes = set()
    for row in recent:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError
        sequence, event_id, fingerprint, episode = row
        if (type(sequence) is not int or not previous < sequence <= cursor
                or event_uuid(event_id) in ids or not _FINGERPRINT.fullmatch(fingerprint)):
            raise ValueError
        previous = sequence
        ids.add(event_id)
        if episode is not None:
            if event_uuid(episode) in episodes:
                raise ValueError
            episodes.add(episode)
    if previous != cursor:
        raise ValueError


def _cursor_digest(grant):
    return sha256(json.dumps([grant["cursor"], grant["recent"]], separators=(",", ":")).encode("ascii")).hexdigest()


class RealtimeReceiver:
    """Association registry callers serialize these operations with revocation."""

    def __init__(self, hass, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC), elapsed=monotonic,
                 retire_devices: Callable[[str | None, str], None] | None = None):
        self._hass = hass
        self._clock = clock
        self._elapsed = elapsed
        self._retire_devices = retire_devices
        self.diagnostic_routes = {}
        self.states = StateReceiver(hass, self, clock=clock, retire_devices=retire_devices)
        self._store = _BackupExcludedStore(
            hass, 1, f".cache/{DOMAIN}.realtime", private=True, atomic_writes=True,
        )

    def arrival(self) -> tuple[datetime, float]:
        return self._clock(), self._elapsed()

    async def _load(self) -> dict:
        try:
            data = await async_load_store(self._store)
        except StoreReadError:
            self.diagnostic_routes = {}
            self._invalidate_catalogs()
            raise
        if data is None:
            self._invalidate_catalogs()
            self._project_state_routes({})
            return {}
        try:
            grants = data["grants"]
            if (set(data) != {"grants"} or not isinstance(grants, dict) or len(grants) > _MAX_GRANTS):
                raise ValueError
            streams = set()
            for pairing_id, grant in grants.items():
                event_uuid(pairing_id)
                if (not isinstance(grant, dict) or not _GRANT_FIELDS <= grant.keys() <= _GRANT_FIELDS | {"catalog"}
                        or not _ENTRY_ID.fullmatch(grant["entry_id"]) or type(grant["allow_late"]) is not bool):
                    raise ValueError
                stream = event_uuid(grant["stream_id"])
                if stream in streams:
                    raise ValueError
                streams.add(stream)
                if "catalog" in grant:
                    _validate_checkpoint(grant["catalog"])
                _validate_cursor(grant["cursor"], grant["recent"])
        except (KeyError, TypeError, ValueError):
            self.diagnostic_routes = {}
            self._invalidate_catalogs()
            raise StoreReadError("invalid") from None
        self._project_state_routes(grants)
        return grants

    def _project_state_routes(self, grants):
        routes = {key: (grant["entry_id"], grant["stream_id"]) for key, grant in grants.items()}
        self.diagnostic_routes = routes
        # A grant whose projection is missing or unreadable still counts for global absence.
        for entry_id, projection in self._hass.data.get(STATE_ENTRIES, {}).items():
            projection.forecast_streams = frozenset(
                grant["stream_id"] for grant in grants.values() if grant["entry_id"] == entry_id
            )

    def _invalidate_catalogs(self):
        for projection in self._hass.data.get(CATALOG_ENTRIES, {}).values():
            projection.invalidate()
        for projection in self._hass.data.get(STATE_ENTRIES, {}).values():
            projection.invalidate()

    async def _save(self, grants: dict) -> None:
        if self._hass.is_stopping:
            raise StoreReadError("unavailable")
        await self._store.async_save({"grants": grants})
        # While Core stops, Store can return pending data from memory instead of disk.
        if self._hass.is_stopping or await self._load() != grants or self._hass.is_stopping:
            raise StoreReadError("indeterminate")

    async def async_public_grants(self) -> dict:
        return {
            key: {"entry_id": grant["entry_id"], "allow_late": grant["allow_late"]}
            for key, grant in (await self._load()).items()
        }

    async def async_stream(self, pairing_id: UUID) -> str | None:
        grant = (await self._load()).get(str(pairing_id))
        if grant and self._hass.config_entries.async_get_entry(grant["entry_id"]) is not None:
            return grant["stream_id"]
        return None

    async def _verified_state_route(self, key, grant):
        entry_id, stream = grant["entry_id"], grant["stream_id"]
        if self._hass.config_entries.async_get_entry(entry_id) is None:
            return None
        try:
            guard = await self._read_guard(key)
            if guard is not None and guard["stream_id"] != stream:
                raise StoreReadError("state_route_unavailable")
        except StoreReadError:
            if projection := self._hass.data.get(STATE_ENTRIES, {}).get(entry_id):
                projection.update(stream, None)
            raise
        return entry_id, stream

    async def async_state_route(self, pairing_id):
        key = str(pairing_id)
        if grant := (await self._load()).get(key):
            return await self._verified_state_route(key, grant)
        return None

    async def async_state_routes(self, entry_id, active):
        grants = await self._load()
        result = []
        for pairing in map(str, active):
            grant = grants.get(pairing)
            if grant is not None and grant["entry_id"] == entry_id:
                try:
                    route = await self._verified_state_route(pairing, grant)
                except StoreReadError:
                    continue
                if route is not None:
                    result.append((pairing, route[1]))
        return result

    def _catalog_store(self, key: str):
        return _BackupExcludedStore(
            self._hass, 1, f".cache/{DOMAIN}.catalog_{event_uuid(key)}", private=True, atomic_writes=True,
        )

    def _guard_store(self, key: str):
        return _BackupExcludedStore(
            self._hass, 1, f".cache/{DOMAIN}.catalog_guard_{event_uuid(key)}", private=True, atomic_writes=True,
        )

    async def _read_guard(self, key: str):
        guard = await async_load_store(self._guard_store(key))
        if guard is None:
            return None
        try:
            if guard.keys() != {"stream_id", "catalog", "cursor", "recent", "previous"}:
                raise ValueError
            if guard["stream_id"] is not None:
                event_uuid(guard["stream_id"])
            if guard["catalog"] is not None:
                _validate_checkpoint(guard["catalog"])
            if guard["previous"] is not None and not _FINGERPRINT.fullmatch(guard["previous"]):
                raise ValueError
            _validate_cursor(guard["cursor"], guard["recent"])
        except (TypeError, ValueError):
            raise StoreReadError("invalid") from None
        return guard

    async def _write_verified(self, store, record):
        if self._hass.is_stopping:
            raise StoreReadError("unavailable")
        await store.async_save(record)
        if self._hass.is_stopping or await async_load_store(store) != record or self._hass.is_stopping:
            raise StoreReadError("indeterminate")

    async def _save_guard(self, key, grant, checkpoint, *, previous=None):
        await self._write_verified(self._guard_store(key), {
            "stream_id": grant["stream_id"], "catalog": checkpoint, "cursor": grant["cursor"],
            "recent": grant["recent"], "previous": previous,
        })

    @staticmethod
    def _cursor_needs_repair(grant, guard):
        digest = _cursor_digest(grant)
        if digest == _cursor_digest(guard):
            return False
        if guard["cursor"] <= grant["cursor"] or guard["previous"] != digest:
            raise StoreReadError("catalog_cursor_mismatch")
        return True

    async def _repair_cursor(self, key, grants, grant, guard):
        if not self._cursor_needs_repair(grant, guard):
            return grant
        # The guard captured exactly the next durable consumption. Repair without publishing it.
        grants[key] = updated = grant | {"cursor": guard["cursor"], "recent": guard["recent"]}
        await self._save(grants)
        return updated

    async def _read_catalog(self, key: str) -> tuple[str | None, Catalog | None] | None:
        record = await async_load_store(self._catalog_store(key))
        if record is None:
            return None
        try:
            if record.keys() != {"stream_id", "body"}:
                raise ValueError
            stream = None if record["stream_id"] is None else event_uuid(record["stream_id"])
            if record["body"] is None:
                return stream, None
            if stream is None:
                raise ValueError
            raw = record["body"].encode("utf-8")
            catalog = parse_catalog(json.loads(raw), raw)
            if catalog.stream_id != stream:
                raise ValueError
            return stream, catalog
        except (AttributeError, TypeError, ValueError, RecursionError):
            raise StoreReadError("invalid") from None

    async def _save_catalog(self, key: str, stream: str | None, body: str | None) -> None:
        await self._write_verified(self._catalog_store(key), {"stream_id": stream, "body": body})

    def _project_catalog(self, grant, catalog: Catalog | None, *, pairing_id=None) -> None:
        if (projection := self._hass.data.get(CATALOG_ENTRIES, {}).get(grant["entry_id"])) is not None:
            projection.update(grant["stream_id"], catalog, pairing_id)
        elif self._retire_devices is not None:
            self._retire_devices(grant["entry_id"], grant["stream_id"])

    async def _verified_catalog(self, key: str, grant):
        try:
            expected = grant.get("catalog")
            try:
                guard = await self._read_guard(key)
            except StoreReadError:
                raise StoreReadError("catalog_guard_unavailable") from None
            if (guard is None and expected is not None) or (guard is not None and (
                guard["stream_id"] != grant["stream_id"] or guard["catalog"] != expected
            )):
                raise StoreReadError("catalog_guard_mismatch")
            if expected is not None:
                self._cursor_needs_repair(grant, guard)
            try:
                record = await self._read_catalog(key)
            except StoreReadError:
                raise StoreReadError("catalog_body_unavailable") from None
            if record is None:
                if expected is None:
                    return None, guard
                raise StoreReadError("catalog_missing")
            stream, catalog = record
            if stream != grant["stream_id"]:
                raise StoreReadError("catalog_stream_mismatch")
            if catalog is not None and catalog.checkpoint() == expected:
                return catalog, guard
            if catalog is None and expected is None:
                return None, guard
            raise StoreReadError("catalog_mismatch")
        except StoreReadError:
            self._project_catalog(grant, None)
            raise

    async def async_catalog_status(self, pairing_id: UUID) -> dict[str, str]:
        key = str(pairing_id)
        grant = (await self._load()).get(key)
        if grant is None or self._hass.config_entries.async_get_entry(grant["entry_id"]) is None:
            return {"Horeveil-Catalog-Status": "disabled"}
        checkpoint = grant.get("catalog")
        try:
            catalog, _ = await self._verified_catalog(key, grant)
        except StoreReadError as error:
            body_missing = error.reason in {"catalog_body_unavailable", "catalog_missing", "catalog_mismatch"}
            status = "missing" if checkpoint is not None and body_missing else "unavailable"
        else:
            status = "legacy" if catalog is None else "available" if catalog.enabled else "inactive"
        result = {"Horeveil-Catalog-Status": status}
        if checkpoint is not None:
            result.update({
                "Horeveil-Catalog-Revision": str(checkpoint["revision"]),
                "Horeveil-Catalog-Digest": checkpoint["digest"],
                "Horeveil-Consent-Generation": str(checkpoint["generation"]),
            })
        return result

    async def async_restore_catalogs(self, entry_id: str, active: tuple[UUID, ...]) -> None:
        grants = await self._load()
        for pairing_id in active:
            key = str(pairing_id)
            grant = grants.get(key)
            if grant is not None and grant["entry_id"] == entry_id:
                try:
                    catalog, _ = await self._verified_catalog(key, grant)
                    self._project_catalog(grant, catalog, pairing_id=key)
                except StoreReadError:
                    continue

    async def async_receive_catalog(self, association: Association, catalog: Catalog, body: bytes):
        if catalog.installation_id != str(association.installation_id):
            return HTTPStatus.FORBIDDEN, {"result": "installation_mismatch"}
        grants = await self._load()
        key = str(association.pairing_id)
        grant = grants.get(key)
        if grant is None or self._hass.config_entries.async_get_entry(grant["entry_id"]) is None:
            return HTTPStatus.FORBIDDEN, {"result": "events_not_authorized"}
        stream = grant["stream_id"]
        if catalog.stream_id != stream:
            return HTTPStatus.CONFLICT, {"result": "stream_mismatch"}
        current = grant.get("catalog")
        checkpoint = catalog.checkpoint()
        try:
            guard = await self._read_guard(key)
            if guard is not None and guard["stream_id"] != stream:
                self._project_catalog(grant, None)
                return HTTPStatus.CONFLICT, {"result": "catalog_stream_mismatch"}
            if current is not None and (guard is None or guard["catalog"] is None):
                raise StoreReadError("catalog_guard_missing")
            if guard is not None and guard["catalog"] is not None:
                self._cursor_needs_repair(grant, guard)
        except StoreReadError:
            self._project_catalog(grant, None)
            raise
        try:
            record = await self._read_catalog(key)
        except StoreReadError:
            self._project_catalog(grant, None)
            if guard is None or guard["catalog"] is None:
                raise
            record = None  # The independent cursor store still pins the authorized checkpoint.
        if record is not None and record[0] != stream:
            self._project_catalog(grant, None)
            return HTTPStatus.CONFLICT, {"result": "catalog_stream_mismatch"}
        staged = record[1].checkpoint() if record is not None and record[1] is not None else None
        anchored = guard["catalog"] if guard is not None else None
        if current != anchored or current != staged:
            self._project_catalog(grant, None)
        for previous in (current, staged, anchored):
            if previous is None:
                continue
            if catalog.revision < previous["revision"]:
                # A staged write may follow an acknowledged revision. Only resume forwards.
                return HTTPStatus.CONFLICT, {"result": "catalog_revision_old"}
            if catalog.revision == previous["revision"] and checkpoint != previous:
                return HTTPStatus.CONFLICT, {"result": "catalog_revision_conflict"}
            if catalog.generation < previous["generation"]:
                return HTTPStatus.CONFLICT, {"result": "consent_generation_old"}
            if catalog.generation == previous["generation"] and checkpoint["scope"] != previous["scope"]:
                return HTTPStatus.CONFLICT, {"result": "consent_generation_required"}

        result = "duplicate" if current == checkpoint and staged == checkpoint else "restored" if current == checkpoint else "accepted"
        try:
            if anchored is not None:
                grant = await self._repair_cursor(key, grants, grant, guard)
            if anchored != checkpoint:
                await self._save_guard(key, grant, checkpoint)
            if staged != checkpoint:
                # The separate payload pins a pending revision. Neither stream may publish a fact
                # while the payload and the deduplication store disagree.
                await self._save_catalog(key, stream, body.decode("utf-8"))
            await asyncio.to_thread(_remove_quarantined_catalogs, Path(self._catalog_store(key).path))
            if current != checkpoint:
                grants[key] = grant | {"catalog": checkpoint}
                await self._save(grants)
        except (HomeAssistantError, OSError):
            self._project_catalog(grant, None)
            raise
        self._project_catalog(grant, catalog, pairing_id=key)
        if result == "accepted" and current is not None and current["generation"] != catalog.generation:
            observe(self._hass, "catalog", "sharing_changed" if catalog.enabled else "sharing_disabled",
                    entry=grant["entry_id"], phone=key, stream=stream,
                    revision=catalog.revision, generation=catalog.generation)
        return HTTPStatus.OK, {"result": result, "revision": catalog.revision,
                               "consent_generation": catalog.generation, "digest": catalog.digest}

    async def async_configure(self, pairing_id: UUID, entry_id: str | None, allow_late: bool) -> None:
        grants = await self._load()
        key = str(pairing_id)
        previous = grants.get(key)
        if entry_id is None:
            if previous is not None:
                await self._retire(key, previous, None)
                del grants[key]
                await self._save(grants)
            return
        entry = self._hass.config_entries.async_get_entry(entry_id)
        if (not _ENTRY_ID.fullmatch(entry_id) or entry is None or entry.domain != DOMAIN
                or (previous is None and len(grants) >= _MAX_GRANTS)):
            raise ValueError("Invalid event destination")
        if previous is not None and previous["entry_id"] == entry_id:
            if previous["allow_late"] == allow_late:
                return
            grants[key] = previous | {"allow_late": allow_late}
        else:
            stream = str(uuid4())
            await self._retire(key, previous, stream)
            grants[key] = {"entry_id": entry_id, "stream_id": stream, "allow_late": allow_late,
                           "cursor": 0, "recent": []}
        await self._save(grants)
        if previous is None or previous["entry_id"] != entry_id:
            observe(self._hass, "events", "source_changed", entry=entry_id, phone=key, stream=grants[key]["stream_id"])

    async def _erase_catalog(self, key, stream):
        await self._save_catalog(key, stream, None)
        await asyncio.to_thread(_remove_quarantined_catalogs, Path(self._catalog_store(key).path))

    async def _retire(self, key, previous, stream, *, revoked=False):
        if previous is not None:
            self._project_catalog(previous, None)
            self.states.invalidate_route(previous)
            observe(self._hass, "events", "source_dissociated", entry=previous["entry_id"], phone=key,
                    stream=previous["stream_id"])
        try:
            await self._save_guard(key, {"stream_id": stream, "cursor": 0, "recent": []}, None)
        finally:
            # The pairing tombstone is already durable. Scrub the body even if the guard fails.
            if revoked:
                try:
                    await self._erase_catalog(key, stream)
                finally:
                    await self.states.async_retire(key, previous)
        if not revoked:
            try:
                await self._erase_catalog(key, stream)
            finally:
                await self.states.async_retire(key, previous)

    async def _retire_revoked_orphan(self, key):
        streams = set()
        stored = unreadable = False
        for store in (self._guard_store(key), self._catalog_store(key)):
            try:
                if (record := await async_load_store(store)) is not None:
                    stream = record.get("stream_id")
                    if stream is not None:
                        streams.add(event_uuid(stream))
                    stored |= stream is not None or record.get("body") is not None or record.get("catalog") is not None
            except (StoreReadError, ValueError):
                unreadable = True
        for stream in streams:
            for projection in self._hass.data.get(CATALOG_ENTRIES, {}).values():
                projection.update(stream, None)
            for projection in self._hass.data.get(STATE_ENTRIES, {}).values():
                projection.update(stream, None)
            if self._retire_devices is not None:
                self._retire_devices(None, stream)
        if stored or unreadable:
            await self._retire(key, None, None, revoked=True)
        else:
            await asyncio.to_thread(_remove_quarantined_catalogs, Path(self._catalog_store(key).path))
            await self.states.async_retire(key)
        if unreadable and not streams:
            raise StoreReadError("revoked_device_identity_unavailable")

    async def async_remove(self, pairing_ids: tuple[UUID, ...] = (), *, entry_id: str | None = None) -> None:
        removed = {str(pairing_id) for pairing_id in pairing_ids}
        try:
            grants = await self._load()
        except StoreReadError:
            for key in removed:
                await self._retire_revoked_orphan(key)
            raise
        for key in removed - grants.keys():
            await self._retire_revoked_orphan(key)
        remaining = {key: grant for key, grant in grants.items()
                     if key not in removed and (entry_id is None or grant["entry_id"] != entry_id)}
        if remaining != grants:
            for key in grants.keys() - remaining.keys():
                await self._retire(key, grants[key], None, revoked=key in removed)
            await self._save(remaining)

    async def async_receive(
        self, association: Association, event: RealtimeEvent, arrival: tuple[datetime, float],
    ) -> tuple[HTTPStatus, str]:
        if event.installation_id != str(association.installation_id):
            return HTTPStatus.FORBIDDEN, "installation_mismatch"
        grants = await self._load()
        key = str(association.pairing_id)
        grant = grants.get(key)
        if grant is None:
            return HTTPStatus.FORBIDDEN, "events_not_authorized"
        entry_id = grant["entry_id"]
        entry = self._hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            return HTTPStatus.FORBIDDEN, "events_not_authorized"
        if event.stream_id != grant["stream_id"]:
            return HTTPStatus.CONFLICT, "stream_mismatch"
        observe(self._hass, "events", "received", entry=entry_id, phone=key, stream=event.stream_id,
                sequence=event.sequence, generation=event.consent_generation, kind=event.event_type)
        checkpoint = grant.get("catalog")
        generation = event.consent_generation
        if checkpoint is not None:
            if generation is None:
                return HTTPStatus.CONFLICT, "consent_generation_required"
            if generation < checkpoint["generation"]:
                return HTTPStatus.CONFLICT, "consent_generation_old"
            if generation > checkpoint["generation"]:
                return HTTPStatus.CONFLICT, "catalog_pending"
        elif generation is not None:
            return HTTPStatus.CONFLICT, "catalog_pending"
        catalog, guard = await self._verified_catalog(key, grant)
        if catalog is not None and not catalog.authorizes(event):
            return HTTPStatus.FORBIDDEN, "event_outside_consent"
        if catalog is not None:
            grant = await self._repair_cursor(key, grants, grant, guard)
        recent = grant["recent"]
        for sequence, event_id, fingerprint, episode in recent:
            if event_id == event.event_id or sequence == event.sequence:
                if fingerprint == event.fingerprint:
                    return HTTPStatus.OK, "duplicate"
                return HTTPStatus.CONFLICT, "event_conflict"
            if episode is not None and episode == event.audio_start_episode:
                return HTTPStatus.CONFLICT, "event_conflict"
        if event.sequence <= grant["cursor"]:
            return HTTPStatus.OK, "out_of_order"

        receivers = self._hass.data.get(EVENT_RECEIVERS, {})
        receiver = receivers.get(entry_id)
        arrived, started = arrival

        def delivery():
            now = max(self._clock(), arrived + timedelta(seconds=self._elapsed() - started))
            return event.delivery(arrived, now, grant["allow_late"])

        initial = delivery()
        eligible = initial in {"normal", "late"}
        if self._hass.is_stopping or (eligible and receiver is None):
            return HTTPStatus.SERVICE_UNAVAILABLE, "receiver_unavailable"
        grants[key] = grant | {"cursor": event.sequence, "recent": [
            *recent[-(_RECENT - 1):], [event.sequence, event.event_id, event.fingerprint, event.audio_start_episode],
        ]}
        if catalog is not None:
            await self._save_guard(key, grants[key], checkpoint, previous=_cursor_digest(grant))
        await self._save(grants)
        if not eligible:
            return HTTPStatus.OK, initial
        # The association and grant stay locked until the synchronous state write completes.
        if (receivers.get(entry_id) is not receiver or self._hass.is_stopping
                or self._hass.config_entries.async_get_entry(entry_id) is not entry):
            return HTTPStatus.OK, "discarded_unavailable"
        result = delivery()
        if result in {"normal", "late"}:
            if catalog is not None:
                self._project_catalog(grant, catalog, pairing_id=key)
                event = replace(event, attributes=catalog.presentation(event.attributes))
            receiver(event, result)
            return HTTPStatus.OK, "accepted_late" if result == "late" else "accepted"
        return HTTPStatus.OK, result
