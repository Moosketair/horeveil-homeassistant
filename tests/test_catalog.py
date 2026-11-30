"""Contract, authorization and restart cases using the same disk-backed stores as realtime tests."""

from datetime import UTC, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from realtime_fixture import synthetic_event
from test_receiver import (
    DOMAIN, EVENT_RECEIVERS, MAX_CATALOG_BODY, MAX_CATALOG_ITEMS, RealtimeReceiver, StoreReadError, parse_catalog, parse_event,
)

NOW = datetime(2026, 11, 29, 7, tzinfo=UTC)


def fixture(installation, stream):
    category, alarm, mode, other, other_mode = (str(uuid4()) for _ in range(5))
    return {
        "event": "horeveil_catalog", "schema_version": 1, "installation_id": str(installation), "stream_id": stream,
        "revision": 1, "consent_generation": 1, "catalog_enabled": True, "share_names": True, "share_modes": True,
        "families": ["ringing", "alarm_actions", "naps", "mode_changes"],
        "categories": [{"id": category, "label": "Travail"}, {"id": other}],
        "alarms": [{"id": alarm, "category_id": category, "label": "Réveil"}],
        "modes": [{"id": mode, "category_id": category}, {"id": other_mode, "category_id": other}],
    }


def encoded(payload):
    body = json.dumps(payload, ensure_ascii=False).encode()
    return parse_catalog(payload, body), body


class CatalogContractTests(unittest.TestCase):
    def setUp(self):
        self.payload = fixture(uuid4(), str(uuid4()))

    def test_limits_and_invalid_relationships(self):
        base = self.payload
        alarm = base["alarms"][0]
        item_count = [{"id": str(uuid4())} for _ in range(MAX_CATALOG_ITEMS - 4)]
        self.assertEqual(len(encoded(base | {"alarms": item_count})[0].alarms), MAX_CATALOG_ITEMS - 4)
        for bad in (
            {"revision": True}, {"consent_generation": 0}, {"schema_version": True}, {"extra": 1},
            {"categories": [*base["categories"], base["categories"][0]]},
            {"catalog_enabled": False}, {"share_names": False}, {"share_modes": False},
            {"families": ["ringing", "ringing"]}, {"families": ["unknown"]},
            {"alarms": [alarm | {"label": "é" * 65}]}, {"alarms": [alarm | {"label": "\n"}]},
            {"alarms": [alarm | {"category_id": str(uuid4())}]},
            {"alarms": [alarm | {"assigned_mode_id": base["modes"][1]["id"]}]},
            {"alarms": [*item_count, {"id": str(uuid4())}]},
        ):
            with self.subTest(fields=tuple(bad)), self.assertRaises(ValueError):
                encoded(base | bad)
        content = json.dumps(base).encode()
        parse_catalog(base, content.ljust(MAX_CATALOG_BODY))
        with self.assertRaises(ValueError):
            parse_catalog(base, content.ljust(MAX_CATALOG_BODY + 1))

    def test_active_mode_and_legacy_parsing(self):
        payload = self.payload
        event = synthetic_event(payload["installation_id"], payload["stream_id"], 1, NOW)
        mode = payload["modes"][0]
        context = {"category_id": mode["category_id"], "active_mode_id": mode["id"]}
        self.assertIsNone(parse_event(event).consent_generation)
        for values in (context, {"consent_generation": False}, {"consent_generation": 1, "active_mode_id": mode["id"]}):
            with self.assertRaises(ValueError):
                parse_event(event | values, allow_catalog=True)
        with self.assertRaises(ValueError):
            parse_event(event | context | {"consent_generation": 1})
        enriched = parse_event(event | context | {"consent_generation": 1}, allow_catalog=True)
        self.assertEqual(enriched.attributes["active_mode_id"], mode["id"])
        self.assertNotIn("mode_id", enriched.attributes)
        self.assertNotIn("consent_generation", enriched.attributes)


class CatalogReceiverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.actions = []
        entries = {key: SimpleNamespace(domain=DOMAIN) for key in ("one", "two")}
        self.hass = SimpleNamespace(
            directory=directory, config=SimpleNamespace(path=lambda key: directory / key), is_stopping=False,
            config_entries=SimpleNamespace(async_get_entry=entries.get),
            data={EVENT_RECEIVERS: {key: lambda event, delivery: self.actions.append((event, delivery)) for key in entries}},
        )
        self.association = SimpleNamespace(pairing_id=uuid4(), installation_id=uuid4())
        self.receiver = self.restart()
        await self.receiver.async_configure(self.association.pairing_id, "one", True)
        self.stream = await self.receiver.async_stream(self.association.pairing_id)
        self.payload = fixture(self.association.installation_id, self.stream)

    def restart(self):
        return RealtimeReceiver(self.hass, clock=lambda: NOW)

    async def catalogue(self, payload=None):
        catalog, body = encoded(self.payload if payload is None else payload)
        status, response = await self.receiver.async_receive_catalog(self.association, catalog, body)
        return status, response["result"]

    def event(self, sequence=1, generation=None, **fields):
        alarm = self.payload["alarms"][0]
        body = synthetic_event(self.association.installation_id, self.stream, sequence, NOW,
                               alarm_id=alarm["id"], occurrence_id=alarm["id"] + "/2026-11-29",
                               category_id=alarm["category_id"]) | fields
        if generation is not None:
            body["consent_generation"] = generation
        return parse_event(body, allow_catalog=True)

    async def receive(self, event):
        return await self.receiver.async_receive(self.association, event, self.receiver.arrival())

    async def test_monotonic_catalogue_and_renaming(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        self.assertEqual(await self.catalogue(), (200, "duplicate"))
        edited = self.payload | {"revision": 2, "alarms": [self.payload["alarms"][0] | {
            "label": "Renommé", "assigned_mode_id": self.payload["modes"][0]["id"],
        }]}
        self.assertEqual(await self.catalogue(edited), (200, "accepted"))
        self.assertEqual(await self.catalogue(self.payload), (409, "catalog_revision_old"))
        self.assertEqual(await self.catalogue(edited | {"families": []}), (409, "catalog_revision_conflict"))
        self.assertEqual(await self.catalogue(edited | {"revision": 3, "families": []}), (409, "consent_generation_required"))
        self.assertEqual(await self.receive(self.event(generation=1, alarm_label="Ancien nom")), (200, "accepted"))
        self.assertEqual(self.actions[-1][0].attributes["alarm_label"], "Renommé")

    async def test_revisions_cannot_move_back_to_legacy_after_withdrawal(self):
        self.assertEqual(await self.receive(self.event()), (200, "accepted"))
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        self.assertEqual(await self.receive(self.event(2)), (409, "consent_generation_required"))
        self.assertEqual(await self.receive(self.event(2, 2)), (409, "catalog_pending"))
        withdrew = self.payload | {"revision": 2, "consent_generation": 2, "catalog_enabled": False,
                                   "share_names": False, "share_modes": False, "alarms": [], "categories": [], "modes": []}
        self.assertEqual(await self.catalogue(withdrew), (200, "accepted"))
        self.receiver = self.restart()
        self.assertEqual(await self.receive(self.event(2, 1)), (409, "consent_generation_old"))
        self.assertEqual(await self.receive(self.event(2)), (409, "consent_generation_required"))
        self.assertEqual(await self.receive(self.event(2, 2, category_label="Retiré")), (403, "event_outside_consent"))
        event = self.event(2, 2)
        self.assertEqual(await self.receive(event), (200, "accepted"))
        self.assertEqual(await self.receive(event), (200, "duplicate"))
        self.assertEqual(len(self.actions), 2)

    async def test_catalogue_body_loss_and_rollback(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        path = Path(self.receiver._catalog_store(str(self.association.pairing_id)).path)
        original = path.read_bytes()
        updated = self.payload | {"revision": 2, "consent_generation": 2}
        self.assertEqual(await self.catalogue(updated), (200, "accepted"))
        path.write_bytes(original)
        self.receiver = self.restart()
        status = await self.receiver.async_catalog_status(self.association.pairing_id)
        self.assertEqual(status["Horeveil-Catalog-Status"], "missing")
        self.assertEqual(status["Horeveil-Consent-Generation"], "2")
        with self.assertRaises(StoreReadError):
            await self.receive(self.event(generation=2))
        self.assertEqual(await self.catalogue(), (409, "catalog_revision_old"))
        self.assertEqual(await self.catalogue(updated), (200, "restored"))
        path.unlink()
        self.assertEqual(await self.catalogue(updated), (200, "restored"))
        self.assertEqual(await self.receive(self.event(generation=2)), (200, "accepted"))

    async def test_pending_body_after_interrupted_checkpoint(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        next_catalogue = self.payload | {"revision": 2, "consent_generation": 2}
        with patch.object(self.receiver, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                await self.catalogue(next_catalogue)
        self.receiver = self.restart()
        self.assertEqual((await self.receiver.async_catalog_status(self.association.pairing_id))[
            "Horeveil-Catalog-Status"], "unavailable")
        with self.assertRaises(StoreReadError):
            await self.receive(self.event(generation=1))
        self.assertEqual(await self.receive(self.event(generation=2)), (409, "catalog_pending"))
        self.assertEqual(await self.catalogue(next_catalogue), (200, "accepted"))
        self.assertEqual(await self.receive(self.event(generation=2)), (200, "accepted"))
        self.assertEqual(len(self.actions), 1)

    async def test_preserve_source_and_route_after_reassignment(self):
        self.assertEqual(await self.catalogue(self.payload | {"installation_id": str(uuid4())}), (403, "installation_mismatch"))
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        previous = Path(self.receiver._store.path).read_bytes()
        await self.receiver.async_configure(self.association.pairing_id, "two", True)
        self.assertEqual(await self.catalogue(), (409, "stream_mismatch"))
        self.assertEqual(await self.receive(self.event(generation=1)), (409, "stream_mismatch"))
        current = await self.receiver.async_stream(self.association.pairing_id)
        self.assertNotEqual(current, self.stream)
        Path(self.receiver._store.path).write_bytes(previous)
        self.receiver = self.restart()
        self.assertEqual(await self.catalogue(), (409, "catalog_stream_mismatch"))
        with self.assertRaises(StoreReadError):
            await self.receive(self.event(generation=1))
        self.assertEqual(self.actions, [])

    async def test_older_grant_cannot_downgrade_a_negotiated_stream(self):
        path = Path(self.receiver._store.path)
        legacy = path.read_bytes()
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        path.write_bytes(legacy)
        self.receiver = self.restart()
        with self.assertRaises(StoreReadError):
            await self.receive(self.event())
        self.assertEqual(self.actions, [])

    async def test_guard_repairs_a_lost_cursor_write_without_replaying(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        event = self.event(1, 1)
        with patch.object(self.receiver, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                await self.receive(event)
        self.receiver = self.restart()
        self.assertEqual(await self.receive(event), (200, "duplicate"))
        self.assertEqual(self.actions, [])
        self.assertEqual(await self.receive(self.event(2, 1)), (200, "accepted"))

    async def test_old_cursor_restore_cannot_repeat_a_published_fact(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        path = Path(self.receiver._store.path)
        older = path.read_bytes()
        first = self.event(1, 1)
        self.assertEqual(await self.receive(first), (200, "accepted"))
        path.write_bytes(older)
        self.receiver = self.restart()
        self.assertEqual(await self.receive(first), (200, "duplicate"))
        self.assertEqual(await self.receive(self.event(2, 1)), (200, "accepted"))
        path.write_bytes(older)
        self.receiver = self.restart()
        with self.assertRaises(StoreReadError):
            await self.receive(first)
        self.assertEqual(len(self.actions), 2)

    async def test_corrupt_catalogue_and_missing_guard_have_distinct_recovery(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        key = str(self.association.pairing_id)
        path = Path(self.receiver._catalog_store(key).path)
        path.write_bytes(b"{")
        quarantined = path.with_name(path.name + ".corrupt.test")
        quarantined.write_bytes(b'{"label":"Old private name"')
        self.receiver = self.restart()
        self.assertEqual((await self.receiver.async_catalog_status(self.association.pairing_id))["Horeveil-Catalog-Status"], "missing")
        self.assertEqual(await self.catalogue(), (200, "restored"))
        self.assertFalse(quarantined.exists())
        Path(self.receiver._guard_store(key).path).unlink()
        self.receiver = self.restart()
        self.assertEqual((await self.receiver.async_catalog_status(self.association.pairing_id))[
            "Horeveil-Catalog-Status"], "unavailable")
        with self.assertRaises(StoreReadError):
            await self.catalogue()
        with self.assertRaises(StoreReadError):
            await self.receive(self.event(1, 1))
        self.assertEqual(self.actions, [])

    async def test_revocation_erases_body_even_when_guard_write_fails(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        key = str(self.association.pairing_id)
        path = Path(self.receiver._catalog_store(key).path)
        orphan = path.with_name(path.name + ".corrupt.test")
        orphan.write_bytes(path.read_bytes()[:-1])
        with patch.object(self.receiver, "_save_guard", side_effect=OSError):
            with self.assertRaises(OSError):
                await self.receiver.async_remove((self.association.pairing_id,))
        self.assertFalse(orphan.exists())
        self.assertIsNone((await self.receiver._read_catalog(key))[1])
        await self.receiver.async_remove((self.association.pairing_id,))
        self.assertIsNone(await self.receiver.async_stream(self.association.pairing_id))

    async def test_revocation_cleans_orphan_when_event_registry_is_missing(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        key = str(self.association.pairing_id)
        path = Path(self.receiver._catalog_store(key).path)
        orphan = path.with_name(path.name + ".corrupt.test")
        orphan.write_bytes(path.read_bytes()[:-1])
        Path(self.receiver._store.path).unlink()
        self.receiver = self.restart()
        with patch.object(self.receiver, "_retire_devices") as retire:
            await self.receiver.async_remove((self.association.pairing_id,))
            retire.assert_called_once_with(None, self.stream)
        self.assertFalse(orphan.exists())
        self.assertEqual(await self.receiver._read_catalog(key), (None, None))
        self.assertIsNone(await self.receiver.async_stream(self.association.pairing_id))
        orphan.write_bytes(b'{"label":"Old private name"')
        await self.receiver.async_remove((self.association.pairing_id,))
        self.assertFalse(orphan.exists())

    async def test_catalogue_post_neutralizes_projection_when_guard_is_lost(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        key = str(self.association.pairing_id)
        Path(self.receiver._guard_store(key).path).unlink()
        with patch.object(self.receiver, "_project_catalog") as projection:
            with self.assertRaises(StoreReadError):
                await self.catalogue(self.payload | {"revision": 2})
            self.assertIsNone(projection.call_args.args[1])

    async def test_older_guard_cannot_restore_a_visible_catalogue(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        key = str(self.association.pairing_id)
        path = Path(self.receiver._guard_store(key).path)
        older = path.read_bytes()
        self.assertEqual(await self.receive(self.event(1, 1)), (200, "accepted"))
        self.assertEqual(await self.receive(self.event(2, 1)), (200, "accepted"))
        path.write_bytes(older)
        self.receiver = self.restart()
        with patch.object(self.receiver, "_project_catalog") as projection:
            status = await self.receiver.async_catalog_status(self.association.pairing_id)
            self.assertEqual(status["Horeveil-Catalog-Status"], "unavailable")
            await self.receiver.async_restore_catalogs("one", (self.association.pairing_id,))
            with self.assertRaises(StoreReadError):
                await self.receive(self.event(3, 1))
            self.assertEqual([call.args[1] for call in projection.call_args_list], [None, None, None])
        self.assertEqual(len(self.actions), 2)

    async def test_category_and_mode_scope(self):
        self.assertEqual(await self.catalogue(), (200, "accepted"))
        mode, unrelated = self.payload["modes"]
        self.assertEqual(await self.receive(self.event(1, 1, active_mode_id=unrelated["id"])), (403, "event_outside_consent"))
        self.assertEqual(await self.receive(self.event(1, 1, category_id=unrelated["category_id"])), (403, "event_outside_consent"))
        self.assertEqual(await self.receive(self.event(1, 1, active_mode_id=mode["id"])), (200, "accepted"))
        self.assertEqual(len(self.actions), 1)
