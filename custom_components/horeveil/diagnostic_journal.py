"""Bounded observations, independent of all functional Horéveil stores."""

import asyncio
from collections import Counter, OrderedDict
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from time import time

from .const import DOMAIN

JOURNAL = f"{DOMAIN}.journal"
RETENTION = 7 * 86400
MAX_FILE_BYTES = 2_500_000
MAX_ROWS = 4096
FLUSH_DELAY = 30
_REPEAT_WINDOW = 300
_KEY = re.compile(r"[0-9a-f]{24}")
_TEXT_FIELDS = {
    "flow": frozenset({"status", "calendar", "catalog", "states", "events", "scheduler"}),
    "code": frozenset("""
        accepted accepted_late restored duplicate received published acknowledged active
        out_of_order expired late_disabled future_event discarded_unavailable
        invalid_state invalid_event invalid_catalog invalid_snapshot expired_snapshot
        state_storage_unavailable event_storage_unavailable catalog_storage_unavailable
        storage_unavailable receiver_unavailable different_installation installation_mismatch
        source_not_authorized states_not_authorized catalog_not_authorized events_not_authorized
        old_revision revision_conflict state_revision_old state_revision_conflict
        state_consent_generation_conflict invalid_state_clock stream_mismatch
        invalid_catalog_clock catalog_revision_old catalog_revision_conflict
        catalog_generation_conflict catalog_generation_old catalog_changed_without_generation catalog_stream_mismatch
        consent_generation_required consent_generation_old catalog_pending event_outside_consent
        event_conflict request_rejected request_timeout unauthorized post_required
        payload_too_large body_too_large too_large json_required unsupported_media_type invalid_credential signature_clock incompatible
        rate_limited pairing_unavailable not_found invalid_request accepted_without_publication
        source_changed source_dissociated sharing_disabled sharing_changed generation_changed
        forecast_expired scheduled recalculated cancelled handed_off caught_up
        filter_mismatch coverage_insufficient occurrence_changed tolerance_exceeded
        already_handled event_expired indeterminate schedule_error
    """.split()),
    "kind": frozenset("""
        alarm_started alarm_progressive_started alarm_dismissed alarm_snoozed alarm_skipped alarm_reminder
        nap_started nap_finished nap_cancelled mode_changed
        before_target before_first_sound at_target after_target
        after_ringing after_dismissal after_snooze after_nap forecast event
    """.split()),
}
_NUMBERS = frozenset({
    "revision", "generation", "sequence", "schema", "status", "reference",
    "offset", "capabilities", "access", "affected",
})
_IDENTITIES = frozenset({"entry", "phone", "stream"})


def scope_key(kind, value):
    if value is not None:
        return sha256(f"horeveil-diagnostics:{kind}:{value}".encode()).hexdigest()[:24]
    return None


def _fields(values):
    """Keep only closed vocabularies and bounded integers."""
    data = {key: value for key, allowed in _TEXT_FIELDS.items()
            if type(value := values.get(key)) is str and value in allowed}
    data.update({key: value for key in _NUMBERS
                 if type(value := values.get(key)) is int and -(2**63) <= value < 2**63})
    data.update({key: value for key in _IDENTITIES
                 if type(value := values.get(key)) is str and _KEY.fullmatch(value)})
    return data


def observe(hass, flow, code, *, entry=None, phone=None, stream=None, **fields):
    """Enqueue a local observation without waiting for diagnostic storage."""
    journal = getattr(hass, "data", {}).get(JOURNAL)
    if journal is None:
        return
    try:
        journal.record(flow, code, entry=scope_key("entry", entry), phone=scope_key("phone", phone),
                       stream=scope_key("stream", stream), **fields)
    except Exception:
        journal.unavailable = True


def _load(path):
    path.with_suffix(".tmp").unlink(missing_ok=True)
    try:
        with path.open("rb") as source:
            data = source.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        return []
    if len(data) > MAX_FILE_BYTES:
        raise ValueError
    rows = json.loads(data)
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError
    result = []
    for row in rows:
        start, at, count = row["first"], row["at"], row["count"]
        details = _fields(row)
        if (type(start) is not int or type(at) is not int or type(count) is not int
                or not 0 <= start <= at < 253402300800 or not 1 <= count <= 2**31 - 1
                or "flow" not in details or "code" not in details):
            raise ValueError
        result.append(details | {"first": start, "at": at, "count": count})
    return result


def _write(path, rows):
    data = json.dumps(rows, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _remove(path):
    path.with_suffix(".tmp").unlink(missing_ok=True)
    path.unlink(missing_ok=True)


class DiagnosticJournal:
    def __init__(self, hass, *, clock=time):
        self.hass = hass
        self.clock = clock
        self.path = Path(hass.config.path(".cache", f"{DOMAIN}.diagnostics.json"))
        self.rows = OrderedDict()
        self._lock = asyncio.Lock()
        self._timer = None
        self._closed = False
        self._loaded = False
        self._dirty = False
        self.unavailable = False

    def start(self):
        self._plan(0)

    def _wake(self):
        self._timer = None
        if not self._closed:
            self.hass.async_create_background_task(self.flush(), "Horéveil diagnostic journal")

    def _plan(self, delay):
        if not self._closed and (self._timer is None or self._timer.when() > self.hass.loop.time() + delay):
            if self._timer is not None:
                self._timer.cancel()
            self._timer = self.hass.loop.call_later(delay, self._wake)

    def record(self, flow, code, **values):
        if self._closed:
            return
        row = _fields(dict(flow=flow, code=code, **values))
        if "flow" not in row:
            return
        row.setdefault("code", "indeterminate")
        self._append(row, int(self.clock()))
        self._dirty = True
        self._plan(FLUSH_DELAY)

    def _append(self, row, at, *, first=None, count=1):
        # Retain distinct outcomes and bound the repetition of each one.
        key = tuple(sorted(row.items()))
        old = self.rows.pop(key, None)
        if old is not None and 0 <= at - old["first"] < _REPEAT_WINDOW:
            first = old["first"]
            count = min(old["count"] + count, 2**31 - 1)
        elif old is not None:
            self.rows[key + (("at", old["at"]),)] = old
        self.rows[key] = row | {"first": at if first is None else first, "at": at, "count": count}
        if len(self.rows) > MAX_ROWS:
            self.rows.popitem(last=False)

    def _prune(self):
        cutoff = int(self.clock()) - RETENTION
        for key in tuple(self.rows):
            if self.rows[key]["first"] <= cutoff:
                del self.rows[key]
                self._dirty = True

    async def _disk(self, operation, *args):
        # A cancelled caller must keep the lock until its atomic write or
        # deletion has finished. The executor job itself cannot be cancelled.
        task = asyncio.ensure_future(self.hass.async_add_executor_job(operation, *args))
        cancellation = None
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError as error:
                cancellation = error
        result = task.result()
        if cancellation is not None:
            raise cancellation
        return result

    async def _load_once(self):
        if self._loaded:
            return
        try:
            rows = await self._disk(_load, self.path)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            self.unavailable = True
            self._dirty = True
            rows = []
        self._loaded = True
        pending = list(self.rows.values())
        self.rows.clear()
        for row in (*rows, *pending):
            self._append(_fields(row), row["at"], first=row["first"], count=row["count"])

    async def flush(self):
        async with self._lock:
            await self._load_once()
            self._prune()
            if self._dirty:
                self._dirty = False
                try:
                    await self._disk(_write, self.path, list(self.rows.values()))
                except (OSError, ValueError):
                    self._dirty = self.unavailable = True
                else:
                    self.unavailable = False
            if self._dirty:
                self._plan(FLUSH_DELAY)
            elif self.rows:
                self._plan(max(0, min(row["first"] for row in self.rows.values()) + RETENTION - self.clock()))

    async def read(self):
        async with self._lock:
            await self._load_once()
            self._prune()
            return tuple(self.rows.values())

    async def clear(self):
        async with self._lock:
            await self._load_once()
            previous = self.rows
            self.rows = OrderedDict()
            self._dirty = False
            try:
                await self._disk(_remove, self.path)
            except OSError:
                recent = self.rows
                self.rows = previous
                for row in recent.values():
                    self._append(_fields(row), row["at"], first=row["first"], count=row["count"])
                self._dirty = self.unavailable = True
                self._plan(FLUSH_DELAY)
                raise
            self.unavailable = False

    async def close(self, _event):
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        await self.flush()


def timestamp(stamp):
    return datetime.fromtimestamp(stamp, UTC).isoformat()


def export_rows(rows):
    """Assign aliases only within this export and omit every stored scope key."""
    sources = {}
    counts = Counter()
    result = []
    for row in rows:
        counts[row["flow"]] += 1
        source = row.get("phone") or row.get("stream")
        item = {key: value for key, value in row.items() if key not in _IDENTITIES | {"first", "at"}}
        if source is not None:
            item["source"] = sources.setdefault(source, f"source-{len(sources) + 1}")
        result.append(item | {"first": timestamp(row["first"]), "at": timestamp(row["at"])})
    return result, sources, dict(counts)
