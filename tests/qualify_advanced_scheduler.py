"""Controlled-clock qualification with the installed Core helpers and a verifiable Store double."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import probatio
from homeassistant.core import HassJob

from custom_components.horeveil import advanced_automation as advanced, advanced_scheduler as scheduler
from custom_components.horeveil.catalog import parse_catalog
from custom_components.horeveil.const import CATALOG_ENTRIES, EVENT_RECEIVERS, STATE_ENTRIES
from custom_components.horeveil.device_trigger import TRIGGER_SCHEMA
from custom_components.horeveil.realtime import parse_event
from custom_components.horeveil.schedule_runtime import SCHEDULERS
from custom_components.horeveil.state_entities import PhoneProjection
from custom_components.horeveil.state_snapshot import StateCategory, StateOccurrence, StateSnapshot
from realtime_fixture import synthetic_event, stamp


def uid(number):
    return str(UUID(int=number))


class Store:
    data = None

    async def async_save(self, document):
        self.data = deepcopy(document)


class SchedulerQualification(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime(2027, 3, 28, 0, 0, tzinfo=UTC)
        self.stream, self.category, self.alarm, self.mode, self.installation = map(uid, range(1, 6))
        self.scope = (self.stream, self.category)
        self.actions = []
        self.store = Store()
        self.device = SimpleNamespace(disabled=False)
        self.state = SimpleNamespace(phones={})
        self.catalog = SimpleNamespace(entry=SimpleNamespace(entry_id="entry"), catalogs={}, _applied={})
        self.hass = SimpleNamespace(
            data={CATALOG_ENTRIES: {"entry": self.catalog}, STATE_ENTRIES: {"entry": self.state},
                  EVENT_RECEIVERS: {"entry": object()}},
            is_stopping=False, bus=SimpleNamespace(async_listen_once=lambda *args: lambda: None),
            async_run_hass_job=lambda job, data: self.actions.append((job.target(), data["trigger"])),
            async_create_task=lambda job, name, eager_start=True: asyncio.get_running_loop().create_task(
                job, name=name, eager_start=eager_start,
            ),
        )
        self.timer = None
        self.enterContext(patch.object(scheduler, "schedule_store", return_value=self.store))
        self.enterContext(patch.object(scheduler, "async_load_store", side_effect=self.read_store))
        self.enterContext(patch.object(scheduler, "_target", side_effect=lambda *args: (self.device, self.catalog, self.scope)))
        self.enterContext(patch.object(scheduler, "dt_util", SimpleNamespace(utcnow=lambda: self.now)))
        self.enterContext(patch.object(scheduler, "async_track_point_in_utc_time", side_effect=self.track))
        self.engine = self.restart()

    async def read_store(self, store):
        return deepcopy(store.data)

    def track(self, hass, action, point):
        assert self.timer is None
        self.timer = point

        def cancel():
            self.timer = None

        return cancel

    def restart(self):
        self.timer = None
        engine = scheduler.Scheduler(self.hass, "entry")
        engine.ready = True
        engine.changed = lambda: None
        return engine

    def bind(self, kind, key=None, offset=0, tolerance=0, **filters):
        key = key or kind
        binding = scheduler.Binding(
            {"device_id": "device", "type": kind, **filters}, HassJob(lambda: key), {}, key,
            timedelta(seconds=offset), timedelta(seconds=tolerance),
        )
        self.engine.bindings[object()] = binding
        return binding

    def row(self, target, lead=0, *, alarm=None, category=None, name="Réveil"):
        alarm = alarm or self.alarm
        category = self.category if category is None else category
        return StateOccurrence(f"{alarm}/2027-03-28", category, name, target - timedelta(seconds=lead), target)

    def project(self, *rows, stream=None, digest="1", expires=None, end=None, age=2, with_mode=True, generation=1):
        stream = stream or self.stream
        snapshot = StateSnapshot(
            self.installation, stream, 1, generation, self.now - timedelta(days=age),
            frozenset({"forecast", "configuration"}), None,
            {self.category: StateCategory(self.category, None, {
                "enabled": True, "mode_filtering": True, "mode_id": self.mode, "mode_label": None,
            } if with_mode else None, None)},
            expires or self.now + timedelta(days=30),
            tuple(sorted(rows, key=lambda row: row.sound_start)), None, None, (), digest * 64,
            end or self.now + timedelta(days=60),
        )
        self.state.phones[stream] = PhoneProjection(snapshot, self.now)

    async def refresh(self):
        if not self.engine.loaded:
            await self.engine.load()
        await self.engine.refresh()

    async def test_four_forecasts_across_midnight_and_dst(self):
        target = self.now + timedelta(hours=2)
        self.project(self.row(target, 15 * 60))
        self.bind("before_target", offset=30 * 60)
        self.bind("before_first_sound", offset=10 * 60)
        self.bind("at_target")
        self.bind("after_target", offset=24 * 3600)
        await self.refresh()
        times = [target - timedelta(minutes=30), target - timedelta(minutes=25), target,
                 target + timedelta(days=1)]
        zone = ZoneInfo("Europe/Paris")
        self.assertNotEqual(self.now.astimezone(zone).utcoffset(), target.astimezone(zone).utcoffset())
        for expected in times:
            self.assertEqual(self.timer, expected)
            self.now = expected + timedelta(seconds=1)
            await self.refresh()
        self.assertEqual([key for key, _ in self.actions], list(advanced.FORECAST_TYPES))

    async def test_filter_change_rename_and_independent_automations(self):
        target = self.now + timedelta(hours=2)
        self.project(self.row(target))
        for key in ("first", "second"):
            self.bind("before_target", key=key, offset=30, alarm=f"{self.stream}/{self.alarm}",
                      mode=f"{self.stream}/{self.mode}")
        await self.refresh()
        self.project(self.row(target, name="Renommé"), digest="2", with_mode=False)
        await self.refresh()
        self.assertIsNone(self.timer)
        self.project(self.row(target, name="Renommé"), digest="3")
        await self.refresh()
        self.now = target - timedelta(seconds=30)
        await self.refresh()
        self.assertCountEqual([key for key, _ in self.actions], ["first", "second"])
        self.project(self.row(target + timedelta(hours=3)), digest="4")
        await self.refresh()
        self.assertEqual(len(self.actions), 2)

    async def test_restart_recovery_and_same_deadline_after_revision(self):
        target = self.now + timedelta(minutes=5)
        self.project(self.row(target))
        self.bind("at_target", key="skip")
        self.bind("at_target", key="catch", tolerance=600)
        await self.refresh()
        self.engine = self.restart()
        self.bind("at_target", key="skip")
        self.bind("at_target", key="catch", tolerance=600)
        self.bind("at_target", key="new", tolerance=600)
        self.now = target + timedelta(seconds=10)
        self.project(self.row(target, name="Nom modifié"), digest="2")
        await self.refresh()
        self.assertEqual([key for key, _ in self.actions], ["catch"])
        self.engine = self.restart()
        self.bind("at_target", key="catch", tolerance=600)
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_expiry_withdrawal_and_natural_disappearance(self):
        target = self.now + timedelta(minutes=30)
        self.bind("after_target", offset=600)
        self.project(self.row(target))
        await self.refresh()
        self.now = target + timedelta(minutes=1)
        self.project(digest="2")
        await self.refresh()
        self.assertIsNone(self.timer)
        self.project(self.row(target), digest="3", expires=target + timedelta(minutes=8))
        await self.refresh()
        self.assertIsNone(self.timer)
        self.project(self.row(target), digest="4")
        await self.refresh()
        self.assertEqual(self.timer, target + timedelta(minutes=10))
        self.state.phones.clear()
        self.now = target + timedelta(minutes=10)
        await self.refresh()
        self.assertEqual(self.actions, [])

    async def test_event_clocks_and_restarts(self):
        self.scope = (self.stream, None)

        data = {"event": "horeveil_catalog", "schema_version": 1, "installation_id": self.installation,
                "stream_id": self.stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
                "share_names": False, "share_modes": True, "families": ["ringing", "naps"],
                "categories": [{"id": self.category}], "modes": [{"id": self.mode, "category_id": self.category}],
                "alarms": [{"id": self.alarm, "category_id": self.category}]}
        self.catalog.catalogs[self.stream] = parse_catalog(data, json.dumps(data).encode())
        self.catalog._applied[self.stream] = ("digest", 1)
        sounds = self.now - timedelta(seconds=2)
        cases = [
            ("after_ringing", "alarm_started", {"sound_started_at": stamp(sounds), "action_origin": "automatic"}),
            ("after_ringing", "alarm_progressive_started", {"sound_started_at": stamp(sounds), "action_origin": "automatic"}),
            ("after_dismissal", "alarm_dismissed", {}),
            ("after_snooze", "alarm_snoozed", {"snooze_seconds": 300, "next_at": stamp(self.now + timedelta(minutes=5))}),
            ("after_nap", "nap_finished", {"nap_id": str(uuid4()), "segment_id": str(uuid4()), "action_origin": "automatic"}),
        ]
        for index, (kind, event_type, more) in enumerate(cases, 1):
            fact = synthetic_event(self.installation, self.stream, index, self.now, event_type=event_type,
                                   alarm_id=self.alarm, occurrence_id=f"{self.alarm}/2027-03-28",
                                   category_id=self.category, active_mode_id=self.mode, consent_generation=1, **more)
            if kind == "after_nap":
                for key in ("alarm_id", "occurrence_id", "episode_id", "sound_started_at", "category_id", "active_mode_id"):
                    fact.pop(key)
            if index != 2:
                self.bind(kind, offset=15)
            event = parse_event(fact, allow_catalog=True)
            self.engine.accepted(event, "normal")
            self.engine.accepted(event, "normal")
        await self.refresh()
        self.assertEqual(len(self.engine.events), 5)
        self.engine = self.restart()
        for kind in advanced.REAL_TYPES:
            self.bind(kind, offset=15)
        await self.refresh()
        self.now += timedelta(seconds=13)
        await self.refresh()
        self.assertCountEqual([key for key, _ in self.actions], ["after_ringing"] * 2)
        self.now += timedelta(seconds=2)
        await self.refresh()
        self.assertEqual(len(self.actions), 5)

    async def test_consent_change_blocks_recovery(self):
        target = self.now + timedelta(minutes=5)
        self.project(self.row(target))
        self.bind("at_target", tolerance=600)
        await self.refresh()
        self.state.phones.clear()
        self.now = target + timedelta(seconds=1)
        self.project(self.row(target), digest="3", generation=3)
        await self.refresh()
        self.assertEqual(self.actions, [])

    async def test_uncategorized_and_phone_scope(self):
        self.scope = (None, None)
        target = self.now + timedelta(minutes=1)
        other = uid(21)
        independent = StateOccurrence(f"{self.alarm}/2027-03-28", None, None, target, target)
        self.project(self.row(target))
        self.project(independent, stream=other)
        self.bind("at_target", key="all", category=advanced.NONE)
        self.bind("at_target", key="phone", category=advanced.NONE, alarm=f"{self.stream}/{self.alarm}")
        await self.refresh()
        self.now = target
        await self.refresh()
        self.assertEqual([key for key, _ in self.actions], ["all"])

    async def test_skip_before_first_binding_neutralizes_schedule_and_condition(self):
        target = self.now + timedelta(minutes=5)
        row = self.row(target)
        self.project(row)
        self.hass.data[SCHEDULERS] = {"entry": self.engine}
        check = {"type": "forecast_present", "window": {"hours": 8}}
        await self.refresh()
        self.assertTrue(advanced.evaluate_window(self.hass, self.catalog, self.scope, check, self.now))
        fact = synthetic_event(self.installation, self.stream, 1, self.now, event_type="alarm_skipped",
                               alarm_id=self.alarm, occurrence_id=row.occurrence_id, category_id=self.category,
                               consent_generation=1)
        for key in ("episode_id", "sound_started_at"):
            fact.pop(key)
        self.engine.invalidate_occurrence(parse_event(fact, allow_catalog=True))
        self.assertFalse(advanced.evaluate_window(self.hass, self.catalog, self.scope, check, self.now))
        await self.refresh()
        self.engine = self.restart()
        self.hass.data[SCHEDULERS]["entry"] = self.engine
        self.bind("at_target")
        await self.refresh()
        self.now = target
        await self.refresh()
        self.assertFalse(advanced.evaluate_window(self.hass, self.catalog, self.scope, check, self.now))
        self.assertEqual(self.actions, [])

    async def test_worker_rearms_after_refresh_without_store_io(self):
        target = self.now + timedelta(minutes=5)
        self.project(self.row(target))
        self.engine = scheduler.Scheduler(self.hass, "entry")
        self.engine.ready = self.engine.loaded = True
        self.bind("at_target")
        self.engine.changed()
        await self.engine.task
        self.assertIsNone(self.engine.task)
        self.assertEqual(self.timer, target)
        self.now = target
        self.engine.changed()
        await self.engine.task
        self.assertEqual([kind for kind, _ in self.actions], ["at_target"])

    async def test_volume(self):
        self.scope = (None, None)
        streams = [self.stream, uid(51), uid(52)]
        for stream in streams:
            rows = []
            for day in range(60):
                for alarm in range(100):
                    target = self.now + timedelta(days=day, hours=1, minutes=alarm)
                    alarm_id = uid(100 + alarm)
                    rows.append(StateOccurrence(f"{alarm_id}/{target.date()}", self.category, None, target, target))
            self.project(*rows, stream=stream, expires=self.now + timedelta(days=60))
        for index in range(120):
            stream = streams[index % len(streams)]
            self.bind("before_target", key=f"rule-{index}", offset=30 + index, tolerance=1800,
                      alarm=f"{stream}/{uid(100 + index % 100)}")
        journal = None
        if os.environ.get("HOREVEIL_DIAGNOSTIC_BENCH"):
            from custom_components.horeveil.diagnostic_journal import DiagnosticJournal, JOURNAL, RETENTION, export_rows

            folder = Path(self.enterContext(TemporaryDirectory(dir=Path.cwd() / ".venv")))
            self.hass.config = SimpleNamespace(path=folder.joinpath)
            self.hass.loop = asyncio.get_running_loop()
            self.hass.async_add_executor_job = asyncio.to_thread
            self.hass.async_create_background_task = self.hass.async_create_task
            clock = [self.now.timestamp()]
            journal = DiagnosticJournal(self.hass, clock=lambda: clock[0])
            self.hass.data[JOURNAL] = journal
            self.enterContext(patch.object(scheduler, "async_dispatcher_send"))
            self.addAsyncCleanup(journal.close, None)
        started = perf_counter()
        await self.refresh()
        initial = perf_counter() - started
        samples = []
        for _ in range(7):
            started = perf_counter()
            await self.refresh()
            samples.append(perf_counter() - started)
        self.assertIsNotNone(self.timer)
        self.assertEqual(len(self.engine.known), 120)
        print(f"18,000 occurrences, 120 rules, 1 timer: cold {initial * 1000:.1f} ms, "
              f"median {median(samples) * 1000:.1f} ms, {len(json.dumps(self.store.data)):,} B")
        if journal is not None:
            self.assertEqual(self.engine.pending_count, 120)
            self.assertEqual(len(await journal.read()), 120)
            started = perf_counter()
            for _ in range(1000):
                journal.record("status", "receiver_unavailable", status=503)
            aggregation = perf_counter() - started
            self.assertEqual(len(await journal.read()), 121)
            self.assertFalse(journal.path.exists())
            started = perf_counter()
            await journal.flush()
            flush = perf_counter() - started
            size = journal.path.stat().st_size
            started = perf_counter()
            json.dumps(export_rows(await journal.read())[0])
            export = perf_counter() - started
            clock[0] += RETENTION
            started = perf_counter()
            await journal.flush()
            cleanup = perf_counter() - started
            self.assertEqual(journal.path.read_bytes(), b"[]")
            print(f"Journal: 1 write for 121 rows ({size:,} B), flush {flush * 1000:.2f} ms, "
                  f"1,000 repeated errors {aggregation * 1000:.2f} ms, export {export * 1000:.2f} ms, "
                  f"cleanup {cleanup * 1000:.2f} ms")

    async def test_conditions_coverage_and_no_mode(self):
        criteria = {"type": "forecast_absent", "window": {"hours": 8}}
        check = lambda cfg=criteria, scope=self.scope: advanced.evaluate_window(
            self.hass, self.catalog, scope, cfg, self.now,
        )
        self.assertFalse(check())
        self.project(age=0)
        self.assertFalse(check())
        self.project(end=self.now + timedelta(hours=8))
        self.assertFalse(check())
        self.project()
        self.assertTrue(check())
        self.assertFalse(check(scope=(self.stream, None)))
        self.project(self.row(self.now + timedelta(hours=1)))
        self.assertFalse(check())
        self.assertTrue(check(criteria | {"type": "forecast_present"}))
        self.assertTrue(check(criteria | {"mode": advanced.NONE}))
        self.project(with_mode=False)
        self.assertFalse(check(criteria | {"mode": advanced.NONE}))
        self.project(expires=self.now)
        self.assertFalse(check())

    def test_native_duration_schema(self):
        base = {"platform": "device", "domain": "horeveil", "device_id": "test", "type": "before_target"}
        for offset in ({}, {"seconds": 1}, {"hours": 24}):
            self.assertEqual(TRIGGER_SCHEMA(base | {"offset": offset})["offset"], offset)
        for offset in ({"hours": -1}, {"hours": 24, "seconds": 1}, {"minutes": 0.5}, {"seconds": True}):
            with self.assertRaises(probatio.Invalid):
                TRIGGER_SCHEMA(base | {"offset": offset})


if __name__ == "__main__":
    unittest.main()
