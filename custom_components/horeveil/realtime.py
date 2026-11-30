"""Validation and freshness rules for horeveil_event v1."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import re
from uuid import UUID

EVENT_TYPES = (
    "alarm_started", "alarm_progressive_started", "alarm_dismissed", "alarm_snoozed",
    "alarm_reminder", "alarm_skipped", "nap_started", "nap_finished", "nap_cancelled", "mode_changed",
)
ALARM_TYPES = tuple(kind for kind in EVENT_TYPES if kind.startswith("alarm_"))
MAX_SEQUENCE = 2**63 - 1
MAX_EVENT_BODY = 4096
NORMAL_AGE = timedelta(seconds=30)
MAX_AGE = timedelta(seconds=120)
FUTURE_TOLERANCE = timedelta(seconds=5)

_ENVELOPE = {"event", "schema_version", "installation_id", "stream_id", "sequence", "event_id", "event_type"}
_COMMON = {"occurred_at", "action_origin"}
_ALARM = {"alarm_id", "occurrence_id"}
_CATEGORY = {"category_id", "category_label", "mode_id", "mode_label"}
_ALARM_OPTIONAL = _CATEGORY | {"alarm_label", "target_at"}
_EPISODE = {"episode_id", "sound_started_at"}
_NAP = {"nap_id", "segment_id"}
_RULES = {
    "alarm_started": (_ALARM | _EPISODE, _ALARM_OPTIONAL, {"automatic"}),
    "alarm_progressive_started": (_ALARM | _EPISODE, _ALARM_OPTIONAL, {"automatic"}),
    "alarm_dismissed": (_ALARM | _EPISODE, _ALARM_OPTIONAL, {"user"}),
    "alarm_snoozed": (_ALARM | {"episode_id", "snooze_seconds", "next_at"}, _ALARM_OPTIONAL | {"sound_started_at"}, {"user"}),
    "alarm_reminder": (_ALARM | {"reminder_id", "sound_start"}, _ALARM_OPTIONAL, {"automatic"}),
    "alarm_skipped": (_ALARM, _ALARM_OPTIONAL, {"user"}),
    "nap_started": (_NAP, set(), {"user"}),
    "nap_finished": (_NAP, set(), {"automatic"}),
    "nap_cancelled": (_NAP, set(), {"user"}),
    "mode_changed": ({"category_id"}, _CATEGORY | {"previous_mode_id"}, {"user", "automatic"}),
}
_UUID_FIELDS = {
    "installation_id", "stream_id", "event_id", "alarm_id", "episode_id", "reminder_id", "nap_id",
    "segment_id", "category_id", "mode_id", "previous_mode_id",
}
_TIMES = {"occurred_at", "target_at", "sound_started_at", "next_at", "sound_start"}
_LABEL_LINKS = {"category_label": "category_id", "mode_label": "mode_id", "alarm_label": "alarm_id"}
_UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")


def event_uuid(value: object) -> str:
    """Validate one non-nil, canonical UUID."""
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("Invalid event identity")
    parsed = UUID(value)
    if not parsed.int or str(parsed) != value:
        raise ValueError("Invalid event identity")
    return value


@dataclass(frozen=True, slots=True)
class RealtimeEvent:
    """An immutable-by-convention validated transition and its wire identities."""

    installation_id: str
    stream_id: str
    event_id: str
    sequence: int
    event_type: str
    occurred_at: datetime
    deadline: datetime | None
    audio_start_episode: str | None
    fingerprint: str
    attributes: dict[str, str | int]
    consent_generation: int | None = None

    def delivery(self, arrived: datetime, now: datetime, allow_late: bool) -> str:
        """Classify against the original arrival and the current time."""
        lead = self.occurred_at - arrived
        if lead > FUTURE_TOLERANCE:
            return "future_event"
        age = now - min(arrived, self.occurred_at)
        if age > MAX_AGE or (self.deadline is not None and self.deadline - now <= max(lead, timedelta(0))):
            return "expired"
        if age > NORMAL_AGE:
            return "late" if allow_late else "late_disabled"
        return "normal"


def parse_event(payload: dict, *, allow_catalog: bool = False) -> RealtimeEvent:
    """Validate the exact shape and normalize timestamps for fact comparison."""
    kind = payload.get("event_type")
    if (payload.get("event") != "horeveil_event" or type(payload.get("schema_version")) is not int
            or payload["schema_version"] != 1 or not isinstance(kind, str) or kind not in _RULES):
        raise ValueError("Invalid event contract")
    required, optional, origins = _RULES[kind]
    required = required | _ENVELOPE | _COMMON
    generation = payload.get("consent_generation")
    if allow_catalog and "consent_generation" in payload:
        if type(generation) is not int or not 1 <= generation <= MAX_SEQUENCE:
            raise ValueError("Invalid event consent generation")
        required |= {"consent_generation"}
        if kind in ALARM_TYPES:
            optional |= {"active_mode_id"}
    if not required <= payload.keys() <= required | optional:
        raise ValueError("Invalid event fields")
    sequence = payload["sequence"]
    origin = payload["action_origin"]
    if (type(sequence) is not int or not 1 <= sequence <= MAX_SEQUENCE
            or not isinstance(origin, str) or origin not in origins):
        raise ValueError("Invalid event sequence or origin")
    for field in _UUID_FIELDS & payload.keys():
        event_uuid(payload[field])
    if "active_mode_id" in payload:
        event_uuid(payload["active_mode_id"])
        if "category_id" not in payload:
            raise ValueError("Active mode requires a category")
    if "occurrence_id" in payload:
        occurrence = payload["occurrence_id"]
        prefix = payload["alarm_id"] + "/"
        if not isinstance(occurrence, str) or not occurrence.startswith(prefix):
            raise ValueError("Invalid occurrence identity")
        nominal = occurrence[len(prefix):]
        if date.fromisoformat(nominal).isoformat() != nominal:
            raise ValueError("Invalid occurrence date")
    for field, identity in _LABEL_LINKS.items():
        if field in payload:
            label = payload[field]
            if (identity not in payload or not isinstance(label, str) or not label.strip()
                    or not label.isprintable() or len(label.encode("utf-8")) > 128):
                raise ValueError("Invalid event label")
    if "mode_id" in payload and "category_id" not in payload:
        raise ValueError("Mode requires a category")
    if ("previous_mode_id" in payload and payload["previous_mode_id"] == payload.get("mode_id")):
        raise ValueError("Identical modes")
    if "snooze_seconds" in payload:
        duration = payload["snooze_seconds"]
        if type(duration) is not int or not 1 <= duration <= 86400:
            raise ValueError("Invalid snooze duration")

    canonical = payload.copy()
    times = {}
    for field in _TIMES & payload.keys():
        value = payload[field]
        if not isinstance(value, str) or not _UTC_TIME.fullmatch(value):
            raise ValueError("Invalid event timestamp")
        times[field] = datetime.fromisoformat(value)
        canonical[field] = times[field].isoformat().replace("+00:00", "Z")
    occurred = times["occurred_at"]
    deadline = times.get("next_at", times.get("sound_start"))
    if ((deadline is not None and deadline <= occurred)
            or times.get("sound_started_at", occurred) > occurred):
        raise ValueError("Inconsistent event timing")

    fingerprint = sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=True).encode("ascii")).hexdigest()
    attributes = {key: value for key, value in canonical.items() if key not in _ENVELOPE and key != "consent_generation"}
    attributes.update(installation_id=payload["installation_id"], event_id=payload["event_id"])
    audio_start_episode = payload["episode_id"] if kind in {"alarm_started", "alarm_progressive_started"} else None
    return RealtimeEvent(
        payload["installation_id"], payload["stream_id"], payload["event_id"], sequence, kind,
        occurred, deadline, audio_start_episode, fingerprint, attributes, generation,
    )
