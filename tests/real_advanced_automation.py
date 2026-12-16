"""Use the native editor and signed loopback requests on disposable Core profiles."""

from argparse import ArgumentParser
import asyncio
from datetime import UTC, datetime, timedelta
from importlib import invalidate_caches
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
import re
from shutil import copytree
import ssl
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from playwright.async_api import async_playwright, expect
import yaml

from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _open_panel, _pair, _ROOT, _token
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft, stamp
from real_storage_recovery import admin_socket, create_entry, enroll
from realtime_fixture import synthetic_event

BASELINE = "49633bd44beedafb9bd72e14d4544c653829b03b"
SWITCHES = ("chauffage", "eclairage", "arret", "condition", "historique")
DISMISSAL_LABEL = "Quand vous arrêtez la sonnerie du réveil"
PRESENT_LABEL = "Un réveil est prévu dans la période recherchée"
ABSENCE_LABEL = "La prévision confirme qu’aucun réveil n’est prévu dans la période"


async def select(picker, text):
    await picker.locator("ha-generic-picker").first.click()
    await picker.get_by_text(text, exact=True).last.click()


async def edit(page, origin, key, label, *, captures, alarm=None, duration=None, condition=False):
    await page.goto(f"{origin}/config/automation/edit/{key}")
    initial = PRESENT_LABEL if condition else DISMISSAL_LABEL
    await page.get_by_text(initial, exact=False).first.click()
    locator = page.locator("ha-automation-condition-device" if condition else "ha-automation-trigger-device")
    pick = locator.locator("ha-device-condition-picker" if condition else "ha-device-trigger-picker")
    await select(pick, label)
    if alarm:
        selector = locator.locator("ha-form ha-selector-select").first
        await selector.locator("ha-select").click()
        await selector.get_by_text(alarm, exact=True).last.click()
    if duration:
        field, value = duration
        element = locator.locator("ha-duration-input").first.locator(f'input[name="{field}"]')
        await element.fill(str(value))
        await element.press("Tab")
        await expect(element).to_have_value(re.compile(rf"^0*{value}$"))
    if captures:
        await page.screenshot(path=captures / f"{key}.png", animations="disabled")
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and "/api/config/automation/config/" in response.url) as finished:
        await page.get_by_role("button", name="Enregistrer", exact=True).click()
    response = await finished.value
    assert response.ok, (response.status, await response.text())
    return response.request.post_data_json


def install_baseline(profile):
    relative = Path("custom_components") / _DOMAIN
    archive = check_output(["git", "archive", "--format=zip", BASELINE, relative.as_posix()], cwd=_ROOT)
    with ZipFile(BytesIO(archive)) as baseline:
        baseline.extractall(profile)


async def wait_for(check, reason):
    async with asyncio.timeout(8):
        while not check():
            try:
                await asyncio.sleep(.05)
            except asyncio.CancelledError:
                raise AssertionError(reason) from None


async def run(profile, captures):
    component = profile / "custom_components" / _DOMAIN
    install_baseline(profile)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, "fr")
    config_path = profile / "configuration.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8").split("automation: !include")[0])
    config["input_boolean"].update({key: {"initial": False} for key in SWITCHES})
    config_path.write_text(yaml.safe_dump(config) + "automation: !include automations.yaml\n", encoding="utf-8")
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    category, quiet, mode, alarm = (str(uuid4()) for _ in range(4))
    name = "Réveil de recette"
    category_name = "Chambre de recette"
    quiet_name = "Repos de recette"
    now = datetime.now(UTC).replace(microsecond=0)
    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async def submit(route, payload):
            return await check_request(client, "POST", base + route, 200, **sign(route, payload))

        async def configure(key, alias, trigger=None, condition=None):
            body = {
                "alias": alias, "triggers": [trigger] if trigger else [],
                "conditions": [condition] if condition else [],
                "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": f"input_boolean.{key}"}}],
            }
            await check_request(client, "POST", f"{origin}/api/config/automation/config/{key}", 200,
                                headers={"Authorization": f"Bearer {admin['access_token']}"}, json=body)
            return body

        def action_trigger(device, kind):
            return {"trigger": "device", "device_id": device, "domain": _DOMAIN, "type": kind}

        async with core(profile, origin, service_descriptions=False) as hass:
            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            async with admin_socket(client, origin, admin) as ws:
                pairing, sign, _, calendar = await enroll(client, ws, origin)
                assert (await _pair(ws, "event_access", pairing_id=pairing, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
            async with client.post(base + "status", **sign("status", {})) as response:
                stream = response.headers["Horeveil-Event-Stream-Id"]
            installation = calendar["installation_id"]
            catalog = {
                "event": "horeveil_catalog", "schema_version": 1, "installation_id": installation,
                "stream_id": stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
                "share_names": True, "share_modes": True, "families": ["ringing", "naps", "alarm_actions"],
                "categories": [{"id": category, "label": category_name}, {"id": quiet, "label": quiet_name}],
                "alarms": [{"id": alarm, "category_id": category, "label": name}],
                "modes": [{"id": mode, "category_id": category, "label": "Matin"}],
            }
            assert (await submit("catalog", catalog))["result"] == "accepted"
            forecast = draft(installation, stream, category, mode, now, runtime_age=86_401)
            forecast.update({"scope": ["forecast", "configuration", "labels", "phone_name"], "absences": None, "nap": None})
            forecast["categories"][0].update({"label": category_name, "runtime": None})
            forecast["categories"].append({"id": quiet, "label": quiet_name, "configuration": None, "runtime": None})
            target = now + timedelta(hours=2)
            first = target - timedelta(minutes=15)
            occurrence_id = f"{alarm}/{target.date()}"
            forecast["forecast"]["occurrences"] = [{
                "id": occurrence_id, "category_id": category, "name": name,
                "sound_start": stamp(first), "target_at": stamp(target),
            }]
            assert (await submit("states", forecast))["result"] == "accepted"
            await hass.async_block_till_done()
            catalogue = hass.data["horeveil.catalog_entries"][entry.entry_id]
            room_id = catalogue.device(stream, category).id
            quiet_id = catalogue.device(stream, quiet).id
            old_trigger = action_trigger(room_id, "alarm_dismissed") | {"alarm": f"{stream}/{alarm}"}
            old_config = await configure("historique", "Arrêt historique", old_trigger)

        copytree(_ROOT / "custom_components" / _DOMAIN, component, dirs_exist_ok=True,
                 ignore=lambda _, paths: {"__pycache__"} & set(paths))
        for cache in component.rglob("__pycache__"):
            for bytecode in cache.glob("*.pyc"):
                bytecode.unlink()
        package = f"custom_components.{_DOMAIN}"
        for module in tuple(sys.modules):
            if module == package or module.startswith(package + "."):
                del sys.modules[module]
        invalidate_caches()

        async with core(profile, origin) as hass, async_playwright() as playwright:
            from custom_components.horeveil import advanced_scheduler as scheduler_module
            from custom_components.horeveil.device_condition import CONDITION_SCHEMA

            async def post_dismissal():
                event = synthetic_event(installation, stream, 1, datetime.now(UTC), alarm_id=alarm,
                                        category_id=category, active_mode_id=mode, consent_generation=1,
                                        occurrence_id=occurrence_id)
                assert await submit("events", event) == {"result": "accepted"}
                assert await submit("events", event) == {"result": "duplicate"}

            browser = await playwright.chromium.launch(args=["--ignore-certificate-errors"])
            context = await browser.new_context(viewport={"width": 1440, "height": 960}, locale="fr")
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin + "/") else route.abort())
            page, _ = await _open_panel(context, origin, token=admin)
            page.set_default_timeout(9_000)
            for key, alias, label, amount, unit in (
                ("chauffage", "Chauffer avant le réveil", "Avant l’heure cible prévue du réveil", 30, "minutes"),
                ("eclairage", "Éclairer avant le premier son", "Avant le premier son prévu du réveil", 10, "minutes"),
                ("arret", "Après l’arrêt", "Après l’arrêt volontaire du réveil, avec décalage facultatif", 4, "seconds"),
            ):
                await configure(key, alias, {"trigger": "device", "device_id": room_id, "domain": _DOMAIN,
                                             "type": "alarm_dismissed"})
                saved = await edit(page, origin, key, label, captures=captures,
                                   alarm=name, duration=(unit, amount))
                assert saved["triggers"][0]["offset"][unit] == amount, saved
                assert saved["triggers"][0]["alarm"] == f"{stream}/{alarm}", saved

            await configure("condition", "Vérifier le calme", condition={
                "condition": "device", "domain": _DOMAIN, "device_id": quiet_id,
                "type": "forecast_present", "window": {"hours": 8},
            })
            saved = await edit(page, origin, "condition", ABSENCE_LABEL,
                               captures=captures, duration=("hours", 8), condition=True)
            absence = CONDITION_SCHEMA(saved["conditions"][0])
            assert absence["type"] == "forecast_absent" and absence["window"]["hours"] == 8
            await page.goto(origin + "/config/automation/edit/historique")
            await expect(page.get_by_text(DISMISSAL_LABEL, exact=False).first).to_be_visible(timeout=15_000)
            if captures:
                await page.screenshot(path=captures / "historique.png", animations="disabled")
            stored = yaml.safe_load((profile / "automations.yaml").read_text(encoding="utf-8"))
            assert next(item for item in stored if item["id"] == "historique")["triggers"] == old_config["triggers"]
            await hass.async_block_till_done()

            engine = hass.data[scheduler_module.SCHEDULERS][entry.entry_id]
            await wait_for(lambda: {"before_target", "before_first_sound"} <= {
                binding.kind for binding in engine.bindings.values() if binding.armed
            }, "The advance rules saved in the native editor were not armed")
            controlled = SimpleNamespace(utcnow=lambda: target - timedelta(minutes=30))
            with patch.object(scheduler_module, "dt_util", controlled):
                engine.changed()
                await wait_for(lambda: hass.states.is_state("input_boolean.chauffage", "on"),
                               "Heating did not run at the projected target minus 30 minutes")
                assert hass.states.is_state("input_boolean.eclairage", "off")
                controlled.utcnow = lambda: first - timedelta(minutes=10)
                engine.changed()
                await wait_for(lambda: hass.states.is_state("input_boolean.eclairage", "on"),
                               "Lighting did not run at the projected first sound minus 10 minutes")
            await post_dismissal()
            await hass.async_block_till_done()
            assert hass.states.is_state("input_boolean.historique", "on")
            assert hass.states.is_state("input_boolean.arret", "off")
            for _ in range(60):
                if hass.states.is_state("input_boolean.arret", "on"):
                    break
                await asyncio.sleep(.1)
            assert hass.states.is_state("input_boolean.arret", "on")
            condition_entity = next(state.entity_id for state in hass.states.async_all("automation")
                                    if state.attributes.get("id") == "condition")
            await hass.services.async_call("automation", "trigger", {
                "entity_id": condition_entity, "skip_condition": False,
            }, blocking=True)
            assert hass.states.is_state("input_boolean.condition", "on")
            await browser.close()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path)
    args = parser.parse_args()
    if args.captures:
        args.captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="horeveil-advanced-") as directory, \
            patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
        asyncio.run(run(Path(directory), args.captures))
    print(f"Core {version('homeassistant')} + frontend {version('home-assistant-frontend')}: native editor and actions passed")


if __name__ == "__main__":
    main()
