"""Catalogue-backed device registry projections for one Horéveil entry."""

from collections import Counter, defaultdict
from unicodedata import normalize

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, PAIRING_RUNTIME, STATE_ENTRIES
from .diagnostic_journal import observe
from .schedule_runtime import schedule_changed, schedule_invalidate


def signal(entry_id):
    return f"{DOMAIN}.accepted.{entry_id}"


def device_key(*parts):
    return DOMAIN, ":".join(parts)


def label_key(label):
    return normalize("NFC", label).casefold()


def unique_labels(labels, reserved=()):
    """Keep plain names where possible, including when a literal resembles a qualifier."""
    counts = Counter(label_key(label) for label in labels.values())
    reserved = {label_key(label) for label in reserved}
    occupied = set(counts) | reserved
    result = {}
    for key, label in sorted(labels.items()):
        plain = label_key(label)
        if counts[plain] > 1 or plain in reserved:
            candidate = f"{label} · {key[-1][:8]}"
            if label_key(candidate) in occupied:
                identity = "/".join(key)
                candidate = f"{label} · {identity}"
                number = 2
                while label_key(candidate) in occupied:
                    candidate = f"{label} · {identity} · {number}"
                    number += 1
            label = candidate
            occupied.add(label_key(label))
        result[key] = label
    return result


def _devices(registry, entry_id):
    return [*dr.async_child_entries_for_config_entry(registry, entry_id),
            *dr.async_entries_for_config_entry(registry, entry_id)]


def _identity(device):
    for domain, value in device.identifiers:
        if domain == DOMAIN and value.startswith(("phone:", "category:")):
            parts = value.split(":")
            if len(parts) == (2 if parts[0] == "phone" else 3):
                return parts
    return None


def _disable(registry, device, name):
    if device.disabled and device.name == name:
        return
    update = (registry.async_update_child_device if isinstance(device, dr.ChildDeviceEntry)
              else registry.async_update_device)
    update(device.id, name=name, disabled_by=device.disabled_by or dr.DeviceEntryDisabler.INTEGRATION)


@callback
def retire_catalog_devices(hass, entry_id, stream):
    """Remove integration-owned labels even while the event platform is unloaded."""
    registry = dr.async_get(hass)
    name = "Indisponible" if hass.config.language == "fr" else "Unavailable"
    entry_ids = (entry_id,) if entry_id is not None else (entry.entry_id for entry in hass.config_entries.async_entries(DOMAIN))
    for target in entry_ids:
        for device in _devices(registry, target):
            identity = _identity(device)
            if identity is not None and identity[1] == stream:
                _disable(registry, device, name)


class CatalogDevices:
    def __init__(self, hass, entry, add, global_entity, category_factory):
        self.hass = hass
        self.entry = entry
        self._add = add
        self._global = global_entity
        self._category_factory = category_factory
        self._registry = dr.async_get(hass)
        self.catalogs = {}
        self.states = {}
        self._pairings = {}
        self._phones = {}
        self._applied = {}
        self._entities = {}
        self._reviving = set()
        self._closed = False
        self._unlisten = hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._device_updated)
        self._registry.async_get_or_create(
            config_entry_id=entry.entry_id, entry_type=dr.DeviceEntryType.SERVICE,
            identifiers={device_key("entry", entry.entry_id)}, name=f"Horéveil · {entry.title}",
        )

    def localized(self, fr, en):
        return fr if self.hass.config.language == "fr" else en

    def phone_alias(self, stream):
        return f"{self.localized('Téléphone', 'Phone')} {stream[:8]}"

    def _shared_phone_name(self, stream):
        if (state := self.states.get(stream)) is not None and state.phone_name is not None:
            return state.phone_name
        runtime = self.hass.data.get(PAIRING_RUNTIME)
        catalog = self.catalogs.get(stream)
        if runtime is not None and catalog is not None and catalog.share_names:
            label = runtime.catalog_phone_labels.get(self._pairings.get(stream))
            if isinstance(label, str) and label.strip() and label.isprintable() and len(label) <= 64:
                return label
        return self.phone_alias(stream)

    def phone_name(self, stream):
        device_id = self._phones.get(stream)
        device = self._registry.async_get(device_id) if device_id else None
        return (device.name_by_user if device else None) or self._shared_phone_name(stream)

    @callback
    def _device_updated(self, event):
        if (event.data.get("device_id") in self._phones.values()
                and "name_by_user" in event.data.get("changes", {})):
            self.refresh_names()

    @callback
    def refresh_names(self):
        """Qualify only identical category labels across this entry."""
        if self._closed:
            return
        streams = self.catalogs.keys() | self.states.keys()
        phones = unique_labels({(stream,): self.phone_name(stream) for stream in streams})
        categories = {(stream, identity): self.item_name("category", item)
                      for stream in streams for identity, item in self._categories(stream).items()}
        sources = defaultdict(set)
        for (stream, _), name in categories.items():
            sources[label_key(name)].add(stream)
        names = unique_labels({key: f"{name} · {phones[(key[0],)]}" if len(sources[label_key(name)]) > 1 else name
                               for key, name in categories.items()})
        for device in _devices(self._registry, self.entry.entry_id):
            identity = _identity(device)
            if identity is None or identity[1] not in streams:
                continue
            kind, stream, *category = identity
            if kind == "phone":
                name = self._shared_phone_name(stream) if device.name_by_user else phones[(stream,)]
                if device.name != name:
                    self._registry.async_update_device(device.id, name=name)
            elif (name := names.get((stream, category[0]))) is not None and device.name != name:
                self._registry.async_update_child_device(device.id, name=name)

    def item_name(self, kind, item):
        prefix = {"category": ("Catégorie", "Category"), "alarm": ("Réveil", "Alarm"), "mode": ("Mode", "Mode")}[kind]
        return item.label or f"{self.localized(*prefix)} {item.id[:8]}"

    def scope(self, device):
        if device_key("entry", self.entry.entry_id) in device.identifiers:
            return None, None
        identity = _identity(device)
        if identity is None:
            return None
        return (identity[1], None) if identity[0] == "phone" else (identity[1], identity[2])

    def _categories(self, stream):
        state = self.states.get(stream)
        catalog = self.catalogs.get(stream)
        categories = dict(state.categories) if state else {}
        if catalog is not None:
            for identity, item in catalog.categories.items():
                if item.label is not None or identity not in categories:
                    categories[identity] = item
        return categories

    @callback
    def update_states(self, stream, snapshot):
        previous = self.states.get(stream)
        if snapshot is not None and snapshot.scope:
            self.states[stream] = snapshot
            if (previous is not None and snapshot.phone_name == previous.phone_name
                    and {key: item.label for key, item in snapshot.categories.items()}
                    == {key: item.label for key, item in previous.categories.items()}):
                return
        else:
            self.states.pop(stream, None)
        self._refresh_devices(stream)

    def device(self, stream, category=None):
        if category is None:
            return self._registry.async_get_device_by_identifier(device_key("phone", stream), self.entry.entry_id)
        return self._registry.async_get_child_device_by_identifier(
            device_key("category", stream, category), self.entry.entry_id,
        )

    def prune(self, source=None):
        """Disable children first so an unavailable parent cannot leave a private name behind."""
        name = self.localized("Indisponible", "Unavailable")
        categories = {}
        for device in _devices(self._registry, self.entry.entry_id):
            identity = _identity(device)
            if identity is None:
                continue
            kind, stream, *category = identity
            if source is not None and stream != source:
                continue
            if stream not in categories:
                categories[stream] = self._categories(stream)
            if ((stream not in self.catalogs and stream not in self.states)
                    or (kind == "category" and category[0] not in categories[stream])):
                _disable(self._registry, device, name)

    @callback
    def update(self, stream, catalog, pairing_id=None):
        if catalog is not None and self._applied.get(stream) == (catalog.digest, catalog.generation):
            return
        had_catalog = stream in self.catalogs
        self._applied.pop(stream, None)
        current = catalog if catalog is not None and catalog.enabled else None
        if current is None:
            self.catalogs.pop(stream, None)
            self._pairings.pop(stream, None)
        else:
            self.catalogs[stream] = current
            if pairing_id is not None:
                self._pairings[stream] = pairing_id
        self._global.forget(stream)
        for (source, category), entity in self._entities.items():
            if source == stream:
                entity.forget(stream)
                entity.set_available(current is not None and category in current.categories)
        self._refresh_devices(stream)
        if catalog is not None:
            self._applied[stream] = catalog.digest, catalog.generation
        if current is not None or had_catalog:
            state = self.hass.data.get(STATE_ENTRIES, {}).get(self.entry.entry_id)
            if state is not None and stream in state.phones:
                async_dispatcher_send(self.hass, state.signal(stream))
        schedule_changed(self.hass, self.entry.entry_id)

    def _refresh_devices(self, stream):
        self.prune(stream)
        if stream in self.catalogs or stream in self.states:
            self._register(stream)
        else:
            self._phones.pop(stream, None)
        self.refresh_names()

    def _register(self, stream):
        parent = self._registry.async_get_or_create(
            config_entry_id=self.entry.entry_id, identifiers={device_key("phone", stream)}, name=self._shared_phone_name(stream),
        )
        self._phones[stream] = parent.id
        if parent.disabled_by is dr.DeviceEntryDisabler.INTEGRATION:
            parent = self._registry.async_update_device(parent.id, disabled_by=None)
        for category in self._categories(stream).values():
            identifiers = {device_key("category", stream, category.id)}
            device = self._registry.async_get_or_create_child(
                config_entry_id=self.entry.entry_id, parent_device_id=parent.id, identifiers=identifiers,
                name=self.item_name("category", category),
            )
            key = stream, category.id
            if device.disabled_by is dr.DeviceEntryDisabler.INTEGRATION and not parent.disabled:
                device = self._registry.async_update_child_device(device.id, disabled_by=None)
                if key in self._entities:
                    self._reviving.add(key)
            self._ensure_category(key, device)

    def _ensure_category(self, key, device):
        stream, category = key
        catalog = self.catalogs.get(stream)
        if self._closed or key in self._entities or catalog is None or category not in catalog.categories or device.disabled:
            return
        unique_id = f"{self.entry.entry_id}/category/{stream}/{category}"
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("event", DOMAIN, unique_id)
        if entity_id and (registered := registry.async_get(entity_id)) and registered.disabled:
            return
        entity = self._category_factory(unique_id, stream, category, device)
        self._entities[key] = entity

        @callback
        def removed():
            self._entities.pop(key, None)
            if key in self._reviving:
                self._reviving.discard(key)
                self.hass.loop.call_soon(self._retry_category, key, device.id)

        entity.async_on_remove(removed)
        self._add([entity])

    @callback
    def _retry_category(self, key, device_id):
        if (device := self._registry.async_get(device_id)) is not None:
            self._ensure_category(key, device)

    @callback
    def publish(self, event, delivery):
        schedule_invalidate(self.hass, self.entry.entry_id, event)
        published = bool(self._global.async_publish(event, delivery))
        category_published = False
        catalog = self.catalogs.get(event.stream_id)
        if catalog is not None and event.consent_generation == catalog.generation:
            category = event.attributes.get("category_id")
            if (entity := self._entities.get((event.stream_id, category))) is not None:
                category_published = bool(entity.async_publish(event, delivery))
        observe(self.hass, "events", "published" if published or category_published else "accepted_without_publication",
                entry=self.entry.entry_id, stream=event.stream_id, sequence=event.sequence,
                generation=event.consent_generation, kind=event.event_type, affected=published + category_published)
        async_dispatcher_send(self.hass, signal(self.entry.entry_id), event, delivery)

    def current_generation(self, event):
        applied = self._applied.get(event.stream_id)
        return applied is not None and applied[1] == event.consent_generation

    def close(self):
        self._closed = True
        self._unlisten()

    @callback
    def clear_presentation(self):
        self._global.clear_presentation()
        for entity in self._entities.values():
            entity.clear_presentation()

    @callback
    def invalidate(self):
        for stream in self._applied.keys() | self.catalogs.keys():
            self.update(stream, None)
