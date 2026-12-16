"""Read-only Lovelace view of one validated, immutable phone revision."""

from functools import cached_property

from .state_snapshot import forecast_catalog_source


def _active_mode_name(config):
    if config and config["enabled"] and config["mode_filtering"] and config["mode_id"]:
        return config["mode_label"]
    return None


class CardForecast:
    def __init__(self, snapshot, received):
        self.snapshot = snapshot
        self.received = received
        self._catalog = None
        self._joined = None

    def with_catalog(self, catalog):
        """Join separately authorized metadata only for the current installation and revision."""
        snapshot = self.snapshot
        if catalog is None or not catalog.enabled or (
            catalog.stream_id != snapshot.stream_id or catalog.installation_id != snapshot.installation_id
        ):
            self._catalog = self._joined = None
            return self.attributes
        if catalog is not self._catalog:
            names = catalog.share_names and "labels" in snapshot.scope
            alarms = [
                {"id": item.id, "category_id": item.category_id, "name": item.label if names else None}
                for item in catalog.alarms.values() if forecast_catalog_source(snapshot, item.category_id)
            ]
            self._joined = self.attributes | {"alarms": alarms}
            self._catalog = catalog
        return self._joined

    @cached_property
    def attributes(self):
        snapshot = self.snapshot
        sources = snapshot.targets.coverage if snapshot.targets else None
        return {
            "horeveil_card_schema": 1,
            "alarms": None,
            "phone_name": snapshot.phone_name,
            "received_at": self.received.isoformat(),
            "generated_at": snapshot.generated_at.isoformat(),
            "forecast_until": snapshot.forecast_until.isoformat(),
            "forecast_end": snapshot.forecast_end.isoformat(),
            "categories": [
                {"id": item.id, "label": item.label,
                 "mode_name": _active_mode_name(item.configuration)}
                for item in snapshot.categories.values()
            ],
            "coverage": None if sources is None else [
                {"category_id": category, "complete_from": lower.isoformat() if lower else None}
                for category, lower in sources.items()
            ],
            "occurrences": [
                {"id": item.occurrence_id, "alarm_id": item.alarm_id, "category_id": item.category_id,
                 "name": item.name, "target_at": item.target_at.isoformat(), "sound_start": item.sound_start.isoformat()}
                for item in snapshot.occurrences
            ],
        }
