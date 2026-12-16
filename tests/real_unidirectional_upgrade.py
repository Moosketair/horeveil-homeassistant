"""Exercise an in-place upgrade and rollback on an isolated real Core profile."""

from argparse import ArgumentParser
import asyncio
from base64 import b64decode, b64encode
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
import logging
from pathlib import Path
from shutil import copytree
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from cryptography.hazmat.primitives import serialization
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry, entity_registry

from qualify_native_transport import signed_phone
from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _pair, _ROOT, _token
from real_realtime import core as realtime_core, write_config
from real_storage_recovery import admin_socket, create_entry, enroll
from realtime_fixture import synthetic_event


ALPHA = "717a8a4fb6d615e63375fa80e793f54dc0befbb7"
BETA = "1d0965aeede8ca4c7307e71c322cf32f446e8eec"
COMPONENT = Path("custom_components") / _DOMAIN
SERVICES = ("companion_probe", "companion_probe_result")
ROUTES = {"companion-probe-fetch", "companion-probe-ack"}


@asynccontextmanager
async def core(profile, origin):
    logger = logging.getLogger("custom_components.horeveil")
    with patch.object(logger, "warning", wraps=logger.warning) as warning:
        async with realtime_core(profile, origin, service_descriptions=False) as hass:
            yield hass, warning


def identities(hass, entry):
    entities = entity_registry.async_entries_for_config_entry(entity_registry.async_get(hass), entry.entry_id)
    devices = device_registry.async_entries_for_config_entry(device_registry.async_get(hass), entry.entry_id)
    assert entities and devices
    return {
        "entry": entry.entry_id,
        "entry_data": sha256(json.dumps(dict(entry.data), sort_keys=True).encode()).hexdigest(),
        "entities": sorted([item.entity_id, item.unique_id] for item in entities),
        "devices": sorted(item.id for item in devices),
    }


async def legacy_calendar(client, origin, entry, body, revision):
    await check_request(
        client, "POST", f"{origin}/api/webhook/{entry.data['webhook_id']}", 200,
        headers={"X-Horeveil-Token": entry.data["relay_token"]},
        json=body | {"revision": revision},
    )
    assert entry.runtime_data.current.revision == revision
    assert entry.runtime_data.direct_source is None


def catalog_snapshot(installation, stream, category, alarm):
    return {
        "event": "horeveil_catalog", "schema_version": 1, "installation_id": installation,
        "stream_id": stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
        "share_names": True, "share_modes": False, "families": ["ringing"],
        "categories": [{"id": category, "label": "Chambre de recette"}],
        "alarms": [{"id": alarm, "category_id": category, "label": "Réveil de transition"}],
        "modes": [],
    }


async def exercise_consents(hass, client, base, sign, entry, saved):
    body = saved["calendar"]
    catalog = catalog_snapshot(body["installation_id"], saved["stream"], saved["category"], saved["alarm"])
    empty_calendar = body | {"revision": 9, "alarms": {}, "occurrences": []}
    empty_catalog = catalog | {
        "revision": 2, "consent_generation": 2, "catalog_enabled": False,
        "share_names": False, "families": [], "alarms": [], "categories": [],
    }
    for route, snapshot in (("calendar", empty_calendar), ("catalog", empty_catalog)):
        assert (await check_request(client, "POST", base + route, 200,
                                    **sign(route, snapshot)))["result"] == "accepted"
    assert not list(entry.runtime_data.current.iter_calendar_occurrences())
    async with client.post(base + "status", **sign("status", {})) as response:
        assert response.status == 200 and response.headers["Horeveil-Catalog-Status"] == "inactive"
    late = event_payload(body, saved["stream"], saved["category"], saved["alarm"], 3, 1)
    assert (await check_request(client, "POST", base + "events", 409,
                                **sign("events", late)))["result"] == "consent_generation_old"
    for route, snapshot in (("calendar", body | {"revision": 10}),
                            ("catalog", catalog | {"revision": 3, "consent_generation": 3})):
        assert (await check_request(client, "POST", base + route, 200,
                                    **sign(route, snapshot)))["result"] == "accepted"
    assert list(entry.runtime_data.current.iter_calendar_occurrences())
    async with client.post(base + "status", **sign("status", {})) as response:
        assert response.status == 200 and response.headers["Horeveil-Catalog-Status"] == "available"
    await hass.services.async_call("input_boolean", "turn_off",
                                   {"entity_id": "input_boolean.realtime_light"}, blocking=True)
    await exercise_automation(hass, client, base, sign, body, saved["stream"], saved["category"],
                              saved["alarm"], 4, generation=3)
    print("Candidat : retrait/rétablissement signés et même automatisme sur la cible rétablie.", flush=True)


async def phase(profile, origin, release, step):
    fixture = profile / "synthetic-identity.json"
    ssl_context = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    async with core(profile, origin) as (hass, warning), ClientSession(
        connector=TCPConnector(ssl=ssl_context, resolver=ThreadedResolver()),
    ) as client:
        journal = hass.data["horeveil.journal"]
        automation_file = profile / "automations.yaml"
        active = {service for service in SERVICES if hass.services.has_service(_DOMAIN, service)}
        routes = {route.resource.canonical.removeprefix("/api/horeveil/direct/v1/")
                  for route in hass.http.app.router.routes()}
        use_probe = release == "alpha" and step != "candidate"
        assert active == (set(SERVICES) if use_probe else set())
        assert routes & ROUTES == (ROUTES if use_probe else set())
        assert any("horeveil.companion_probe" in call.args[0]
                   for call in warning.call_args_list) == (release == "alpha" and step == "candidate")
        if step == "baseline":
            entry = await create_entry(hass)
            legacy = await create_entry(hass)
            admin = await _token(hass, "Compte de recette synthétique", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            async with admin_socket(client, origin, admin) as ws:
                with patch("real_storage_recovery.signed_phone", wraps=signed_phone) as signing:
                    pairing, sign, calendar, body = await enroll(client, ws, origin)
                _, _, server, secret, key = signing.call_args.args
                assert (await _pair(ws, "event_access", pairing_id=pairing, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
                assert (await _pair(ws, "calendar_source", entry_id=entry.entry_id,
                                    pairing_id=pairing, confirmed=True))["success"]
            assert (await check_request(client, "POST", calendar, 200,
                                        **sign("calendar", body | {"revision": 7})))["result"] == "accepted"
            legacy_body = body | {"installation_id": str(uuid4())}
            await legacy_calendar(client, origin, legacy, legacy_body, 7)
            async with client.post(base + "status", **sign("status", {})) as response:
                assert response.status == 200
                stream = response.headers["Horeveil-Event-Stream-Id"]
            category, alarm = str(uuid4()), str(uuid4())
            catalog = catalog_snapshot(body["installation_id"], stream, category, alarm)
            assert (await check_request(client, "POST", base + "catalog", 200,
                                        **sign("catalog", catalog)))["result"] == "accepted"
            await hass.async_block_till_done()
            entity = entity_registry.async_get(hass).async_get_entity_id("event", _DOMAIN, f"{entry.entry_id}_realtime")
            assert entity is not None
            await check_request(client, "POST", origin + "/api/config/automation/config/horeveil_upgrade",
                                200, headers={"Authorization": f"Bearer {admin['access_token']}"}, json={
                "alias": "Horéveil upgrade",
                "triggers": [{"trigger": "event.received", "target": {"entity_id": entity},
                              "options": {"event_type": ["alarm_dismissed"]}}],
                "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.realtime_light"}}],
            })
            assert b"horeveil_upgrade" in automation_file.read_bytes()
            await exercise_automation(hass, client, base, sign, body, stream, category, alarm, 1)
            await journal.flush()
            persisted = await journal.read()
            assert any(row["flow"] == "events" and row["code"] == "received" for row in persisted)
            replay = sign("status", {})
            async with client.post(base + "status", **replay) as response:
                assert response.status == 200
            await hass.async_block_till_done()
            fixture.write_text(json.dumps({
                "ids": identities(hass, entry), "pairing": pairing, "server": server,
                "secret": b64encode(secret).decode(),
                "key": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()).decode(),
                "replay": replay["headers"], "created": datetime.now(UTC).isoformat(),
                "calendar": body, "stream": stream, "category": category, "alarm": alarm,
                "legacy_ids": identities(hass, legacy), "legacy_calendar": legacy_body,
                "automation": sha256(automation_file.read_bytes()).hexdigest(),
                "journal": [row for row in persisted if row["flow"] == "events"],
            }), "utf-8")
            print(f"{release} : association, webhook, partages et automatisme préparés.", flush=True)
            return

        saved = json.loads(fixture.read_text("utf-8"))
        entry = hass.config_entries.async_get_entry(saved["ids"]["entry"])
        legacy = hass.config_entries.async_get_entry(saved["legacy_ids"]["entry"])
        assert entry.state is ConfigEntryState.LOADED and identities(hass, entry) == saved["ids"]
        assert legacy.state is ConfigEntryState.LOADED and identities(hass, legacy) == saved["legacy_ids"]
        revision = 8 if step == "candidate" else 9
        last_calendar = saved.get("last_calendar", revision - 1)
        assert str(entry.runtime_data.direct_source) == saved["pairing"]
        assert entry.runtime_data.current.revision == last_calendar
        assert legacy.runtime_data.current.revision == revision - 1
        assert sha256(automation_file.read_bytes()).hexdigest() == saved["automation"]
        restored = await journal.read()
        assert all(row in restored for row in saved["journal"])
        assert datetime.now(UTC) - datetime.fromisoformat(saved["created"]) < timedelta(seconds=90)
        await check_request(client, "POST", base + "status", 401, headers=saved["replay"], data=b"{}")
        key = serialization.load_pem_private_key(saved["key"].encode(), password=None)
        sign = signed_phone(base, saved["pairing"], saved["server"], b64decode(saved["secret"]), key)
        async with client.post(base + "status", **sign("status", {})) as response:
            assert response.status == 200 and response.headers["Horeveil-Event-Stream-Id"] == saved["stream"]
        assert (await check_request(client, "POST", base + "calendar", 200,
                                    **sign("calendar", saved["calendar"] | {"revision": last_calendar + 1})))["result"] == "accepted"
        await legacy_calendar(client, origin, legacy, saved["legacy_calendar"], revision)
        await exercise_automation(hass, client, base, sign, saved["calendar"], saved["stream"],
                                  saved["category"], saved["alarm"], saved.get("next_event", revision - 6),
                                  generation=saved.get("generation", 1))
        if release == "beta" and step == "candidate":
            await exercise_consents(hass, client, base, sign, entry, saved)
            assert identities(hass, entry) == saved["ids"]
            fixture.write_text(json.dumps(saved | {"last_calendar": 10, "next_event": 5, "generation": 3}), "utf-8")
        print(f"{release} / {step} : identifiants, partages, clés, webhook et automatisme OK.", flush=True)


def event_payload(calendar, stream, category, alarm, sequence, generation):
    now = datetime.now(UTC)
    return synthetic_event(calendar["installation_id"], stream, sequence, now,
                           consent_generation=generation, category_id=category, alarm_id=alarm,
                           occurrence_id=f"{alarm}/{now.date().isoformat()}")


async def exercise_automation(hass, client, base, sign, calendar, stream, category, alarm, sequence, *, generation=1):
    switch = "input_boolean.realtime_light"
    assert hass.states.is_state(switch, "off")
    event = event_payload(calendar, stream, category, alarm, sequence, generation)
    assert (await check_request(client, "POST", base + "events", 200,
                                **sign("events", event)))["result"] == "accepted"
    async with asyncio.timeout(5):
        while not hass.states.is_state(switch, "on"):
            await asyncio.sleep(0.05)


def round_trip(release, ref):
    with TemporaryDirectory(prefix="horeveil-04s-upgrade-") as directory:
        profile = Path(directory)
        origin = f"https://127.0.0.1:{_free_port()}"
        _certificate_files(profile, None)
        write_config(profile, origin, "fr")
        if release == "alpha":
            config = profile / "configuration.yaml"
            original = config.read_text("utf-8")
            assert original.count("horeveil: {}\n") == 1
            config.write_text(original.replace("horeveil: {}\n", "horeveil:\n  companion_probe: true\n"),
                              "utf-8")
        data = subprocess.check_output(
            ["git", "archive", "--format=zip", ref, COMPONENT.as_posix()], cwd=_ROOT,
        )
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(profile)
        command = [sys.executable, "-X", "utf8", "-B", __file__, "--phase", directory, origin, release]
        subprocess.run([*command, "baseline"], check=True)
        (profile / COMPONENT).rename(profile / "baseline-component")
        copytree(_ROOT / COMPONENT, profile / COMPONENT,
                 ignore=lambda _, paths: {"__pycache__"} & set(paths))
        subprocess.run([*command, "candidate"], check=True)
        (profile / COMPONENT).rename(profile / "candidate-component")
        (profile / "baseline-component").rename(profile / COMPONENT)
        subprocess.run([*command, "rollback"], check=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--from-release", choices=("alpha", "beta"))
    parser.add_argument("--phase", nargs=4, help="Internal subprocess arguments")
    args = parser.parse_args()
    if args.phase:
        directory, origin, release, step = args.phase
        sys.path.insert(0, directory)
        asyncio.run(phase(Path(directory), origin, release, step))
    else:
        for release, ref in (("alpha", ALPHA), ("beta", BETA)):
            if args.from_release in (None, release):
                round_trip(release, ref)
