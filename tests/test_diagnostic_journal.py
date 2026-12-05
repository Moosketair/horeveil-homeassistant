"""Verify journal retention, privacy, batching and isolated recovery."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from test_receiver import diagnostic_journal_module as journal_api


class DiagnosticJournalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.now = 1800000000
        self.hass = SimpleNamespace(
            config=SimpleNamespace(path=root.joinpath), data={}, loop=asyncio.get_running_loop(),
            async_add_executor_job=asyncio.to_thread,
        )
        self.journal = journal_api.DiagnosticJournal(self.hass, clock=lambda: self.now)
        self.hass.data[journal_api.JOURNAL] = self.journal
        self.addAsyncCleanup(self.journal.close, None)

    async def test_retention_and_repeat_batch_survive_restart(self):
        journal = self.journal
        journal.record("calendar", "accepted", revision=7)
        self.now += 3
        journal.record("calendar", "accepted", revision=7)
        journal.record("events", "duplicate", sequence=15)
        with patch.object(journal_api, "_write", wraps=journal_api._write) as write:
            await journal.flush()
            await journal.flush()
            self.assertEqual(write.call_count, 1)
        restored = journal_api.DiagnosticJournal(self.hass, clock=lambda: self.now)
        self.addAsyncCleanup(restored.close, None)
        self.assertEqual([row["count"] for row in await restored.read()], [2, 1])
        self.now += journal_api.RETENTION - 3
        await restored.flush()
        self.assertEqual([row["flow"] for row in await restored.read()], ["events"])
        self.now += 3
        await restored.flush()
        self.assertEqual(json.loads(journal.path.read_bytes()), [])

    async def test_global_bound_and_privacy_apply_before_persistence(self):
        journal = self.journal
        phone = uuid4()
        marker = "Horeveil-fixture-private"
        for revision in range(journal_api.MAX_ROWS + 5):
            journal_api.observe(self.hass, "states", "accepted", entry="entry-A", phone=phone,
                                revision=revision, generation=2, identifier=marker, url=marker, kind=marker)
        await journal.flush()
        persisted = journal.path.read_bytes()
        self.assertLessEqual(len(persisted) * 2, 5_000_000)
        self.assertEqual(len(await journal.read()), journal_api.MAX_ROWS)
        self.assertNotIn(marker.encode(), persisted)
        self.assertNotIn(str(phone).encode(), persisted)
        rows, aliases, _ = journal_api.export_rows(await journal.read())
        self.assertEqual(rows[0]["revision"], 5)
        self.assertEqual(list(aliases.values()), ["source-1"])
        self.assertNotIn("entry", rows[0])

    async def test_failed_write_and_erase_leave_functional_file_intact(self):
        journal = self.journal
        marker = journal.path.parent / "functional-projection"
        journal.record("events", "received", sequence=2)
        with patch.object(journal_api, "_write", side_effect=PermissionError):
            await journal.flush()
        self.assertTrue(journal.unavailable)
        self.assertEqual(len(await journal.read()), 1)
        await journal.flush()
        marker.write_text("functional", encoding="ascii")
        with patch.object(journal_api, "_remove", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                await journal.clear()
        self.assertEqual(len(await journal.read()), 1)
        await journal.clear()
        self.assertFalse(journal.path.exists())
        self.assertEqual(await journal.read(), ())
        self.assertEqual(marker.read_text(encoding="ascii"), "functional")

    async def test_clear_preserves_observations_received_after_it_started(self):
        journal = self.journal
        journal.record("events", "received", sequence=1)
        await journal.flush()
        before_remove = asyncio.Event()
        allow_remove = asyncio.Event()

        async def execute(function, *args):
            if function is journal_api._remove:
                before_remove.set()
                await allow_remove.wait()
            return await asyncio.to_thread(function, *args)

        self.hass.async_add_executor_job = execute
        clear = asyncio.create_task(journal.clear())
        await before_remove.wait()
        journal.record("events", "received", sequence=2)
        allow_remove.set()
        await clear
        await journal.flush()
        self.assertEqual([row["sequence"] for row in await journal.read()], [2])
