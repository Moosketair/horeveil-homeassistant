"""Controlled-clock qualification with the installed Core helpers and a verifiable Store double."""

import asyncio
from copy import deepcopy
from dataclasses import replace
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
from custom_components.horeveil import device_condition, device_trigger
from custom_components.horeveil.catalog import Catalog, CatalogItem, parse_catalog
from custom_components.horeveil.const import CATALOG_ENTRIES, EVENT_RECEIVERS, STATE_ENTRIES
from custom_components.horeveil.device_trigger import TRIGGER_SCHEMA
from custom_components.horeveil.diagnostic_journal import JOURNAL, DiagnosticJournal
from custom_components.horeveil.realtime import parse_event
from custom_components.horeveil.schedule_runtime import SCHEDULERS
from custom_components.horeveil.state_entities import PhoneProjection
from custom_components.horeveil.state_snapshot import ForecastTargets, StateAbsence, StateCategory, StateOccurrence, StateSnapshot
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

    def set_selector_catalog(self, alarms, *, stream=None, generation=1, names=True, modes=True):
        stream = stream or self.stream
        categories = {key: CatalogItem(key, "Catégorie de recette" if names else None)
                      for key in {self.category, *(item.category_id for item in alarms if item.category_id)}}
        other_mode = uid(20)
        self.catalog.catalogs[stream] = Catalog(
            self.installation, stream, generation, generation, True, names, modes, frozenset({"ringing"}),
            categories, {item.id: item for item in alarms},
            {other_mode: CatalogItem(other_mode, "Mode de recette" if names else None, self.category)}
            if modes else {}, str(generation),
        )

    def set_selector_forecast(self, *rows, stream=None, labels=True, uncategorized=True, enabled=True,
                              coverage_start=None, valid=True, v2=True, generation=1, revision=1, digest="1"):
        stream = stream or self.stream
        self.project(*rows, stream=stream, expires=self.now + timedelta(days=2) if valid else self.now,
                     generation=generation, digest=digest)
        snapshot = self.state.phones[stream].snapshot
        category = snapshot.categories[self.category]
        sources = {self.category: coverage_start or snapshot.generated_at}
        if uncategorized:
            sources[None] = sources[self.category]
        snapshot = replace(
            snapshot, revision=revision, scope=snapshot.scope | ({"labels"} if labels else set()),
            categories={self.category: replace(category, configuration=category.configuration | {"enabled": enabled})},
            targets=ForecastTargets(sources, {}) if v2 else None,
            target_epoch=1 if v2 else None,
        )
        self.state.phones[stream] = PhoneProjection(snapshot, self.now)

    def enable_selector_api(self, *, language="fr"):
        self.catalog.localized = lambda fr, en: fr if language == "fr" else en
        self.catalog.item_name = lambda kind, item: item.label or f"{kind} {item.id[-4:]}"
        self.catalog.phone_name = lambda stream: f"Téléphone {stream[-4:]}"
        self.enterContext(patch.object(device_trigger, "_target",
                                      side_effect=lambda *args: (self.device, self.catalog, self.scope)))
        self.enterContext(patch.object(device_condition, "_target", side_effect=device_trigger._target))
        self.enterContext(patch.object(device_trigger, "dt_util", SimpleNamespace(utcnow=lambda: self.now)))
        self.enterContext(patch.object(device_condition, "dt_util", device_trigger.dt_util))

    async def selector_options(self, kind, field="alarm", **config):
        config.update(type=kind, device_id="device")
        capabilities = (device_condition.async_get_condition_capabilities if kind in advanced.CONDITION_TYPES
                        else device_trigger.async_get_trigger_capabilities)
        fields = (await capabilities(self.hass, config))["extra_fields"].schema
        return {option["value"]: option["label"] for option in fields[field].config["options"]}

    async def test_03s_catalog_alarms_are_selectable_without_occurrences(self):
        self.enable_selector_api()
        self.scope = (self.stream, None)
        target = self.now + timedelta(minutes=5)
        # The projection omits these four catalogue items when Android suppresses or postpones their ringing.
        disabled = CatalogItem(uid(30), "Désactivé", self.category)
        other_mode = CatalogItem(uid(31), "Autre mode", self.category, assigned_mode_id=uid(20))
        absence = CatalogItem(uid(32), "Absence", self.category)
        beyond = CatalogItem(uid(33), "Hors horizon", self.category)
        active = CatalogItem(self.alarm, "Actif", self.category)
        uncategorized = CatalogItem(uid(34), "Sans parent")
        outside = CatalogItem(uid(35), "Privé", uid(36))
        self.set_selector_catalog([active, disabled, other_mode, absence, beyond, uncategorized, outside])
        self.set_selector_forecast(self.row(target, name="Actif"), v2=True)
        wanted = {f"{self.stream}/{item.id}" for item in (active, disabled, other_mode, absence, beyond, uncategorized)}
        for kind in (*advanced.FORECAST_TYPES, *advanced.CONDITION_TYPES):
            self.assertEqual((await self.selector_options(kind)).keys(), wanted | {advanced.ALL})
        self.assertEqual((await self.selector_options("before_target", "category")).keys(),
                         {advanced.ALL, advanced.NONE, f"{self.stream}/{self.category}"})
        self.assertIn(f"{self.stream}/{outside.category_id}", await self.selector_options("after_ringing", "category"))
        self.set_selector_forecast(enabled=False)
        self.assertEqual((await self.selector_options("at_target")).keys(), wanted | {advanced.ALL})
        self.set_selector_forecast()
        phone = self.state.phones[self.stream]
        period = StateAbsence(uid(37), "holiday", "Absence de recette", (self.category,),
                              self.now - timedelta(days=1), self.now + timedelta(days=1))
        self.state.phones[self.stream] = PhoneProjection(replace(
            phone.snapshot, scope=phone.snapshot.scope | {"absences"}, periods=(period,),
            absences_until=phone.snapshot.forecast_until,
        ), self.now)
        self.assertIn(f"{self.stream}/{absence.id}", await self.selector_options("at_target"))
        self.assertIn("at_target", {row["type"] for row in await device_trigger.async_get_triggers(self.hass, "device")})
        self.assertEqual({row["type"] for row in await device_condition.async_get_conditions(self.hass, "device")},
                         set(advanced.CONDITION_TYPES))

        self.scope = (self.stream, self.category)
        self.assertEqual((await self.selector_options("forecast_present")).keys(),
                         (wanted - {f"{self.stream}/{uncategorized.id}"}) | {advanced.ALL})
        self.assertIn(f"{self.stream}/{other_mode.id}", await self.selector_options("after_ringing"))
        self.assertIn(f"{self.stream}/{other_mode.id}", await self.selector_options("alarm_started"))
        self.assertIn(f"{self.stream}/{uid(20)}", await self.selector_options("at_target", "mode"))
        self.assertIn(f"{self.stream}/{uid(20)}", await self.selector_options("mode_changed", "new_mode"))

    async def test_03s_independent_grants_rename_and_withdrawal(self):
        self.enable_selector_api(language="en")
        self.scope = (None, None)
        target = self.now + timedelta(minutes=5)
        catalogued = CatalogItem(self.alarm, "Homonyme", self.category)
        only_forecast = uid(45)
        uncategorized = CatalogItem(uid(46), "Autre")
        other = uid(48)
        self.set_selector_catalog([catalogued, uncategorized])
        self.set_selector_forecast(self.row(target, alarm=only_forecast, name="Prévision seule"), uncategorized=False)
        self.set_selector_catalog([catalogued], stream=other)
        self.set_selector_forecast(stream=other)
        value = f"{self.stream}/{self.alarm}"
        foreign = f"{other}/{self.alarm}"
        forecast = f"{self.stream}/{only_forecast}"
        options = await self.selector_options("before_target")
        self.assertNotEqual(options[value], options[foreign])
        self.assertEqual(options[forecast], "Prévision seule")
        self.assertNotIn(f"{self.stream}/{uncategorized.id}", options)
        self.assertNotIn(f"{self.stream}/{only_forecast}", await self.selector_options("after_ringing"))

        self.set_selector_catalog([replace(catalogued, label="Renommé")], generation=2)
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "Renommé")
        self.set_selector_forecast(self.row(target, name="Nom de la projection"))
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "Nom de la projection")
        self.set_selector_forecast(self.row(target, name=None))
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "Renommé")
        self.set_selector_forecast(labels=False)
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "alarm 0003")
        self.assertEqual((await self.selector_options("before_target", "mode"))[f"{self.stream}/{uid(20)}"],
                         "mode 0014")
        self.set_selector_catalog([replace(catalogued, label=None)], generation=3, names=False, modes=False)
        self.set_selector_forecast()
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "alarm 0003")
        self.set_selector_catalog([], generation=4)
        self.assertNotIn(value, await self.selector_options("before_target"))
        self.assertEqual((await self.selector_options("before_target", alarm=value))[value], "Unavailable")
        self.set_selector_catalog([catalogued], generation=5)
        self.set_selector_forecast(valid=False)
        self.assertNotIn(value, await self.selector_options("forecast_present"))
        self.scope = (self.stream, None)
        self.assertEqual(await device_condition.async_get_conditions(self.hass, "device"), [])
        self.set_selector_catalog([catalogued, uncategorized], generation=6)
        self.set_selector_forecast(v2=False)
        options = await self.selector_options("forecast_present")
        self.assertIn(value, options)
        self.assertNotIn(f"{self.stream}/{uncategorized.id}", options)
        self.set_selector_forecast()
        # A grant for another installation cannot contribute metadata to this forecast.
        catalog = self.catalog.catalogs[self.stream]
        self.catalog.catalogs[self.stream] = replace(catalog, installation_id=uid(49))
        self.assertNotIn(value, await self.selector_options("forecast_present"))

    async def test_category_filters_keep_saved_incompatible_and_withdrawn_references(self):
        self.enable_selector_api()
        self.scope = (self.stream, None)
        other_category, other_alarm = uid(51), uid(52)
        uncategorized_alarm = uid(53)
        self.set_selector_catalog([
            CatalogItem(self.alarm, "Matin", self.category),
            CatalogItem(other_alarm, "Soir", other_category),
            CatalogItem(uncategorized_alarm, "Ponctuel"),
        ])
        self.set_selector_forecast()
        phone = self.state.phones[self.stream]
        snapshot = phone.snapshot
        self.state.phones[self.stream] = PhoneProjection(replace(
            snapshot,
            categories=snapshot.categories | {other_category: StateCategory(other_category, "Soir", None, None)},
            targets=replace(snapshot.targets, coverage=snapshot.targets.coverage | {
                other_category: snapshot.generated_at,
            }),
        ), self.now)
        selected = f"{self.stream}/{self.category}"
        morning, evening, independent = (
            f"{self.stream}/{item}" for item in (self.alarm, other_alarm, uncategorized_alarm)
        )
        for kind in ("alarm_started", "after_ringing", "forecast_absent"):
            choices = await self.selector_options(kind)
            self.assertIn(" · ", choices[morning])
            self.assertIn(" · Sans catégorie", choices[independent])
            self.assertEqual((await self.selector_options(kind, category=selected)).keys(), {advanced.ALL, morning})
            saved = await self.selector_options(kind, category=selected, alarm=evening)
            self.assertEqual(saved[evening], "Hors de la catégorie choisie")
        for kind in ("after_ringing", "forecast_absent"):
            self.assertEqual((await self.selector_options(kind, category=advanced.NONE)).keys(),
                             {advanced.ALL, independent})
        mode = f"{self.stream}/{uid(20)}"
        self.assertIn(" · Catégorie de recette", (await self.selector_options("after_ringing", "mode"))[mode])
        self.assertEqual((await device_trigger.async_get_triggers(self.hass, "device"))[0]["type"], "after_ringing")
        catalog = self.catalog.catalogs[self.stream]
        catalog.alarms[self.alarm] = replace(catalog.alarms[self.alarm], label="Hors de la catégorie choisie")
        choices = await self.selector_options("after_ringing", category=selected, alarm=evening)
        self.assertEqual(choices[evening], "Hors de la catégorie choisie")
        self.assertNotEqual(choices[morning], choices[evening])
        self.set_selector_catalog([CatalogItem(self.alarm, "Matin", self.category)], generation=2)
        for kind in ("alarm_started", "after_ringing", "forecast_absent"):
            saved = await self.selector_options(kind, category=selected, alarm=evening)
            self.assertEqual(saved[evening], "Indisponible")

    async def test_03s_saved_alarm_and_conditions_follow_real_forecast(self):
        self.enable_selector_api()
        value = f"{self.stream}/{self.alarm}"
        config = {"device_id": "device", "alarm": value, "window": {"minutes": 10}}
        positive = device_condition.async_condition_from_config(self.hass, config | {"type": "forecast_present"})
        negative = device_condition.async_condition_from_config(self.hass, config | {"type": "forecast_absent"})
        self.set_selector_catalog([CatalogItem(self.alarm, "Réveil de recette", self.category)])
        self.assertFalse(negative(self.hass))
        self.set_selector_forecast(coverage_start=self.now + timedelta(seconds=1))
        self.assertFalse(negative(self.hass))
        self.set_selector_forecast(valid=False)
        self.assertFalse(negative(self.hass))
        target = self.now + timedelta(minutes=5)
        self.set_selector_forecast()
        self.bind("before_target", offset=60, alarm=value)
        await self.refresh()
        self.assertFalse(positive(self.hass))
        self.assertTrue(negative(self.hass))
        self.assertFalse(self.actions)
        self.assertFalse(any(binding.armed for binding in self.engine.bindings.values()))

        self.set_selector_forecast(self.row(target))
        await self.refresh()
        self.assertTrue(positive(self.hass))
        self.assertFalse(negative(self.hass))
        self.now = target - timedelta(minutes=1)
        await self.refresh()
        self.assertEqual([key for key, _ in self.actions], ["before_target"])

        self.set_selector_catalog([], generation=2)
        self.set_selector_forecast(self.row(target + timedelta(minutes=2), alarm=uid(50)))
        self.assertFalse(positive(self.hass))
        self.assertFalse(negative(self.hass))
        unavailable_mode = config | {"type": "forecast_absent", "alarm": advanced.ALL,
                                     "mode": f"{self.stream}/{uid(50)}"}
        self.assertFalse(device_condition.async_condition_from_config(self.hass, unavailable_mode)(self.hass))
        await self.refresh()
        self.assertEqual(len(self.actions), 1)

    async def test_absence_requires_alarm_and_named_mode_to_share_a_category(self):
        self.enable_selector_api()
        self.scope = (self.stream, None)
        other_category, other_mode = uid(51), uid(52)
        self.set_selector_catalog([CatalogItem(self.alarm, "Matin", self.category)])
        catalog = self.catalog.catalogs[self.stream]
        catalog.categories[other_category] = CatalogItem(other_category, "Soir")
        catalog.modes[other_mode] = CatalogItem(other_mode, "Mode du soir", other_category)

        config = {"device_id": "device", "type": "forecast_absent", "window": {"hours": 8},
                  "alarm": f"{self.stream}/{self.alarm}"}
        compatible = config | {"mode": f"{self.stream}/{self.mode}"}
        incompatible = config | {"mode": f"{self.stream}/{other_mode}"}
        check = lambda rule: device_condition.async_condition_from_config(self.hass, rule)(self.hass)
        other = StateCategory(other_category, "Soir", {
            "enabled": True, "mode_filtering": True, "mode_id": other_mode, "mode_label": None,
        }, None)
        target = self.now + timedelta(hours=1)

        for rows in ((), (self.row(target),)):
            self.set_selector_forecast(*rows)
            snapshot = self.state.phones[self.stream].snapshot
            for catalog_only in (False, True):
                with self.subTest(occurrence=bool(rows), mode_catalog_only=catalog_only):
                    category = replace(other, configuration=other.configuration | {"mode_id": None}) if catalog_only else other
                    self.state.phones[self.stream] = PhoneProjection(replace(
                        snapshot,
                        categories=snapshot.categories | {other_category: category},
                        targets=replace(snapshot.targets, coverage=snapshot.targets.coverage | {
                            other_category: snapshot.generated_at,
                        }),
                    ), self.now)
                    self.assertFalse(check(incompatible))
                    self.assertEqual(check(compatible), not rows)
                    self.assertEqual(check(config), not rows)
                    self.assertEqual(check(compatible | {"type": "forecast_present"}), bool(rows))

    async def test_03s_handoff_counts_across_reload_projection_and_recalculation(self):
        self.device.config_entry_id = "entry"
        registry = SimpleNamespace(async_get=lambda _: self.device)
        self.hass.config = SimpleNamespace(path=lambda *parts: str(Path(*parts)))
        self.hass.loop = asyncio.get_running_loop()
        self.enterContext(patch.object(scheduler.device_registry, "async_get", return_value=registry))
        self.enterContext(patch.object(scheduler, "async_dispatcher_send"))
        start = self.now
        for scenario in ("single", "two automations", "reload", "new projection", "recalculation", "two occurrences"):
            with self.subTest(scenario=scenario):
                self.now = start
                self.actions.clear()
                self.store.data = None
                self.engine = self.restart()
                self.hass.data[SCHEDULERS] = {"entry": self.engine}
                journal = DiagnosticJournal(self.hass, clock=lambda: self.now.timestamp())
                journal._plan = lambda delay: None
                self.hass.data[JOURNAL] = journal
                target = self.now + timedelta(minutes=5)
                rows = [self.row(target)]
                if scenario == "two occurrences":
                    rows.append(self.row(target, alarm=uid(90)))
                self.set_selector_forecast(*rows, generation=11)

                async def add(owner):
                    return await scheduler.async_attach(
                        self.hass, {"device_id": "device", "type": "before_target", "offset": {"seconds": 60}},
                        lambda: owner, {"domain": "automation", "name": owner, "trigger_data": {"id": "0"}},
                    )

                remove = await add("first")
                if scenario == "two automations":
                    await add("second")
                await self.refresh()
                if scenario == "reload":
                    remove()
                    remove = await add("first")
                    await self.refresh()
                    self.assertEqual(len(self.engine.bindings), 1)
                if scenario == "new projection":
                    self.set_selector_forecast(self.row(target, name="Nouveau nom"), digest="2", generation=11,
                                               revision=2)
                    await self.refresh()
                    self.assertEqual(self.timer, target - timedelta(seconds=60))
                self.now = target - timedelta(seconds=60)
                await self.refresh()
                if scenario == "reload":
                    # A reload after handoff must also respect the existing claim.
                    remove()
                    await add("first")
                    await self.refresh()
                if scenario == "recalculation":
                    next_target = target + timedelta(days=1)
                    row = replace(self.row(next_target), occurrence_id=f"{self.alarm}/2027-03-29")
                    self.set_selector_forecast(self.row(target), row, digest="2", generation=11, revision=2)
                    await self.refresh()
                    self.assertEqual(self.timer, next_target - timedelta(seconds=60))
                await self.refresh()
                expected = ["first", "second"] if scenario == "two automations" else ["first"]
                if scenario == "two occurrences":
                    expected = ["first", "first"]
                    self.assertEqual(len({data["occurrence_id"] for _, data in self.actions}), 2)
                self.assertCountEqual([key for key, _ in self.actions], expected)
                handed_off = [row for row in journal.rows.values() if row["code"] == "handed_off"]
                self.assertFalse(journal.unavailable)
                self.assertEqual(len(handed_off), 1)
                self.assertEqual(handed_off[0]["count"], len(expected))
                self.assertEqual(handed_off[0]["reference"], int(target.timestamp()))
                self.assertEqual(handed_off[0]["generation"], 11)

    def test_native_duration_schema(self):
        base = {"platform": "device", "domain": "horeveil", "device_id": "test", "type": "before_target"}
        for offset in ({}, {"seconds": 1}, {"hours": 24}):
            self.assertEqual(TRIGGER_SCHEMA(base | {"offset": offset})["offset"], offset)
        for offset in ({"hours": -1}, {"hours": 24, "seconds": 1}, {"minutes": 0.5}, {"seconds": True}):
            with self.assertRaises(probatio.Invalid):
                TRIGGER_SCHEMA(base | {"offset": offset})


if __name__ == "__main__":
    unittest.main()
