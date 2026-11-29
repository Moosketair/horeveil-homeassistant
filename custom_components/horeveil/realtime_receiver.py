"""Durable grants and cursors for the signed realtime receiver."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import re
from time import monotonic
from uuid import UUID, uuid4

from .const import DOMAIN, EVENT_RECEIVERS
from .pairing import Association, _BackupExcludedStore
from .realtime import MAX_SEQUENCE, RealtimeEvent, event_uuid
from .storage import StoreReadError, async_load_store

_MAX_GRANTS = 64
_RECENT = 128
_ENTRY_ID = re.compile(r"[0-9a-zA-Z_]{1,64}", re.ASCII)
_FINGERPRINT = re.compile(r"[a-f0-9]{64}", re.ASCII)
_GRANT_FIELDS = {"entry_id", "stream_id", "allow_late", "cursor", "recent"}


class RealtimeReceiver:
    """Association registry callers serialize these operations with revocation."""

    def __init__(self, hass, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC), elapsed=monotonic):
        self._hass = hass
        self._clock = clock
        self._elapsed = elapsed
        self._store = _BackupExcludedStore(
            hass, 1, f".cache/{DOMAIN}.realtime", private=True, atomic_writes=True,
        )

    def arrival(self) -> tuple[datetime, float]:
        return self._clock(), self._elapsed()

    async def _load(self) -> dict:
        data = await async_load_store(self._store)
        if data is None:
            return {}
        try:
            grants = data["grants"]
            if (set(data) != {"grants"} or not isinstance(grants, dict) or len(grants) > _MAX_GRANTS):
                raise ValueError
            streams = set()
            for pairing_id, grant in grants.items():
                event_uuid(pairing_id)
                if (not isinstance(grant, dict) or grant.keys() != _GRANT_FIELDS
                        or not _ENTRY_ID.fullmatch(grant["entry_id"]) or type(grant["allow_late"]) is not bool):
                    raise ValueError
                stream = event_uuid(grant["stream_id"])
                if stream in streams:
                    raise ValueError
                streams.add(stream)
                cursor, recent = grant["cursor"], grant["recent"]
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
        except (KeyError, TypeError, ValueError):
            raise StoreReadError("invalid") from None
        return grants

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

    async def async_configure(self, pairing_id: UUID, entry_id: str | None, allow_late: bool) -> None:
        grants = await self._load()
        key = str(pairing_id)
        previous = grants.get(key)
        if entry_id is None:
            if previous is not None:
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
            grants[key] = {"entry_id": entry_id, "stream_id": str(uuid4()), "allow_late": allow_late,
                           "cursor": 0, "recent": []}
        await self._save(grants)

    async def async_remove(self, pairing_ids: tuple[UUID, ...] = (), *, entry_id: str | None = None) -> None:
        grants = await self._load()
        removed = {str(pairing_id) for pairing_id in pairing_ids}
        remaining = {key: grant for key, grant in grants.items()
                     if key not in removed and (entry_id is None or grant["entry_id"] != entry_id)}
        if remaining != grants:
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
        await self._save(grants)
        if not eligible:
            return HTTPStatus.OK, initial
        # The association and grant stay locked until the synchronous state write completes.
        if (receivers.get(entry_id) is not receiver or self._hass.is_stopping
                or self._hass.config_entries.async_get_entry(entry_id) is not entry):
            return HTTPStatus.OK, "discarded_unavailable"
        result = delivery()
        if result in {"normal", "late"}:
            receiver(event, result)
            return HTTPStatus.OK, "accepted_late" if result == "late" else "accepted"
        return HTTPStatus.OK, result
