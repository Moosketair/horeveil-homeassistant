"""Run under either supported Home Assistant Core with unittest discover."""

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from custom_components.horeveil.state_entities import PhoneProjection, StateProjection
from custom_components.horeveil.state_sensor import CardForecastSensor
from custom_components.horeveil.state_snapshot import decode_state


def sample(key):
    vectors = json.loads((Path(__file__).parent / "fixtures" / "forecast-targets.json").read_bytes())
    return decode_state(json.dumps(vectors[key]).encode())


def read(snapshot, instant=None):
    phone = PhoneProjection(snapshot, snapshot.generated_at)
    phone.current(instant or snapshot.generated_at)
    projection = SimpleNamespace(phones={"one": phone}, withdrawals={})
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
