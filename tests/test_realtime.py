"""Contract, delivery boundaries, and restart behavior with disk-backed Store doubles."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from realtime_fixture import stamp, synthetic_event
from test_receiver import DOMAIN, EVENT_RECEIVERS, EVENT_TYPES, MAX_SEQUENCE, RealtimeReceiver, StoreReadError, parse_event

NOW = datetime(2026, 11, 30, 6, 1, tzinfo=UTC)


class ContractTests(unittest.TestCase):
    def test_all_types_and_attribute_allowlist(self):
        alarm = synthetic_event(uuid4(), str(uuid4()), 1, NOW)
        base = {k: v for k, v in alarm.items() if k not in {"episode_id", "sound_started_at", "alarm_id", "occurrence_id"}}
        identity = {k: alarm[k] for k in ("alarm_id", "occurrence_id")}
        episode = identity | {k: alarm[k] for k in ("episode_id", "sound_started_at")}
        nap = {"nap_id": str(uuid4()), "segment_id": str(uuid4())}
        fields = {
            "alarm_started": episode | {"action_origin": "automatic"},
            "alarm_progressive_started": episode | {"action_origin": "automatic"},
            "alarm_dismissed": episode,
            "alarm_snoozed": episode | {"snooze_seconds": 300, "next_at": stamp(NOW + timedelta(minutes=5))},
            "alarm_reminder": identity | {"reminder_id": str(uuid4()), "action_origin": "automatic",
                                          "sound_start": stamp(NOW + timedelta(minutes=5))},
            "alarm_skipped": identity,
            "nap_started": nap, "nap_finished": nap | {"action_origin": "automatic"}, "nap_cancelled": nap,
            "mode_changed": {"category_id": str(uuid4()), "mode_id": str(uuid4()), "mode_label": "Matin"},
        }
        self.assertEqual(set(fields), set(EVENT_TYPES))
        for kind, extra in fields.items():
            with self.subTest(kind=kind):
                event = parse_event(base | extra | {"event_type": kind})
                self.assertEqual(event.event_type, kind)
                self.assertEqual(set(event.attributes), {"occurred_at", "action_origin", "installation_id", "event_id"} | extra.keys())

    def test_required_unknown_and_invalid_fields(self):
        raw = synthetic_event(uuid4(), str(uuid4()), 1, NOW)
        for field in raw:
            with self.subTest(missing=field), self.assertRaises(ValueError):
                parse_event({key: value for key, value in raw.items() if key != field})
        for fields in (
            {"sequence": True}, {"sequence": 0}, {"sequence": MAX_SEQUENCE + 1}, {"schema_version": True},
            {"event_type": "alarm_timeout"}, {"event_type": []}, {"action_origin": "automatic"},
            {"entry_id": "usurpation"}, {"occurrence_id": raw["alarm_id"] + "/2026-02-30"},
            {"occurrence_id": str(uuid4()) + "/2026-11-30"}, {"episode_id": str(uuid4()).upper()},
            {"occurred_at": "2026-11-30T06:01:00+00:00"}, {"occurred_at": "2026-11-30T06:01:00.0000001Z"},
            {"sound_started_at": "2026-11-30T06:01:00.000001Z"}, {"alarm_label": "é" * 65},
            {"alarm_label": "\r"}, {"alarm_label": ""}, {"mode_id": str(uuid4())}, {"category_label": "Catégorie"},
            {"event_type": "mode_changed", "previous_mode_id": []},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                parse_event(raw | fields)
        self.assertEqual(parse_event(raw | {"sequence": MAX_SEQUENCE}).sequence, MAX_SEQUENCE)

    def test_fingerprint_normalizes_fields_and_timestamps(self):
        raw = synthetic_event(uuid4(), str(uuid4()), 1, NOW)
        canonical = parse_event(raw).fingerprint
        self.assertEqual(canonical, parse_event(dict(reversed(list(raw.items()))) | {
            "occurred_at": "2026-11-30T06:01:00.0Z",
        }).fingerprint)
        self.assertNotEqual(canonical, parse_event(raw | {"target_at": raw["occurred_at"]}).fingerprint)

    def test_freshness_boundaries_and_clock_skew(self):
        raw = synthetic_event(uuid4(), str(uuid4()), 1, NOW)
        event = parse_event(raw)
        for elapsed, result in ((30, "normal"), (30.000001, "late"), (120, "late"), (120.000001, "expired")):
            with self.subTest(elapsed=elapsed):
                self.assertEqual(event.delivery(NOW, NOW + timedelta(seconds=elapsed), True), result)
        self.assertEqual(event.delivery(NOW, NOW + timedelta(seconds=31), False), "late_disabled")
        self.assertEqual(event.delivery(NOW - timedelta(seconds=5), NOW + timedelta(seconds=26), True), "late")
        self.assertEqual(event.delivery(NOW - timedelta(seconds=5.000001), NOW, True), "future_event")

    def test_reminder_and_snooze_expire_at_effective_deadline(self):
        raw = synthetic_event(uuid4(), str(uuid4()), 1, NOW)
        deadline = NOW + timedelta(seconds=10)
        snooze = raw | {"event_type": "alarm_snoozed", "next_at": stamp(deadline), "snooze_seconds": 10}
        reminder = {key: val for key, val in raw.items() if key not in {"episode_id", "sound_started_at"}} | {
            "event_type": "alarm_reminder", "action_origin": "automatic", "sound_start": stamp(deadline),
            "reminder_id": str(uuid4()),
        }
        for raw, field in ((snooze, "next_at"), (reminder, "sound_start")):
            event = parse_event(raw)
            self.assertEqual(event.delivery(NOW, deadline - timedelta(microseconds=1), True), "normal")
            self.assertEqual(event.delivery(NOW, deadline, True), "expired")
            self.assertEqual(event.delivery(NOW - timedelta(seconds=4), deadline - timedelta(seconds=4), True), "expired")
            with self.assertRaises(ValueError):
                parse_event(raw | {field: stamp(NOW)})


class DurableDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.now = NOW
        self.ticks = 0
        self.first, self.second = [], []
        self.entries = {key: SimpleNamespace(domain=DOMAIN) for key in ("one", "two")}
        self.hass = SimpleNamespace(
            directory=directory, config=SimpleNamespace(path=lambda key: directory / key), is_stopping=False,
            config_entries=SimpleNamespace(async_get_entry=self.entries.get),
            data={EVENT_RECEIVERS: {"one": lambda event, delivery: self.first.append((event, delivery)),
                                    "two": lambda event, delivery: self.second.append((event, delivery))}},
        )
        self.receiver = self.open()
        self.association = SimpleNamespace(pairing_id=uuid4(), installation_id=uuid4())
        await self.receiver.async_configure(self.association.pairing_id, "one", False)
        self.stream = await self.receiver.async_stream(self.association.pairing_id)

    def open(self):
        return RealtimeReceiver(self.hass, clock=lambda: self.now, elapsed=lambda: self.ticks)

    def body(self, sequence, **fields):
        return synthetic_event(self.association.installation_id, self.stream, sequence, self.now, **fields)

    async def send(self, raw, association=None):
        return await self.receiver.async_receive(association or self.association, parse_event(raw), self.receiver.arrival())

    async def test_gap_conflict_duplicates_out_of_order_and_restart(self):
        first, next_event = self.body(3), self.body(7)
        self.assertEqual(await self.send(first), (200, "accepted"))
        self.assertEqual(await self.send(next_event), (200, "accepted"))
        self.assertEqual(await self.send(first | {"alarm_label": "Autre"}), (409, "event_conflict"))
        self.assertEqual(await self.send(self.body(7)), (409, "event_conflict"))
        self.assertEqual(await self.send(first | {"sequence": 9}), (409, "event_conflict"))
        self.assertEqual(await self.send(self.body(4)), (200, "out_of_order"))
        self.receiver = self.open()
        self.assertEqual(await self.send(next_event), (200, "duplicate"))
        self.assertEqual(len(self.first), 2)

    async def test_multiple_phones_and_reassignment_isolation(self):
        other = SimpleNamespace(pairing_id=uuid4(), installation_id=uuid4())
        await self.receiver.async_configure(other.pairing_id, "one", True)
        other_stream = await self.receiver.async_stream(other.pairing_id)
        self.assertNotEqual(self.stream, other_stream)
        first = self.body(2)
        self.assertEqual(await self.send(first, other), (403, "installation_mismatch"))
        payload = first | {"installation_id": str(other.installation_id)}
        self.assertEqual(await self.send(payload, other), (409, "stream_mismatch"))
        self.assertEqual(await self.send(payload | {"stream_id": other_stream}, other), (200, "accepted"))
        self.assertEqual(await self.send(first), (200, "accepted"))
        await self.receiver.async_configure(self.association.pairing_id, "two", False)
        self.assertEqual(await self.send(first), (409, "stream_mismatch"))
        stream = await self.receiver.async_stream(self.association.pairing_id)
        self.assertEqual(await self.send(self.body(1, stream_id=stream)), (200, "accepted"))
        self.assertEqual(len(self.first), 2)
        self.assertEqual(len(self.second), 1)
        await self.receiver.async_configure(self.association.pairing_id, None, False)
        self.assertEqual(await self.send(first), (403, "events_not_authorized"))

    async def test_normal_and_progressive_cannot_both_start_one_episode(self):
        first = self.body(1, event_type="alarm_started", action_origin="automatic")
        self.assertEqual(await self.send(first), (200, "accepted"))
        second = first | {"sequence": 2, "event_type": "alarm_progressive_started", "event_id": str(uuid4())}
        self.assertEqual(await self.send(second), (409, "event_conflict"))
        self.assertEqual(len(self.first), 1)

    async def test_freshness_rechecked_after_storage_and_unload_is_terminal(self):
        save = self.receiver._store.async_save

        async def delayed(grants):
            self.ticks += 31
            await save(grants)

        first = self.body(1)
        with patch.object(self.receiver._store, "async_save", delayed):
            self.assertEqual(await self.send(first), (200, "late_disabled"))
        await self.receiver.async_configure(self.association.pairing_id, "one", True)
        self.assertEqual(await self.send(first), (200, "duplicate"))
        with patch.object(self.receiver._store, "async_save", delayed):
            self.assertEqual(await self.send(self.body(2)), (200, "accepted_late"))
        self.assertEqual([delivery for _, delivery in self.first], ["late"])

        async def unload(grants):
            await save(grants)
            self.hass.data[EVENT_RECEIVERS].pop("one")

        with patch.object(self.receiver._store, "async_save", unload):
            self.assertEqual(await self.send(self.body(3)), (200, "discarded_unavailable"))
        self.assertEqual(await self.send(self.body(4)), (HTTPStatus.SERVICE_UNAVAILABLE, "receiver_unavailable"))

    async def test_failed_and_indeterminate_writes_and_quarantine(self):
        first = self.body(1)
        store = self.receiver._store
        store.fail = True
        with self.assertRaises(StoreReadError):
            await self.send(first)
        self.assertFalse(self.first)

        store.fail = False
        save = store.async_save

        async def lost_confirmation(grants):
            await save(grants)
            raise OSError

        with patch.object(store, "async_save", lost_confirmation), self.assertRaises(OSError):
            await self.send(first)
        self.assertFalse(self.first)
        self.receiver = self.open()
        self.assertEqual(await self.send(first), (200, "duplicate"))
        state = store.path.read_bytes()
        store.path.write_bytes(b"{")
        with self.assertRaises(StoreReadError):
            await self.send(self.body(2))
        store.path.rename(store.path.with_name(store.path.name + ".corrupt.recette"))
        for _ in range(2):
            self.receiver = self.open()
            with self.assertRaises(StoreReadError):
                await self.send(self.body(2))
        store.path.write_bytes(state)
        self.assertEqual(await self.send(first), (200, "duplicate"))
        self.assertFalse(self.first)

    async def test_entry_deleted_during_storage_cannot_publish_to_stale_callback(self):
        save = self.receiver._store.async_save

        async def delete_entry(grants):
            await save(grants)
            self.entries.pop("one")

        event = self.body(1)
        with patch.object(self.receiver._store, "async_save", delete_entry):
            self.assertEqual(await self.send(event), (200, "discarded_unavailable"))
        self.assertEqual(await self.send(event), (403, "events_not_authorized"))
        self.assertFalse(self.first)

    async def test_window_bound_and_old_cursor_after_eviction(self):
        first = self.body(1)
        self.assertEqual(await self.send(first), (200, "accepted"))
        for sequence in range(2, 130):
            self.assertEqual(await self.send(self.body(sequence)), (200, "accepted"))
        grant, = (await self.receiver._load()).values()
        self.assertEqual((grant["cursor"], len(grant["recent"])), (129, 128))
        self.assertEqual(await self.send(first), (200, "out_of_order"))
