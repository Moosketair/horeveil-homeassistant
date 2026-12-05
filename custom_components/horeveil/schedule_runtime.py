"""Notify the optional automation scheduler from receiver lifecycle hooks."""

import asyncio
from pathlib import Path

from .const import DOMAIN
from .pairing import _BackupExcludedStore

SCHEDULERS = f"{DOMAIN}.advanced_schedulers"
READY = f"{DOMAIN}.advanced_ready"


def diagnostic_signal(entry_id):
    return f"{DOMAIN}.advanced_diagnostics.{entry_id}"


def schedule_store(hass, entry_id):
    return _BackupExcludedStore(hass, 1, f".cache/{DOMAIN}.advanced_{entry_id}", atomic_writes=True, private=True)


def schedule_changed(hass, entry_id):
    if (scheduler := hass.data.get(SCHEDULERS, {}).get(entry_id)) is not None:
        scheduler.changed()


def schedule_forget_targets(hass, entry_id, stream):
    if (scheduler := hass.data.get(SCHEDULERS, {}).get(entry_id)) is not None:
        scheduler.target_resets.add(stream)
        scheduler.changed()


def schedule_invalidate(hass, entry_id, fact):
    if fact.event_type in {"alarm_skipped", "alarm_snoozed"}:
        from .advanced_scheduler import scheduler_for

        scheduler_for(hass, entry_id).invalidate_occurrence(fact)


def forecast_is_current(hass, entry_id, stream, snapshot, row):
    if (scheduler := hass.data.get(SCHEDULERS, {}).get(entry_id)) is None:
        return True
    return scheduler.loaded and not scheduler.superseded(stream, snapshot, row)


def schedule_ready(hass, entry_id, ready):
    data = getattr(hass, "data", None)
    if data is None:
        return
    entries = data.setdefault(READY, set())
    if ready:
        entries.add(entry_id)
    else:
        entries.discard(entry_id)
    if (scheduler := data.get(SCHEDULERS, {}).get(entry_id)) is not None:
        scheduler.set_ready(ready)


async def async_restore_schedule(hass, entry_id):
    """Resume retention for stores left behind by detached automations."""
    data = hass.data.setdefault(SCHEDULERS, {})
    if entry_id not in data and await asyncio.to_thread(Path(schedule_store(hass, entry_id).path).is_file):
        from .advanced_scheduler import Scheduler

        if entry_id not in data:
            data[entry_id] = Scheduler(hass, entry_id)


async def async_remove_schedule(hass, entry_id):
    if (scheduler := hass.data.get(SCHEDULERS, {}).pop(entry_id, None)) is not None:
        await scheduler.async_close()
    await schedule_store(hass, entry_id).async_remove()
