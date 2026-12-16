"""Run under either supported Home Assistant Core with unittest discover."""

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from custom_components.horeveil.catalog import Catalog, CatalogItem
from custom_components.horeveil.state_entities import PhoneProjection, StateProjection
from custom_components.horeveil.state_sensor import CardForecastSensor
from custom_components.horeveil.state_snapshot import decode_state


def sample(key):
    vectors = json.loads((Path(__file__).parent / "fixtures" / "forecast-targets.json").read_bytes())
    return decode_state(json.dumps(vectors[key]).encode())


def read(snapshot, instant=None, catalog=None):
    phone = PhoneProjection(snapshot, snapshot.generated_at)
    phone.current(instant or snapshot.generated_at)
    projection = SimpleNamespace(phones={"one": phone}, withdrawals={}, devices=SimpleNamespace(catalogs={"one": catalog}))
    return StateProjection.read(projection, "one", None, "card_forecast")


class CardForecastTests(unittest.TestCase):
    def test_snapshot_and_legacy_coverage(self):
        for key in ("legacy_planned", "negotiated_planned", "complete_empty"):
            snapshot = sample(key)
            available, state, attrs = read(snapshot)
            self.assertTrue(available)
            self.assertEqual(state, "valid")
            self.assertEqual(attrs["coverage"] is None, snapshot.targets is None)
            self.assertEqual(len(attrs["occurrences"]), len(snapshot.occurrences))
            self.assertLessEqual(attrs.keys(), CardForecastSensor._unrecorded_attributes)
            for item, row in zip(attrs["occurrences"], snapshot.occurrences, strict=True):
                self.assertEqual(item["alarm_id"], row.alarm_id)
                self.assertEqual(item["sound_start"], row.sound_start.isoformat())
                self.assertEqual(item["target_at"], row.target_at.isoformat())

    def test_expiry_withdrawal_and_isolation(self):
        snapshot = sample("negotiated_planned")
        marker = {"horeveil_card_schema": 1}
        self.assertEqual(read(snapshot, snapshot.forecast_until), (True, "expired", marker))
        self.assertEqual(read(snapshot, snapshot.generated_at - timedelta(seconds=1)), (True, "not_yet_valid", marker))
        self.assertEqual(read(replace(snapshot, scope=frozenset())), (True, "not_shared", marker))
        phone = PhoneProjection(snapshot, snapshot.generated_at)
        phone.current(snapshot.generated_at)
        p = SimpleNamespace(phones={"one": phone}, withdrawals={"two": object()})
        self.assertEqual(StateProjection.read(p, "two", None, "card_forecast"), (True, "not_shared", marker))
        self.assertEqual(StateProjection.read(p, "missing", None, "card_forecast"), (False, None, marker))

    def test_scoped_alarm_inventory_and_revocation(self):
        snap = sample("complete_empty")
        category = next(iter(snap.categories))
        alarm = CatalogItem("id", "Secret", category)
        catalog = Catalog(snap.installation_id, snap.stream_id, 1, 1, True, True, False, frozenset(),
                          {}, {"id": alarm, "outside": CatalogItem("outside", "Other", "excluded")}, {}, "digest")
        self.assertEqual(read(snap, catalog=catalog)[2]["alarms"], [{"id": "id", "category_id": category, "name": None}])
        snap = replace(snap, scope=snap.scope | {"labels"})
        self.assertEqual(read(snap, catalog=catalog)[2]["alarms"][0]["name"], "Secret")
        self.assertIsNone(read(snap, catalog=replace(catalog, share_names=False))[2]["alarms"][0]["name"])
        for rejected in (None, replace(catalog, enabled=False), replace(catalog, installation_id="other"),
                         replace(catalog, stream_id="other")):
            self.assertIsNone(read(snap, catalog=rejected)[2]["alarms"])
        self.assertNotIn("alarms", read(snap, snap.forecast_until, catalog)[2])
        view = PhoneProjection(snap, snap.generated_at).card_forecast
        self.assertEqual(view.with_catalog(catalog)["alarms"][0]["name"], "Secret")
        reduced = replace(catalog, revision=2, alarms={})
        self.assertEqual(view.with_catalog(reduced)["alarms"], [])
        self.assertIsNone(view.with_catalog(None)["alarms"])
        planned = sample("negotiated_planned")
        attrs = read(planned, catalog=replace(reduced, installation_id=planned.installation_id,
                                               stream_id=planned.stream_id))[2]
        self.assertEqual(attrs["alarms"], [])
        self.assertEqual(len(attrs["occurrences"]), len(planned.occurrences))
