"""Strict signed catalogue contract and negotiated event context."""

from dataclasses import dataclass
from hashlib import sha256
import json

from .realtime import ALARM_TYPES, MAX_SEQUENCE, RealtimeEvent, event_uuid

MAX_CATALOG_BODY = 256 * 1024
MAX_CATALOG_ITEMS = 1024
FAMILIES = frozenset({"ringing", "alarm_actions", "naps", "mode_changes"})
_FIELDS = {
    "event", "schema_version", "installation_id", "stream_id", "revision", "consent_generation",
    "catalog_enabled", "share_names", "share_modes", "families", "categories", "alarms", "modes",
}
_LABEL_FIELDS = {"alarm_label", "category_label", "mode_label"}
_MODE_FIELDS = {"mode_id", "previous_mode_id", "active_mode_id", "mode_label"}


def positive_number(value):
    return type(value) is int and 1 <= value <= MAX_SEQUENCE


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class CatalogItem:
    id: str
    label: str | None
    category_id: str | None = None
    assigned_mode_id: str | None = None


@dataclass(frozen=True, slots=True)
class Catalog:
    installation_id: str
    stream_id: str
    revision: int
    generation: int
    enabled: bool
    share_names: bool
    share_modes: bool
    families: frozenset[str]
    categories: dict[str, CatalogItem]
    alarms: dict[str, CatalogItem]
    modes: dict[str, CatalogItem]
    digest: str

    def checkpoint(self):
        scope = _hash([
            self.enabled, self.share_names, self.share_modes, sorted(self.families), sorted(self.categories),
            [(key, item.category_id) for key, item in sorted(self.alarms.items())],
            [(key, item.category_id) for key, item in sorted(self.modes.items())],
        ])
        return {"revision": self.revision, "generation": self.generation, "digest": self.digest, "scope": scope}

    def authorizes(self, event: RealtimeEvent) -> bool:
        kind = event.event_type
        family = ("naps" if kind.startswith("nap_") else "mode_changes" if kind == "mode_changed" else
                  "alarm_actions" if kind in {"alarm_reminder", "alarm_skipped"} else "ringing")
        data = event.attributes
        if (family not in self.families or (not self.share_names and _LABEL_FIELDS & data.keys())
                or (not self.share_modes and _MODE_FIELDS & data.keys())):
            return False
        if not self.enabled:
            # With presentation off the old global fact has no remote catalogue to validate against.
            return "active_mode_id" not in data
        category = data.get("category_id")
        if category is not None and category not in self.categories:
            return False
        if kind in ALARM_TYPES:
            alarm = self.alarms.get(data["alarm_id"])
            if alarm is None or alarm.category_id != category:
                return False
        for field in _MODE_FIELDS - {"mode_label", "previous_mode_id"}:
            if field in data:
                mode = self.modes.get(data[field])
                if mode is None or mode.category_id != category:
                    return False
        if "previous_mode_id" in data:
            previous = self.modes.get(data["previous_mode_id"])
            if previous is None or previous.category_id != category:
                return False
        return True

    def presentation(self, data):
        """Use current authorized labels for negotiated facts without changing their context IDs."""
        if not self.enabled:
            return data
        result = {key: value for key, value in data.items() if key not in _LABEL_FIELDS}
        for field, items in (("alarm", self.alarms), ("category", self.categories), ("mode", self.modes)):
            if (item := items.get(data.get(f"{field}_id"))) and item.label is not None:
                result[f"{field}_label"] = item.label
        return result


def _items(rows, required, optional, names):
    items: dict[str, CatalogItem] = {}
    for row in rows:
        if not isinstance(row, dict) or not required <= row.keys() <= required | optional:
            raise ValueError("Invalid catalogue row")
        identity = event_uuid(row["id"])
        if identity in items:
            raise ValueError("Duplicate catalogue identity")
        label = row.get("label")
        if "label" in row and (not names or not isinstance(label, str) or not label.strip()
                               or not label.isprintable() or len(label.encode("utf-8")) > 128):
            raise ValueError("Invalid catalogue label")
        category = event_uuid(row["category_id"]) if "category_id" in row else None
        mode = event_uuid(row["assigned_mode_id"]) if "assigned_mode_id" in row else None
        items[identity] = CatalogItem(identity, label, category, mode)
    return items


def parse_catalog(payload, body: bytes) -> Catalog:
    if (not isinstance(payload, dict) or payload.keys() != _FIELDS or payload["event"] != "horeveil_catalog"
            or type(payload["schema_version"]) is not int or payload["schema_version"] != 1
            or not positive_number(payload["revision"]) or not positive_number(payload["consent_generation"])
            or len(body) > MAX_CATALOG_BODY):
        raise ValueError("Invalid catalogue envelope")
    enabled, names, share_modes = (payload[field] for field in ("catalog_enabled", "share_names", "share_modes"))
    if any(type(flag) is not bool for flag in (enabled, names, share_modes)):
        raise ValueError("Invalid catalogue flags")
    families = payload["families"]
    if (not isinstance(families, list) or len(families) > len(FAMILIES)
            or any(not isinstance(value, str) or value not in FAMILIES for value in families)
            or len(set(families)) != len(families)):
        raise ValueError("Invalid catalogue families")
    groups = [payload[field] for field in ("categories", "alarms", "modes")]
    if (any(not isinstance(rows, list) for rows in groups)
            or sum(map(len, groups)) > MAX_CATALOG_ITEMS or (not enabled and any(groups))):
        raise ValueError("Invalid catalogue size or activation")
    categories = _items(groups[0], {"id"}, {"label"}, names)
    alarms = _items(groups[1], {"id"}, {"label", "category_id", "assigned_mode_id"}, names)
    modes = _items(groups[2], {"id", "category_id"}, {"label"}, names)
    if len(categories.keys() | alarms.keys() | modes.keys()) != sum(map(len, groups)):
        raise ValueError("Duplicate catalogue identity")
    if (not share_modes and modes) or any(item.category_id not in categories for item in modes.values()):
        raise ValueError("Invalid catalogue modes")
    for item in alarms.values():
        if item.category_id is not None and item.category_id not in categories:
            raise ValueError("Invalid catalogue category")
        if item.assigned_mode_id is not None:
            mode = modes.get(item.assigned_mode_id)
            if mode is None or mode.category_id != item.category_id:
                raise ValueError("Invalid catalogue mode assignment")
    return Catalog(
        event_uuid(payload["installation_id"]), event_uuid(payload["stream_id"]), payload["revision"],
        payload["consent_generation"], enabled, names, share_modes, frozenset(families), categories, alarms, modes,
        sha256(body).hexdigest(),
    )
