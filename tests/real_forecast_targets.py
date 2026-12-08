"""Verify signed v2 ingress and the native editor on disposable Core profiles."""

from argparse import ArgumentParser
import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from shutil import copytree
import ssl
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from playwright.async_api import async_playwright

from qualify_forecast_targets import VECTORS
from real_advanced_automation import edit, wait_for
from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _open_panel, _pair, _ROOT, _token
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, stamp
from real_storage_recovery import admin_socket, create_entry, enroll


async def run(profile, captures):
    copytree(_ROOT / "custom_components" / _DOMAIN, profile / "custom_components" / _DOMAIN,
             ignore=lambda _, paths: {"__pycache__"} & set(paths))
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, "fr")
    file = profile / "configuration.yaml"
    file.write_text(file.read_text("utf-8").replace(
        "input_boolean:\n", "input_boolean:\n  continuite_v2: {initial: false}\n  absence_v2: {initial: false}\n", 1,
    ), "utf-8")
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    anchor = datetime.fromisoformat(VECTORS["negotiated_planned"]["generated_at"])
    now = datetime.now(UTC).replace(microsecond=0)
    source = VECTORS["negotiated_planned"]["categories"][0]["id"]
    alarm = VECTORS["negotiated_planned"]["forecast"]["occurrences"][0]["id"].split("/")[0]
    target = now + timedelta(minutes=1)
    name = "Réveil de continuité"
    inactive, inactive_name = str(uuid4()), "Réveil désactivé de recette"

    def translate(value):
        if isinstance(value, dict):
            return {key: translate(item) for key, item in value.items()}
        if isinstance(value, list):
            return [translate(item) for item in value]
        if isinstance(value, str) and value.endswith("Z") and "T" in value:
            return stamp(datetime.fromisoformat(value) - anchor + now)
        return value

    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async with core(profile, origin) as hass, async_playwright() as playwright:
            from custom_components.horeveil import advanced_scheduler as scheduler_api, device_condition
            from custom_components.horeveil.schedule_runtime import SCHEDULERS

            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            async with admin_socket(client, origin, admin) as ws:
                pairing, sign, _, calendar = await enroll(client, ws, origin)
                async with client.post(base + "status", **sign("status", {})) as response:
                    assert response.status == 200 and "Horeveil-States-Forecast-Targets" not in response.headers
                assert (await _pair(ws, "event_access", pairing_id=pairing, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]

            async def status():
                async with client.post(base + "status", **sign("status", {})) as response:
                    assert response.status == 200
                    return response.headers.copy()

            headers = await status()
            assert headers.getall("Horeveil-States-Forecast-Targets") == ["1"]
            stream, installation = headers["Horeveil-Event-Stream-Id"], calendar["installation_id"]
            projection = hass.data["horeveil.catalog_entries"][entry.entry_id]
            config_headers = {"Authorization": f"Bearer {admin['access_token']}"}

            def vector(case, revision):
                payload = translate(deepcopy(VECTORS[case]))
                payload.update(installation_id=installation, stream_id=stream, revision=revision,
                               scope=["forecast", "labels"])
                for category in payload["categories"]:
                    category["label"] = "Chambre de recette"
                for row in payload["forecast"]["occurrences"]:
                    row["name"] = name
                return payload

            async def post(payload, expected="accepted", code=200):
                request = sign("states", payload)
                result = await check_request(client, "POST", base + "states", code, **request)
                assert result["result"] == expected
                if code == 200:
                    assert result["digest"] == sha256(request["data"]).hexdigest()
                return result

            catalog = {
                "event": "horeveil_catalog", "schema_version": 1, "installation_id": installation,
                "stream_id": stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
                "share_names": True, "share_modes": False, "families": ["ringing"],
                "categories": [{"id": source, "label": "Chambre de recette"}],
                "alarms": [{"id": alarm, "category_id": source, "label": name},
                           {"id": inactive, "category_id": source, "label": inactive_name}], "modes": [],
            }
            assert (await check_request(client, "POST", base + "catalog", 200, **sign("catalog", catalog)))["result"] == "accepted"
            legacy = vector("legacy_planned", 1)
            await post(legacy)
            empty = vector("negotiated_planned", 2)
            empty["forecast"]["occurrences"] = []
            await post(empty)
            await hass.async_block_till_done()
            device = projection.device(stream, source).id

            async def configure(key, **data):
                body = {"alias": key, "triggers": [], "conditions": [],
                        "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": f"input_boolean.{key}"}}]} | data
                await check_request(client, "POST", f"{origin}/api/config/automation/config/{key}", 200,
                                    headers=config_headers, json=body)

            criteria = {"condition": "device", "domain": _DOMAIN, "device_id": device, "window": {"hours": 8}}
            await configure("continuite_v2", triggers=[
                {"trigger": "device", "domain": _DOMAIN, "device_id": device, "type": "alarm_dismissed"},
            ])
            await configure("absence_v2", conditions=[criteria | {"type": "forecast_present"}])
            browser = await playwright.chromium.launch(args=["--ignore-certificate-errors"])
            context = await browser.new_context(viewport={"width": 1440, "height": 960}, locale="fr")
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin + "/") else route.abort())
            page, _ = await _open_panel(context, origin, token=admin)
            page.set_default_timeout(9_000)
            saved = await edit(page, origin, "absence_v2", "Aucun réveil n’est prévu dans la durée indiquée",
                               captures=captures, alarm=inactive_name, duration=("hours", 8), condition=True)
            assert saved["conditions"][0]["type"] == "forecast_absent"
            assert saved["conditions"][0]["alarm"] == f"{stream}/{inactive}"
            planned = vector("negotiated_planned", 3)
            accepted = await post(planned)
            assert (await status())["Horeveil-States-Digest"] == accepted["digest"]
            await post(planned, "duplicate")
            await post(legacy, "state_revision_old", 409)
            await post(planned | {"phone_name": "Conflit"}, "invalid_state", 400)
            saved = await edit(page, origin, "continuite_v2", "Après l’heure cible prévue du réveil", captures=captures,
                               alarm=name, duration=("minutes", 4))
            assert saved["triggers"][0]["offset"]["minutes"] == 4
            await wait_for(lambda: entry.entry_id in hass.data[SCHEDULERS], "The saved automation did not attach")
            engine = hass.data[SCHEDULERS][entry.entry_id]
            await wait_for(lambda: bool(engine.target_arms), "The v2 observation was not armed")

            passed = vector("passed", 4)
            due = target + timedelta(minutes=4)
            controlled = SimpleNamespace(utcnow=lambda: target + timedelta(minutes=1))
            states = hass.data["horeveil.local_pairing_test"].events.states
            with (patch.object(states, "_clock", lambda: controlled.utcnow()),
                  patch.object(scheduler_api, "dt_util", controlled),
                  patch.object(device_condition, "dt_util", controlled)):
                await post(passed)
                await hass.async_block_till_done()
                current = hass.data["horeveil.state_entries"][entry.entry_id].phones[stream].snapshot
                assert not current.occurrences and current.targets.references
                assert hass.states.is_state("input_boolean.continuite_v2", "off")
                controlled.utcnow = lambda: due
                engine.changed()
                await wait_for(lambda: hass.states.is_state("input_boolean.continuite_v2", "on"),
                               "Signed passed reference did not preserve the postponed action")
                condition = next(s.entity_id for s in hass.states.async_all("automation") if s.attributes.get("id") == "absence_v2")
                await hass.services.async_call("automation", "trigger", {"entity_id": condition, "skip_condition": False},
                                               blocking=True)
                assert hass.states.is_state("input_boolean.absence_v2", "on")
                fallback = vector("legacy_planned", 5)
                await post(fallback)
                assert hass.data["horeveil.state_entries"][entry.entry_id].phones[stream].snapshot.targets is None
            await browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path)
    args = parser.parse_args()
    if args.captures:
        args.captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="horeveil-targets-") as directory, \
            patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
        asyncio.run(run(Path(directory), args.captures))
    print(f"Core {version('homeassistant')} + frontend {version('home-assistant-frontend')}: signed v2 and editor passed")
