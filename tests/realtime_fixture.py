"""Fictitious payload shared by the Python and isolated Core exercises."""

from datetime import timedelta
from uuid import uuid4


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def synthetic_event(installation_id, stream_id, sequence, occurred_at, /, **fields):
    alarm = str(uuid4())
    return {
        "event": "horeveil_event", "schema_version": 1, "installation_id": str(installation_id),
        "stream_id": stream_id, "sequence": sequence, "event_id": str(uuid4()), "event_type": "alarm_dismissed",
        "occurred_at": stamp(occurred_at), "action_origin": "user", "alarm_id": alarm,
        "occurrence_id": alarm + "/2026-11-30", "episode_id": str(uuid4()),
        "sound_started_at": stamp(occurred_at - timedelta(seconds=12)),
    } | fields
