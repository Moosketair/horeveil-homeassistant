"""Verify the Horéveil automation picker and a beta.1 upgrade in disposable Core."""

from argparse import ArgumentParser
import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta
from importlib import invalidate_caches
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
from shutil import copytree
import ssl
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.core import callback
from playwright.async_api import async_playwright, expect
import yaml

from real_advanced_automation import wait_for
from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _open_panel, _pair, _ROOT, _token
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft
from real_storage_recovery import admin_socket, create_entry, enroll
from realtime_fixture import stamp, synthetic_event


BASELINE = "48f8f08cdcd1d097fde8983c0747e9ab5a36e5b0"
KINDS = ("after_ringing", "alarm_started", "alarm_progressive_started")
LABELS = {
    "fr": ("Quand un réveil commence à sonner", "Quand un réveil normal commence à sonner",
           "Quand un réveil progressif commence à sonner"),
    "en": ("When an alarm starts ringing", "When an alarm starts ringing (normal only)",
           "When an alarm starts ringing (progressive only)"),
}
BASELINE_LABELS = {
    "fr": ("Après le début réel de la sonnerie", "Début de sonnerie normale", "Début du réveil progressif"),
    "en": ("After ringing actually starts", "Alarm started", "Progressive alarm started"),
}
RELATIVE_COMPONENT = Path("custom_components") / _DOMAIN
MAIN_ALARM = "Réveil de test"
WITHDRAWN_ALARM = "Réveil de test retiré"


def install_baseline(profile):
    archive = check_output(["git", "archive", "--format=zip", BASELINE, RELATIVE_COMPONENT.as_posix()], cwd=_ROOT)
    with ZipFile(BytesIO(archive)) as baseline:
        baseline.extractall(profile)


def install_candidate(profile):
    copytree(_ROOT / RELATIVE_COMPONENT, profile / RELATIVE_COMPONENT, dirs_exist_ok=True,
             ignore=lambda _, paths: {"__pycache__"} & set(paths))
    package = f"custom_components.{_DOMAIN}"
    for module in tuple(sys.modules):
        if module == package or module.startswith(package + "."):
            del sys.modules[module]
    invalidate_caches()


def read_automation(profile, key):
    records = yaml.safe_load((profile / "automations.yaml").read_text(encoding="utf-8"))
    return next(item for item in records if item["id"] == key)


def assert_profile_component(profile):
    module = sys.modules[f"custom_components.{_DOMAIN}"]
    assert Path(module.__file__).resolve().parent == (profile / RELATIVE_COMPONENT).resolve()


async def open_picker(page, origin, key, initial):
    await page.goto(f"{origin}/config/automation/edit/{key}")
    await page.get_by_text(initial, exact=False).first.click()
    editor = page.locator("ha-automation-trigger-device")
    picker = editor.locator("ha-device-trigger-picker")
    await picker.locator("ha-generic-picker").first.click()
    return editor, picker


async def capture(page, folder, name):
    if folder:
        await page.screenshot(path=folder / f"{name}.png", animations="disabled")


async def connect_browser(playwright, origin, admin, language, channel, capabilities=None):
    browser = await playwright.chromium.launch(channel=channel, args=["--ignore-certificate-errors"])
    context = await browser.new_context(viewport={"width": 1440, "height": 960}, locale=language)
    await context.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith(origin + "/") else route.abort())
    if capabilities is not None:
        def watch(frame):
            message = json.loads(frame)
            if isinstance(message, dict) and message.get("type") == "device_automation/trigger/capabilities":
                capabilities.append(message["trigger"].get("category"))

        context.on("page", lambda page: page.on("websocket", lambda socket: socket.on("framesent", watch)))
    page, _ = await _open_panel(context, origin, token=admin)
    page.set_default_timeout(15_000)
    return browser, page


async def run(profile, args):
    install_baseline(profile)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, args.language)
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    category, sibling, mode, alarm, withdrawn, outside = (str(uuid4()) for _ in range(6))
    config_directory = profile / RELATIVE_COMPONENT / "translations"
    old_any, old_normal, old_progressive = BASELINE_LABELS[args.language]
    new_any, new_normal, new_progressive = LABELS[args.language]

    async with async_playwright() as playwright, ClientSession(
        connector=TCPConnector(ssl=tls, resolver=ThreadedResolver()),
    ) as client:
        async def submit(route, payload, expected="accepted", code=200):
            result = await check_request(client, "POST", base + route, code, **sign(route, payload))
            assert result["result"] == expected, result

        async def configure(key, *, trigger=None, condition=None):
            payload = {"alias": key, "triggers": [trigger] if trigger else [],
                       "conditions": [condition] if condition else [],
                       "actions": [{"action": "input_boolean.turn_on", "target": {
                           "entity_id": "input_boolean.realtime_light",
                       }}]}
            await check_request(client, "POST", f"{origin}/api/config/automation/config/{key}", 200,
                                headers={"Authorization": f"Bearer {admin['access_token']}"}, json=payload)

        async with core(profile, origin) as hass:
            assert_profile_component(profile)
            admin = await _token(hass, "Recette UX Horéveil", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            async with admin_socket(client, origin, admin) as ws:
                pairing, sign, _, calendar = await enroll(client, ws, origin)
                assert (await _pair(ws, "event_access", pairing_id=pairing, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
            async with client.post(base + "status", **sign("status", {})) as response:
                assert response.status == 200
                stream = response.headers["Horeveil-Event-Stream-Id"]
            installation = calendar["installation_id"]
            catalog = {
                "event": "horeveil_catalog", "schema_version": 1, "installation_id": installation,
                "stream_id": stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
                "share_names": True, "share_modes": True, "families": ["ringing"],
                "categories": [{"id": category, "label": "Chambre de test"},
                               {"id": sibling, "label": "Autre chambre"}],
                "alarms": [{"id": alarm, "category_id": category, "label": MAIN_ALARM},
                           {"id": withdrawn, "category_id": category, "label": WITHDRAWN_ALARM},
                           {"id": outside, "category_id": sibling, "label": "Autre réveil"}],
                "modes": [{"id": mode, "category_id": category, "label": "Matin"}],
            }
            await submit("catalog", catalog)
            now = datetime.now(UTC)
            forecast = draft(installation, stream, category, mode, now, runtime_age=86_401)
            forecast.update(scope=["forecast", "configuration", "labels"], phone_name=None, absences=None, nap=None)
            forecast["categories"][0].update(label="Chambre de test", runtime=None)
            target = now + timedelta(hours=2)
            forecast["forecast"]["occurrences"] = [{
                "id": f"{alarm}/{target.date()}", "category_id": category, "name": MAIN_ALARM,
                "sound_start": stamp(target - timedelta(minutes=10)), "target_at": stamp(target),
            }]
            await submit("states", forecast)
            await hass.async_block_till_done()
            projection = hass.data["horeveil.catalog_entries"][entry.entry_id]
            device = projection.device(stream, category).id
            trigger = {"trigger": "device", "device_id": device, "domain": _DOMAIN,
                       "alarm": f"{stream}/{alarm}"}
            for kind in KINDS:
                await configure(kind, trigger=trigger | {"type": kind})
            await configure("pick_ringing", trigger=trigger | {"type": "alarm_started"})
            await configure("no_longer_shared", trigger=trigger | {"type": "after_ringing",
                                                                  "alarm": f"{stream}/{withdrawn}"})
            await configure("outside_category", trigger=trigger | {
                "device_id": projection.device(stream).id, "type": "after_ringing",
                "category": f"{stream}/{category}", "alarm": f"{stream}/{outside}",
            })
            await configure("forecast_absent", condition={
                "condition": "device", "device_id": device, "domain": _DOMAIN, "type": "forecast_absent",
                "window": {"hours": 8}, "alarm": f"{stream}/{alarm}",
            })
            historical = {key: read_automation(profile, key) for key in (
                *KINDS, "forecast_absent", "no_longer_shared", "outside_category",
            )}
            browser, page = await connect_browser(playwright, origin, admin, args.language, args.channel)
            try:
                _, picker = await open_picker(page, origin, "pick_ringing", old_normal)
                for label in (old_any, old_normal, old_progressive):
                    await expect(picker.get_by_text(label, exact=True).last).to_be_visible()
                await capture(page, args.captures, f"{args.language}-avant-declencheurs")
            finally:
                await browser.close()

        if args.baseline_only:
            return
        install_candidate(profile)
        translations = json.loads((config_directory / f"{args.language}.json").read_text(encoding="utf-8"))
        vacancy = translations["device_automation"]["condition_type"]["forecast_absent"]

        async with core(profile, origin) as hass:
            assert_profile_component(profile)
            for key, stored in historical.items():
                assert read_automation(profile, key) == stored, key
            assert hass.data["horeveil.catalog_entries"][entry.entry_id].device(stream, category).id == device
            requests = []
            browser, page = await connect_browser(playwright, origin, admin, args.language, args.channel, requests)
            try:
                editor, picker = await open_picker(page, origin, "pick_ringing", new_normal)
                positions = []
                for label in (new_any, new_normal, new_progressive):
                    option = picker.get_by_text(label, exact=True).last
                    await expect(option).to_be_visible()
                    positions.append((await option.bounding_box())["y"])
                assert positions == sorted(set(positions)), positions
                await capture(page, args.captures, f"{args.language}-apres-declencheurs")
                await picker.get_by_text(new_any, exact=True).last.click()
                await expect(editor.locator("ha-duration-input").first).to_be_visible()
                selector = editor.locator("ha-form ha-selector-select").first
                await selector.locator("ha-select").click()
                await selector.get_by_text(MAIN_ALARM, exact=True).last.click()
                await capture(page, args.captures, f"{args.language}-apres-reglage")
                save_label = "Enregistrer" if args.language == "fr" else "Save"
                async with page.expect_response(lambda response: response.request.method == "POST"
                                                and "/api/config/automation/config/" in response.url) as finished:
                    await page.get_by_role("button", name=save_label, exact=True).click()
                response = await finished.value
                assert response.ok
                submitted, = response.request.post_data_json["triggers"]
                assert submitted["type"] == "after_ringing" and submitted["device_id"] == device
                assert submitted["alarm"] == f"{stream}/{alarm}"
                assert all(value == 0 for value in submitted.get("offset", {}).values())
                await page.reload()
                await expect(page.get_by_text(new_any, exact=False).first).to_be_visible()
                persisted, = read_automation(profile, "pick_ringing")["triggers"]
                assert persisted == submitted
                await page.goto(f"{origin}/config/automation/edit/forecast_absent")
                await page.get_by_text(vacancy, exact=False).first.click()
                await expect(page.locator("ha-automation-condition-device")).to_be_visible()
                await capture(page, args.captures, f"{args.language}-apres-condition")
                await page.goto(f"{origin}/config/automation/edit/outside_category")
                await page.get_by_text(new_any, exact=False).first.click()
                incompatible = ("Hors de la catégorie choisie" if args.language == "fr"
                                else "Outside the selected category")
                await expect(editor.get_by_text(incompatible, exact=True).filter(visible=True)).to_be_visible()
                assert f"{stream}/{category}" in requests
                category_selector = editor.locator("ha-form ha-selector-select").first
                await category_selector.locator("ha-select").click()
                await category_selector.get_by_text("Autre chambre", exact=True).last.click()
                sibling_reference = f"{stream}/{sibling}"
                await expect(category_selector.locator("ha-select")).to_have_js_property("value", sibling_reference)
                try:
                    await wait_for(lambda: sibling_reference in requests, "The editor did not refresh capabilities")
                except AssertionError:
                    print(f"{args.language}: native editor did not request new trigger capabilities on category edit",
                          flush=True)
                else:
                    print(f"{args.language}: native editor requested trigger capabilities on category edit", flush=True)

                runs = Counter()

                @callback
                def fired(event):
                    runs[event.data["entity_id"]] += 1

                hass.bus.async_listen("automation_triggered", fired)
                entities = {state.attributes["id"]: state.entity_id for state in hass.states.async_all("automation")}
                for sequence, kind in enumerate(KINDS[1:], 1):
                    started = datetime.now(UTC)
                    payload = synthetic_event(installation, stream, sequence, started,
                                              event_type=kind, action_origin="automatic",
                                              category_id=category, active_mode_id=mode, alarm_id=alarm,
                                              occurrence_id=f"{alarm}/{started.date()}",
                                              sound_started_at=stamp(started), consent_generation=1)
                    await submit("events", payload)
                    await submit("events", payload, "duplicate")
                    await wait_for(lambda: runs[entities["pick_ringing"]] == sequence,
                                   "The device trigger saved in the native editor did not run")
                    await hass.async_block_till_done()
                    assert runs[entities[kind]] == 1
                    assert runs[entities["after_ringing"]] == sequence
                assert sum(runs.values()) == 6, runs
                await submit("events", payload | {
                    "event_type": "alarm_started", "sequence": 3, "event_id": str(uuid4()),
                }, "event_conflict", 409)

                await submit("catalog", catalog | {
                    "revision": 2, "consent_generation": 2,
                    "alarms": [item for item in catalog["alarms"] if item["id"] != withdrawn],
                })
                now = datetime.now(UTC)
                revoked = synthetic_event(installation, stream, 4, now, event_type="alarm_started",
                                          action_origin="automatic", category_id=category, active_mode_id=mode,
                                          alarm_id=withdrawn, occurrence_id=f"{withdrawn}/{now.date()}",
                                          sound_started_at=stamp(now), consent_generation=1)
                await submit("events", revoked, "consent_generation_old", 409)
                await submit("events", revoked | {"consent_generation": 2}, "event_outside_consent", 403)
                await hass.async_block_till_done()
                assert sum(runs.values()) == 6, runs
                await page.goto(f"{origin}/config/automation/edit/no_longer_shared")
                await page.get_by_text(new_any, exact=False).first.click()
                editor = page.locator("ha-automation-trigger-device")
                unavailable = "Indisponible" if args.language == "fr" else "Unavailable"
                await expect(editor.get_by_text(unavailable, exact=True).filter(visible=True)).to_be_visible()
                await capture(page, args.captures, f"{args.language}-apres-reference")
                assert read_automation(profile, "no_longer_shared") == historical["no_longer_shared"]
            finally:
                await browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=LABELS, required=True)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--channel", choices=("chrome", "msedge"))
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    if args.captures:
        args.captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="horeveil-automation-ux-") as directory, \
            patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
        # Keep the disposable profile ahead of any repository root on PYTHONPATH.
        sys.path.insert(0, directory)
        asyncio.run(run(Path(directory), args))
    stage = "beta.1 picker" if args.baseline_only else "beta.1 upgrade, picker, signed events, duplicate, retained reference"
    print(f"PASS Core {version('homeassistant')} · frontend {version('home-assistant-frontend')} · {args.language} · {stage}")
