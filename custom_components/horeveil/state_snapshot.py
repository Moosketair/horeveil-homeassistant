"""Validate complete, signed phone state projections."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
import json
import re
from unicodedata import category as unicode_category

from .catalog import positive_number
from .realtime import event_uuid

MAX_STATE_BODY = 1_048_576
RUNTIME_TTL = timedelta(minutes=5)
MAX_HORIZON = timedelta(days=90)
MAX_CIVIL_WINDOW = timedelta(days=91)
MAX_SOUND_LEAD = timedelta(days=1)
TARGET_RETENTION = timedelta(hours=48, seconds=1)
_TARGET_STATUSES = frozenset({"pending", "passed", "cancelled", "moved", "ineligible", "undetermined"})
SCOPES = frozenset({"configuration", "forecast", "runtime", "absences", "labels", "phone_name"})
KINDS = frozenset({"holiday", "rtt", "rest", "other"})
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _object(value, *fields):
    if not isinstance(value, dict) or value.keys() != set(fields):
        raise ValueError
    return value


def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _list(value, size):
    if not isinstance(value, list) or len(value) > size:
        raise ValueError
    return value


def _enum(value, options):
    if not isinstance(value, str) or value not in options:
        raise ValueError
    return value


def _date(value) -> datetime:
    if not isinstance(value, str) or not _STAMP.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value).astimezone(UTC)


def _boolean(value):
    if type(value) is not bool:
        raise ValueError
    return value


def _label(value, permitted, max_length=128):
    if value is None:
        return None
    if (not permitted or not isinstance(value, str) or not 1 <= len(value) <= max_length
            or value != value.strip()
            or any(unicode_category(char) in {"Cc", "Cs", "Zl", "Zp"} for char in value)):
        raise ValueError
    return value


def _section(value, scope, field):
    if value is not None and field not in scope:
        raise ValueError
    return value


@dataclass(frozen=True, slots=True)
class StateCategory:
    id: str
    label: str | None
    configuration: dict | None
    runtime: dict | None


@dataclass(frozen=True, slots=True)
class StateOccurrence:
    occurrence_id: str
    category_id: str | None
    name: str | None
    sound_start: datetime
    target_at: datetime

    @property
    def alarm_id(self) -> str:
        return self.occurrence_id.partition("/")[0]


@dataclass(frozen=True, slots=True)
class TargetReference:
    occurrence_id: str
    category_id: str | None
    target_at: datetime
    expires_at: datetime
    status: str

    @property
    def alarm_id(self) -> str:
        return self.occurrence_id.partition("/")[0]


@dataclass(frozen=True, slots=True)
class ForecastTargets:
    coverage: dict[str | None, datetime | None] | None
    references: dict[tuple[str, str | None, datetime], TargetReference]


@dataclass(frozen=True, slots=True)
class StateAbsence:
    id: str
    kind: str
    name: str | None
    category_ids: tuple[str, ...]
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class StateSnapshot:
    installation_id: str
    stream_id: str
    revision: int
    generation: int
    generated_at: datetime
    scope: frozenset[str]
    phone_name: str | None
    categories: dict[str, StateCategory]
    forecast_until: datetime | None
    occurrences: tuple[StateOccurrence, ...]
    nap: dict | None
    absences_until: datetime | None
    periods: tuple[StateAbsence, ...]
    digest: str
    forecast_end: datetime | None = None
    targets: ForecastTargets | None = None
    target_epoch: int | None = None  # Local continuity barrier from the durable receiver guard.


def forecast_catalog_source(snapshot, category):
    """Check that the forecast authorizes this catalogue item's category."""
    if snapshot.targets is not None:
        return category in (snapshot.targets.coverage or {})
    # V1 has no declaration of the uncategorized source.
    return category in snapshot.categories


def _category(row, scope, generated):
    _object(row, "id", "label", "configuration", "runtime")
    identity = event_uuid(row["id"])
    labels = "labels" in scope
    configuration = _section(row["configuration"], scope, "configuration")
    if configuration is not None:
        _object(configuration, "enabled", "mode_filtering", "mode_id", "mode_label")
        _boolean(configuration["enabled"])
        _boolean(configuration["mode_filtering"])
        if configuration["mode_id"] is not None:
            event_uuid(configuration["mode_id"])
        _label(configuration["mode_label"], labels and configuration["mode_id"] is not None)
    runtime = _section(row["runtime"], scope, "runtime")
    if runtime is not None:
        _object(runtime, "ringing", "snoozes")
        if runtime["ringing"] is not None:
            _boolean(runtime["ringing"])
        if runtime["snoozes"] is not None:
            deadlines = tuple(sorted(_date(value) for value in _list(runtime["snoozes"], 1024)))
            if len(set(deadlines)) != len(deadlines) or any(deadline <= generated for deadline in deadlines):
                raise ValueError
            runtime = runtime | {"snoozes": deadlines}
    return StateCategory(identity, _label(row["label"], labels), configuration, runtime)


def _occurrence_id(value):
    if not isinstance(value, str):
        raise ValueError
    identity, _, nominal = value.partition("/")
    event_uuid(identity)
    if not _DAY.fullmatch(nominal):
        raise ValueError
    date.fromisoformat(nominal)
    return value


def _source(value, category_ids):
    if value is None:
        return None
    identity = event_uuid(value)
    if identity not in category_ids:
        raise ValueError
    return identity


def _occurrence(row, category_ids, labels, generated, end):
    _object(row, "id", "category_id", "name", "sound_start", "target_at")
    identity = _occurrence_id(row["id"])
    category = _source(row["category_id"], category_ids)
    sound, target = _date(row["sound_start"]), _date(row["target_at"])
    if (not sound < end or target < max(sound, generated)
            or target - sound > MAX_SOUND_LEAD):
        raise ValueError
    return StateOccurrence(identity, category, _label(row["name"], labels), sound, target)


def _forecast_targets(data, scope, categories, generated, forecast_end, occurrences):
    _object(data, "coverage", "references")
    coverage = data["coverage"]
    sources = None
    if "forecast" in scope:
        sources = {}
        for row in _list(_object(coverage, "sources")["sources"], 1025):
            _object(row, "category_id", "complete_from")
            source = _source(row["category_id"], categories)
            lower = None if row["complete_from"] is None else _date(row["complete_from"])
            if source in sources or lower is not None and (
                forecast_end is None or not generated <= lower < forecast_end
            ):
                raise ValueError
            sources[source] = lower
    elif coverage is not None:
        raise ValueError
    rows = _list(data["references"], 2048)
    if rows and (forecast_end is None or sources is None):
        raise ValueError
    upcoming = {(row.occurrence_id, row.category_id, row.target_at) for row in occurrences}
    references = {}
    for row in rows:
        _object(row, "id", "category_id", "target_at", "expires_at", "status")
        identity = _occurrence_id(row["id"])
        source = _source(row["category_id"], categories)
        target, expires = _date(row["target_at"]), _date(row["expires_at"])
        status = _enum(row["status"], _TARGET_STATUSES)
        key = identity, source, target
        if (key in upcoming or key in references or source not in sources
                or expires - target != TARGET_RETENTION or expires <= generated
                or target - generated > MAX_SOUND_LEAD
                or status == "pending" and target <= generated
                or status == "passed" and target > generated):
            raise ValueError
        references[key] = TargetReference(*key, expires, status)
    if sources is not None and any(row.category_id not in sources for row in occurrences):
        raise ValueError
    return ForecastTargets(sources, references)


def _absence(row, category_ids, labels, generated):
    _object(row, "id", "kind", "name", "category_ids", "starts_at", "ends_at")
    selected = tuple(sorted(event_uuid(value) for value in _list(row["category_ids"], 1024)))
    starts, ends = _date(row["starts_at"]), _date(row["ends_at"])
    if (not selected or len(selected) != len(set(selected)) or not category_ids.issuperset(selected)
            or starts >= ends or ends <= generated):
        raise ValueError
    return StateAbsence(event_uuid(row["id"]), _enum(row["kind"], KINDS), _label(row["name"], labels, 1024),
                        selected, starts, ends)


def _window(payload, scope, name, key, limit, parse, generated, *, forecast=False):
    data = _section(payload[name], scope, name)
    if data is None:
        return None, None, ()
    if forecast:
        _object(data, "expires_at", key, "window_end_exclusive")
        window_end = _date(data["window_end_exclusive"])
    else:
        _object(data, "expires_at", key)
        window_end = generated + MAX_HORIZON
    expires = _date(data["expires_at"])
    if (not generated < expires <= min(window_end, generated + MAX_HORIZON)
            or forecast and window_end > generated + MAX_CIVIL_WINDOW):
        raise ValueError
    return expires, window_end, tuple(parse(row, window_end) for row in _list(data[key], limit))


def decode_state(body: bytes) -> StateSnapshot:
    """Use the same strict decoder at ingress and on disk restore."""
    if len(body) > MAX_STATE_BODY:
        raise ValueError
    try:
        payload = json.loads(body.decode("utf-8"), object_pairs_hook=_pairs)
        version = payload.get("schema_version") if isinstance(payload, dict) else None
        if type(version) is not int or version not in (1, 2):
            raise ValueError
        _object(payload, "event", "schema_version", "installation_id", "stream_id", "revision",
                          "consent_generation", "generated_at", "scope", "phone_name", "categories",
                          "forecast", "nap", "absences", *(("forecast_targets",) if version == 2 else ()))
        if (payload["event"] != "horeveil_state" or not positive_number(payload["revision"])
                or not positive_number(payload["consent_generation"])):
            raise ValueError
        generated = _date(payload["generated_at"])
        scope_list = _list(payload["scope"], len(SCOPES))
        scope = frozenset(_enum(value, SCOPES) for value in scope_list)
        if len(scope) != len(scope_list):
            raise ValueError
        rows = _list(payload["categories"], 1024)
        categories = {row.id: row for row in (_category(row, scope, generated) for row in rows)}
        if (len(categories) != len(rows)
                or categories and scope.isdisjoint({"configuration", "runtime", "forecast", "absences"})):
            raise ValueError
        ids = set(categories)
        labels = "labels" in scope
        forecast_until, forecast_end, occurrences = _window(
            payload, scope, "forecast", "occurrences", 20_000,
            lambda row, end: _occurrence(row, ids, labels, generated, end), generated, forecast=True,
        )
        targets = (_forecast_targets(payload["forecast_targets"], scope, ids, generated, forecast_end, occurrences)
                   if version == 2 else None)
        absences_until, _, periods = _window(payload, scope, "absences", "periods", 1024,
                                            lambda row, _: _absence(row, ids, labels, generated), generated)
        if (len({item.occurrence_id for item in occurrences}) != len(occurrences)
                or len({item.id for item in periods}) != len(periods)):
            raise ValueError
        nap = _section(payload["nap"], scope, "runtime")
        if nap is not None:
            _object(nap, "phase", "ends_at")
            phase = _enum(nap["phase"], {"idle", "countdown", "ringing"})
            if phase == "idle":
                if nap["ends_at"] is not None:
                    raise ValueError
            else:
                ends = _date(nap["ends_at"])
                if ends <= generated:
                    raise ValueError
                nap = nap | {"ends_at": ends}
        return StateSnapshot(
            event_uuid(payload["installation_id"]), event_uuid(payload["stream_id"]),
            payload["revision"], payload["consent_generation"], generated, scope,
            _label(payload["phone_name"], "phone_name" in scope, 1024), categories, forecast_until,
            tuple(sorted(occurrences, key=lambda row: (row.sound_start, row.occurrence_id))),
            nap, absences_until, tuple(sorted(periods, key=lambda row: (row.starts_at, row.id))),
            sha256(body).hexdigest(), forecast_end, targets,
        )
    except (ValueError, RecursionError, OverflowError):
        raise ValueError("Invalid state projection") from None
