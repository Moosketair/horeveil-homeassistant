"""Use Core's administrator-only integration diagnostics download."""

import re

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import PAIRING_RUNTIME, STATE_ENTRIES
from .diagnostic_journal import JOURNAL, export_rows, scope_key, timestamp
from .pairing import PairingError
from .pairing_signed import ACCESS_VALUES, STATUS_FEATURES
from .schedule_runtime import SCHEDULERS

_ACCEPTED = {"active", "accepted", "accepted_late", "restored", "duplicate"}
_ERRORS = {"schedule_error", "accepted_without_publication", "discarded_unavailable"}
_APP_VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}")


def _when(value):
    return value.isoformat() if value is not None else None


def _summary(rows):
    answer = {}
    for row in rows:
        code = row["code"]
        at = timestamp(row["at"])
        if "status" in row:
            answer["last_attempt_observed"] = at
            if code in _ACCEPTED:
                answer["last_success_observed"] = at
        if row.get("status", 0) >= 400 or code in _ERRORS:
            answer["last_error_observed"] = {"at": at, "flow": row["flow"], "code": code}
        elif code == "received":
            answer["last_attempt_observed"] = at
        if row["flow"] == "events" and code == "received":
            answer["last_event_received"] = {"at": at, "kind": row.get("kind"), "sequence": row.get("sequence")}
        if row["flow"] == "events" and code == "published":
            answer["last_event_published"] = {"at": at, "kind": row.get("kind"), "sequence": row.get("sequence")}
        if code in {"accepted", "restored", "duplicate"} and row["flow"] in {"states", "catalog", "calendar"}:
            projections = answer.setdefault("acknowledgements_produced", {})
            projections[row["flow"]] = {"at": at, "result": code, "revision": row.get("revision"),
                                        "generation": row.get("generation"), "schema": row.get("schema")}
        if code == "active" and "capabilities" in row and "access" in row:
            mask = row["capabilities"]
            answer["advertised_on_last_signed_status"] = {
                "at": at, "profile": "signed-v1",
                "capabilities": [header for index, header in enumerate(STATUS_FEATURES) if mask & (1 << index)],
                "event_access": ACCESS_VALUES[row["access"] & 3],
                "state_access": ACCESS_VALUES[(row["access"] >> 2) & 3],
            }
    return answer


async def async_get_config_entry_diagnostics(hass, config_entry):
    """Report one entry, plus explicitly instance-scoped unattributed errors."""
    entry_id = config_entry.entry_id
    entry_scope = scope_key("entry", entry_id)
    receiver = config_entry.runtime_data
    projection = hass.data.get(STATE_ENTRIES, {}).get(entry_id)
    scheduler = hass.data.get(SCHEDULERS, {}).get(entry_id)
    runtime = hass.data.get(PAIRING_RUNTIME)
    journal = hass.data.get(JOURNAL)
    rows = await journal.read() if journal is not None else ()
    selected = None if receiver.source_selection_uncertain else receiver.direct_source
    devices = {}
    metadata = {}
    if runtime is not None and runtime.universal:
        routes = runtime.events.diagnostic_routes
        try:
            active = await runtime.registry.async_list_active(signed_only=True)
        except (PairingError, HomeAssistantError, OSError):
            active = ()
        devices = {phone: routes[str(phone)][1] if routes.get(str(phone), (None,))[0] == entry_id else None
                   for phone in active if phone == selected or routes.get(str(phone), (None,))[0] == entry_id}
        metadata = await runtime.phone_metadata.async_read(devices)

    active_scopes = {scope_key("phone", phone) for phone in devices}
    entry_rows = [row for row in rows if row.get("entry") == entry_scope
                  or (row.get("entry") is None and row.get("phone") in active_scopes)]
    stream_phones = {row["stream"]: row["phone"] for row in entry_rows if "stream" in row and "phone" in row}
    stream_phones.update({scope_key("stream", stream): scope_key("phone", phone)
                          for phone, stream in devices.items() if stream is not None})
    entry_rows = [row | {"phone": stream_phones[row["stream"]]}
                  if "phone" not in row and row.get("stream") in stream_phones else row for row in entry_rows]
    journal_rows, aliases, flow_counts = export_rows(entry_rows)
    transport_errors, _, _ = export_rows(row for row in rows if not {"entry", "phone", "stream"} & row.keys())
    phones = {}
    for phone, stream in sorted(devices.items()):
        scope = scope_key("phone", phone)
        summary = _summary(row for row in entry_rows if row.get("phone") == scope)
        alias = aliases.setdefault(scope, f"source-{len(aliases) + 1}")
        version = metadata.get(str(phone), {}).get("app_version")
        summary["last_reported_app_version"] = version if version and _APP_VERSION.fullmatch(version) else None
        summary["has_global_calendar_route"] = phone == selected
        summary["has_event_route"] = stream is not None
        state = projection.phones.get(stream) if projection is not None else None
        summary["state_forecast"] = {"validity": "unknown", "confirmed_at": None, "valid_until": None}
        if state is not None:
            snapshot = state.snapshot
            summary["state_forecast"] = {
                "validity": state.diagnostic_validity(dt_util.utcnow()), "confirmed_at": _when(state.received),
                "valid_until": _when(snapshot.forecast_until),
                "observed_schema": 2 if snapshot.targets is not None else 1,
                "revision": snapshot.revision, "generation": snapshot.generation,
            }
        elif projection is not None and (withdrawal := projection.withdrawals.get(stream)) is not None:
            received, revision, generation, v2 = withdrawal
            summary["state_forecast"] = {
                "validity": "not_shared", "confirmed_at": _when(received), "valid_until": None,
                "observed_schema": 2 if v2 else 1, "revision": revision, "generation": generation,
            }
        phones[alias] = summary

    return {
        "format": 1,
        "calendar": {"source": "unknown" if receiver.source_selection_uncertain else "signed" if selected else "webhook",
                     "validity": receiver.freshness, "confirmed_at": _when(receiver.received_at),
                     "valid_until": _when(receiver.forecast_until)},
        "advanced_pending": _pending(scheduler),
        "entry_observations": _summary(row for row in entry_rows if "phone" not in row and "stream" not in row),
        "phones": phones,
        "journal": {"storage": "unavailable" if journal is None or journal.unavailable else "available",
                    "rows_by_flow": flow_counts, "observations": journal_rows},
        "unattributed_instance_observations": transport_errors,
    }


def _pending(scheduler):
    if scheduler is None:
        return 0
    return scheduler.pending_count if scheduler.loaded else None
