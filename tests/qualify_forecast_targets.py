"""Use the Android handoff vectors with the real Core automation helpers."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

from custom_components.horeveil import advanced_automation as advanced
from custom_components.horeveil.state_entities import PhoneProjection
from custom_components.horeveil.state_receiver import StateReceiver
from custom_components.horeveil.state_snapshot import ForecastTargets, StateOccurrence, decode_state
import qualify_advanced_scheduler as baseline

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "forecast-targets.json").read_bytes())


def decode(payload):
    return decode_state(json.dumps(payload, ensure_ascii=False).encode())


class WireContract(unittest.TestCase):
    def test_android_handoff(self):
        decoded = {case: decode(payload) for case, payload in VECTORS.items()}
        self.assertEqual(len(decoded), 13)
        legacy, negotiated = decoded["legacy_planned"], decoded["negotiated_planned"]
        self.assertIsNone(legacy.targets)
        self.assertEqual(legacy.occurrences, negotiated.occurrences)
        for case, expected in {
            "passed": "passed", "unknown_after_gap": "undetermined", "before_moved": "moved",
            "before_skipped": "cancelled", "before_ineligible": "ineligible", "early_stop": "pending",
        }.items():
            self.assertEqual([row.status for row in decoded[case].targets.references.values()], [expected])
        self.assertIn(None, decoded["complete_empty"].targets.coverage)
        self.assertIsNone(decoded["unreadable_empty"].targets.coverage[None])
        self.assertFalse(decoded["expired_reference"].targets.references)
        self.assertEqual(decoded["withdrawn"].targets.coverage, {})

    def test_strict_envelope_and_reference_invariants(self):
        invalid = (
            ("passed", lambda data: data.update(schema_version=True)),
            ("passed", lambda data: data.update(schema_version=3)),
            ("passed", lambda data: data.update(schema_version=1)),
            ("legacy_planned", lambda data: data.update(schema_version=2)),
            ("passed", lambda data: data.update(extra=False)),
            ("passed", lambda data: data.update(scope=[])),
            ("passed", lambda data: data["forecast_targets"]["references"].append(
                data["forecast_targets"]["references"][0])),
            ("passed", lambda data: data["forecast_targets"]["references"][0].update(status="pending")),
            ("early_stop", lambda data: data["forecast_targets"]["references"][0].update(status="passed")),
            ("passed", lambda data: data["forecast_targets"]["references"][0].update(expires_at="2026-12-05T08:00:00Z")),
            ("passed", lambda data: data["forecast_targets"]["references"][0].update(category_id=baseline.uid(50))),
            ("passed", lambda data: data["forecast_targets"]["references"][0].update(label="privé")),
            ("passed", lambda data: data["forecast_targets"]["coverage"]["sources"][0].update(
                complete_from="2026-12-03T08:00:59Z")),
            ("passed", lambda data: data["forecast_targets"]["coverage"]["sources"].append(
                data["forecast_targets"]["coverage"]["sources"][0])),
            ("passed", lambda data: data["forecast_targets"]["coverage"]["sources"].clear()),
            ("passed", lambda data: data["forecast"].update(occurrences=VECTORS["negotiated_planned"]["forecast"]["occurrences"])),
            ("passed", lambda data: data.update(generated_at="2026-12-05T08:00:01Z")),
        )
        for index, (case, mutate) in enumerate(invalid):
            with self.subTest(case=case, variant=index):
                payload = deepcopy(VECTORS[case])
                mutate(payload)
                with self.assertRaises(ValueError):
                    decode(payload)
        duplicate = json.dumps(VECTORS["passed"]).replace('"status": "passed"', '"status": "passed", "status": "passed"')
        with self.assertRaises(ValueError):
            decode_state(duplicate.encode())


class V2Scheduling(baseline.SchedulerQualification):
    def setUp(self):
        super().setUp()
        snapshot = decode(VECTORS["negotiated_planned"])
        self.stream, self.installation = snapshot.stream_id, snapshot.installation_id
        self.category = next(iter(snapshot.categories))
        self.alarm = snapshot.occurrences[0].alarm_id
        self.scope = (self.stream, self.category)
        self.state.forecast_streams = {self.stream}
        self.now = snapshot.generated_at

    def project_vector(self, name, *, update_clock=True, epoch=1):
        snapshot = decode(VECTORS[name])
        if snapshot.targets is not None:
            snapshot = replace(snapshot, target_epoch=epoch)
        if update_clock:
            self.now = snapshot.generated_at
        self.state.phones[self.stream] = PhoneProjection(snapshot, self.now)
        return snapshot

    async def test_v2_passed_restart_and_last_second_of_catch_up(self):
        snapshot = self.project_vector("negotiated_planned")
        target = snapshot.occurrences[0].target_at
        self.bind("after_target", offset=86_400, tolerance=86_400)
        await self.refresh()
        self.assertTrue(self.store.data["target_arms"])
        self.project_vector("passed")
        await self.refresh()
        self.engine = self.restart()
        self.bind("after_target", offset=86_400, tolerance=86_400)
        self.bind("after_target", key="new", offset=86_400, tolerance=86_400)
        self.now = target + timedelta(days=2)
        await self.refresh()
        self.assertEqual([name for name, _ in self.actions], ["after_target"])
        self.now += timedelta(microseconds=100)
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_v2_pending_survives_early_stop_and_reload(self):
        target = self.project_vector("progressive_armed").occurrences[0].target_at
        self.bind("after_target", offset=600)
        self.bind("at_target")
        await self.refresh()
        self.project_vector("early_stop")
        await self.refresh()
        self.engine = self.restart()
        self.bind("after_target", offset=600)
        await self.refresh()
        self.assertEqual(self.timer, target + timedelta(minutes=10))
        self.now = self.timer
        await self.refresh()
        self.assertEqual([name for name, _ in self.actions], ["after_target"])
        self.assertEqual(self.actions[0][1]["sound_start"], "2026-12-03T07:45:00+00:00")

    async def test_v2_move_replaces_target_without_replay(self):
        old = self.project_vector("negotiated_planned").occurrences[0].target_at
        self.bind("after_target", offset=600)
        await self.refresh()
        new = self.project_vector("before_moved").occurrences[0].target_at
        await self.refresh()
        self.assertEqual(self.timer, new + timedelta(minutes=10))
        self.now = old + timedelta(minutes=10)
        await self.refresh()
        self.assertFalse(self.actions)
        self.now = new + timedelta(minutes=10)
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_v2_invalidations_neutralize_armed_reference(self):
        for case in ("unknown_after_gap", "before_skipped", "before_ineligible", "withdrawn", "expired_reference"):
            with self.subTest(case=case):
                self.store.data = None
                self.engine = self.restart()
                original = self.project_vector("negotiated_planned")
                self.bind("after_target", offset=600, tolerance=60)
                await self.refresh()
                self.project_vector(case)
                await self.refresh()
                self.assertFalse(self.engine.target_arms)
                self.now = max(self.now, original.occurrences[0].target_at + timedelta(minutes=10))
                await self.refresh()
                self.assertFalse(self.actions)

    async def test_v2_withdrawal_and_downgrade_drop_arm_even_without_rules(self):
        self.project_vector("negotiated_planned")
        self.bind("after_target", offset=600, tolerance=60)
        await self.refresh()
        self.engine.bindings.clear()
        self.project_vector("legacy_planned")
        await self.refresh()
        self.assertFalse(self.engine.target_arms)
        snapshot = self.project_vector("passed")
        self.bind("after_target", offset=600, tolerance=60)
        await self.refresh()
        self.assertEqual(self.timer, snapshot.forecast_until)  # Only the knowledge cleanup remains.

    async def test_v2_epoch_blocks_old_store_after_downgrade_and_restore(self):
        stored = {False: None, True: None}
        hass = self.hass
        receiver = StateReceiver(hass, SimpleNamespace(async_state_route=self.route), clock=lambda: self.now)

        async def read(store):
            return deepcopy(stored[store])

        async def write(store, data):
            stored[store] = deepcopy(data)

        def project(entry, stream, record):
            if record is None:
                self.state.phones.pop(stream, None)
            else:
                self.state.phones[stream] = PhoneProjection(*record)

        async def submit(name, revision):
            payload = VECTORS[name] | {"revision": revision}
            body = json.dumps(payload).encode()
            snapshot = decode_state(body)
            self.now = snapshot.generated_at
            result, _ = await receiver.async_receive(SimpleNamespace(
                pairing_id=UUID(int=99), installation_id=UUID(self.installation),
            ), snapshot, body)
            self.assertEqual(result, 200)

        with (patch.object(receiver, "_store", side_effect=lambda pairing, guard=False: guard),
              patch.object(receiver, "_write", side_effect=write),
              patch.object(receiver, "_project", side_effect=project),
              patch("custom_components.horeveil.state_receiver.async_load_store", side_effect=read)):
            await submit("negotiated_planned", 1)
            self.bind("after_target", offset=600)
            await self.refresh()
            self.assertTrue(self.store.data["target_arms"])
            await submit("legacy_planned", 2)
            self.assertNotIn("target_epoch", stored[True])
            await submit("negotiated_planned", 3)
            await submit("passed", 4)
            guard, restored = await receiver._read("entry", str(UUID(int=99)), self.stream)
            self.assertEqual(guard["target_epoch"], 3)
            self.assertEqual(restored[0].target_epoch, 3)
            project("entry", self.stream, restored)
        self.engine = self.restart()
        self.bind("after_target", offset=600)
        await self.refresh()
        self.assertFalse(self.engine.target_arms)
        self.assertIsNone(self.timer)

    async def route(self, _pairing):
        return "entry", self.stream

    async def test_v2_preserves_historical_mode_after_passage(self):
        mode = baseline.uid(44)
        other_mode = baseline.uid(45)

        def mode_snapshot(name, selected, shared=True):
            snapshot = self.project_vector(name)
            category = replace(snapshot.categories[self.category], configuration=(
                {"enabled": True, "mode_filtering": True, "mode_id": selected, "mode_label": None} if shared else None
            ))
            self.state.phones[self.stream] = PhoneProjection(
                replace(snapshot, categories={self.category: category}), self.now,
            )
            return snapshot

        target = mode_snapshot("negotiated_planned", mode).occurrences[0].target_at
        self.bind("after_target", offset=600, mode=f"{self.stream}/{mode}")
        await self.refresh()
        mode_snapshot("passed", mode)
        await self.refresh()
        mode_snapshot("passed", other_mode)
        self.now += timedelta(seconds=1)
        await self.refresh()
        self.now = target + timedelta(minutes=10)
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_v2_move_during_claim_does_not_consume_occurrence(self):
        target = self.project_vector("negotiated_planned").occurrences[0].target_at
        self.bind("after_target", offset=600)
        await self.refresh()
        self.project_vector("passed")
        await self.refresh()
        self.now = target + timedelta(minutes=10)
        write = self.store.async_save
        new = None

        async def move_during_write(document):
            nonlocal new
            if new is None and document["spent"]:
                new = self.project_vector("before_moved", update_clock=False).occurrences[0].target_at
            await write(document)

        with patch.object(self.store, "async_save", side_effect=move_during_write):
            await self.refresh()
        self.assertFalse(self.store.data["spent"])
        self.assertFalse(self.actions)
        await self.refresh()
        self.assertEqual(self.timer, new + timedelta(minutes=10))
        self.now = self.timer
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_v2_claim_does_not_expose_revoked_category(self):
        snapshot = self.project_vector("negotiated_planned")
        row = snapshot.occurrences[0]
        self.scope = (None, None)
        self.bind("at_target")
        await self.refresh()
        self.now = row.target_at
        write = self.store.async_save
        other = baseline.uid(80)

        async def change_consent(document):
            newer = replace(snapshot, generation=2, target_epoch=2,
                            categories={other: replace(snapshot.categories[self.category], id=other)},
                            targets=ForecastTargets({other: self.now}, {}),
                            occurrences=(replace(row, category_id=other),))
            self.state.phones[self.stream] = PhoneProjection(newer, self.now)
            await write(document)

        with patch.object(self.store, "async_save", side_effect=change_consent):
            await self.refresh()
        self.assertFalse(self.actions)

    async def test_v2_coverage_is_per_source_and_grant(self):
        snapshot = self.project_vector("complete_empty")
        rules = {"type": "forecast_absent", "window": {"hours": 8}}

        def absent(scope, **filters):
            return advanced.evaluate_window(self.hass, self.catalog, scope, rules | filters, self.now)

        self.assertTrue(absent(self.scope))
        self.assertTrue(absent((self.stream, None), category=advanced.NONE))
        self.assertTrue(absent((None, None)))
        self.assertFalse(absent(self.scope, window={"days": 60}))
        self.assertFalse(absent(self.scope, mode=advanced.NONE))
        self.assertFalse(absent((self.stream, baseline.uid(55))))
        self.state.forecast_streams.add(baseline.uid(99))
        self.assertFalse(absent((None, None)))
        self.assertTrue(absent(self.scope))
        self.state.forecast_streams.remove(baseline.uid(99))
        self.project_vector("unreadable_empty")
        self.assertFalse(absent((None, None)))
        self.project_vector("negotiated_planned")
        self.assertFalse(absent(self.scope))
        self.assertTrue(advanced.evaluate_window(self.hass, self.catalog, self.scope,
                                                rules | {"type": "forecast_present"}, self.now))
        self.project_vector("complete_empty")
        self.now = snapshot.forecast_until
        self.assertFalse(absent(self.scope))

    async def measure_volume(self, *, global_rules):
        snapshot = self.project_vector("complete_empty")
        self.scope = (None, None)
        for stream in (self.stream, baseline.uid(51), baseline.uid(52), baseline.uid(53)):
            rows = []
            for day in range(45):
                for alarm in range(100):
                    target = self.now + timedelta(days=day, hours=1, minutes=alarm)
                    alarm_id = baseline.uid(100 + alarm)
                    rows.append(StateOccurrence(f"{alarm_id}/{target.date()}", self.category, None, target, target))
            self.state.phones[stream] = PhoneProjection(replace(
                snapshot, occurrences=tuple(rows), stream_id=stream, installation_id=stream,
                targets=ForecastTargets({self.category: self.now}, {}),
            ), self.now)
        streams = tuple(self.state.phones)
        for index in range(120):
            filters = {} if global_rules else {"alarm": f"{streams[index % 4]}/{baseline.uid(100 + index % 100)}"}
            self.bind("after_target", key=f"rule-{index}", offset=30 + index, **filters)
        measurements = []
        for _ in range(8):
            started = perf_counter()
            await self.refresh()
            measurements.append((perf_counter() - started) * 1000)
        self.assertEqual(len(self.engine.target_arms), 480 if global_rules else 120)
        self.assertIsNotNone(self.timer)
        profile = "global" if global_rules else "filtered"
        print(f"v2 / 18,000 rows, 120 {profile} rules, 1 timer: {measurements[0]:.1f} ms cold, "
              f"{median(measurements[1:]):.1f} ms median, {len(json.dumps(self.store.data)):,} B")

    async def test_v2_volume(self):
        await self.measure_volume(global_rules=False)

    async def test_v2_global_volume(self):
        await self.measure_volume(global_rules=True)


def load_tests(loader, tests, pattern):
    suite = loader.loadTestsFromTestCase(WireContract)
    suite.addTests(V2Scheduling(name) for name in loader.getTestCaseNames(V2Scheduling) if name.startswith("test_v2_"))
    return suite


if __name__ == "__main__":
    unittest.main()
