"""Receive Horéveil snapshots over a local Home Assistant webhook."""

import logging

import probatio

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError

from .const import (
    CALENDAR_RECEIVERS, CATALOG_ENTRIES, DOMAIN, EVENT_RECEIVERS, PAIRING_RUNTIME, RELAY_TOKEN, STATE_ENTRIES, WEBHOOK_ID,
)
from .diagnostic_setup import setup_diagnostics
from .receiver import SnapshotReceiver, calendar_store
from .pairing import PairingError
from .schedule_runtime import async_remove_schedule, async_restore_schedule, schedule_ready
from .state_entities import StateProjection

type HoreveilConfigEntry = ConfigEntry[SnapshotReceiver]

_LOGGER = logging.getLogger(__name__)

PLATFORMS = (Platform.CALENDAR, Platform.EVENT, Platform.SENSOR, Platform.BINARY_SENSOR)
CONFIG_SCHEMA = probatio.Schema({probatio.Optional(DOMAIN): probatio.Any(None, dict)}, extra=probatio.ALLOW_EXTRA)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up optional pairing access separately from the receiver entries."""
    setup_diagnostics(hass)
    if "frontend" in getattr(getattr(hass, "config", None), "components", ()):
        from .lovelace import async_register_cards

        await async_register_cards(hass)
    options = config.get(DOMAIN)
    if isinstance(options, dict) and "companion_probe" in options:
        _LOGGER.warning(
            "Horéveil: remove the obsolete horeveil.companion_probe key from configuration.yaml. "
            "The existing integration and signed association remain available"
        )
    if isinstance(options, dict) and {"local_pairing_test_client_sha256", "direct_pairing", "native_pairing"} & options.keys():
        from .pairing_ha import async_setup_local_pairing

        await async_setup_local_pairing(
            hass, options.get("local_pairing_test_client_sha256"), options.get("direct_pairing"),
            native_options=options.get("native_pairing"),
        )
    elif "frontend" in getattr(getattr(hass, "config", None), "components", ()):
        from .pairing_ha import async_setup_local_pairing

        await async_setup_local_pairing(hass, None, universal=True)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HoreveilConfigEntry) -> bool:
    """Restore the receiver before accepting requests."""
    try:
        receiver = SnapshotReceiver(
            hass, calendar_store(hass, entry.entry_id), entry.data[RELAY_TOKEN], entry.entry_id
        )
        await receiver.async_restore()
        data = getattr(hass, "data", None)
        if receiver.direct_source is not None:
            runtime = data.get(PAIRING_RUNTIME) if data is not None else None
            if runtime is None or not runtime.universal:
                raise ConfigEntryError("Unable to verify the Horéveil calendar source")
            await runtime.registry.async_prepare_calendar_receiver(
                receiver.direct_source, lambda source: receiver.async_select_source(None, forget=source)
            )
        webhook.async_register(
            hass, DOMAIN, "Horéveil", entry.data[WEBHOOK_ID], receiver.async_handle,
            local_only=True, allowed_methods=("POST",),
        )
    except Exception:
        raise ConfigEntryError("Unable to initialize the Horéveil receiver") from None
    entry.runtime_data = receiver
    if data is not None:
        data.setdefault(CALENDAR_RECEIVERS, {})[entry.entry_id] = receiver
    try:
        runtime = (data or {}).get(PAIRING_RUNTIME)
        events = getattr(runtime, "events", None)
        if events is not None:
            data.setdefault(STATE_ENTRIES, {})[entry.entry_id] = StateProjection(hass, entry.entry_id)
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        if events is not None:
            try:
                await runtime.registry.async_restore_event_catalogs(
                    lambda active: events.states.async_restore(entry.entry_id, active),
                )
            except (HomeAssistantError, OSError, PairingError):
                pass
        if (projection := (data or {}).get(CATALOG_ENTRIES, {}).get(entry.entry_id)) is not None:
            projection.prune()
            await async_restore_schedule(hass, entry.entry_id)
    except BaseException:
        if data is not None:
            data[CALENDAR_RECEIVERS].pop(entry.entry_id, None)
            _close_states(data, entry.entry_id)
            _close_catalog(data, entry.entry_id)
        webhook.async_unregister(hass, entry.data[WEBHOOK_ID])
        await receiver.async_close()
        raise
    schedule_ready(hass, entry.entry_id, True)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HoreveilConfigEntry) -> bool:
    """Stop accepting requests on the entry."""
    data = getattr(hass, "data", {})
    schedule_ready(hass, entry.entry_id, False)
    receivers = data.get(EVENT_RECEIVERS, {})
    publish = receivers.pop(entry.entry_id, None)
    unloaded = False
    try:
        if (projection := data.get(CATALOG_ENTRIES, {}).get(entry.entry_id)) is not None:
            projection.clear_presentation()
        unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    finally:
        if not unloaded and publish is not None:
            receivers[entry.entry_id] = publish
        if not unloaded:
            schedule_ready(hass, entry.entry_id, True)
    if not unloaded:
        return False
    webhook.async_unregister(hass, entry.data[WEBHOOK_ID])
    await entry.runtime_data.async_close()
    data.get(CALENDAR_RECEIVERS, {}).pop(entry.entry_id, None)
    _close_states(data, entry.entry_id)
    _close_catalog(data, entry.entry_id)
    return True


def _close_catalog(data, entry_id):
    if (projection := data.get(CATALOG_ENTRIES, {}).pop(entry_id, None)) is not None:
        projection.close()
        data.get(EVENT_RECEIVERS, {}).pop(entry_id, None)


def _close_states(data, entry_id):
    if (projection := data.get(STATE_ENTRIES, {}).pop(entry_id, None)) is not None:
        projection.close()


async def async_remove_entry(hass: HomeAssistant, entry: HoreveilConfigEntry) -> None:
    """Remove private snapshot storage along with the receiver entry."""
    await calendar_store(hass, entry.entry_id).async_remove()
    if (runtime := getattr(hass, "data", {}).get(PAIRING_RUNTIME)) is not None and runtime.universal:
        await runtime.async_remove_event_destination(entry.entry_id)
    if getattr(hass, "data", None) is not None:
        await async_remove_schedule(hass, entry.entry_id)
