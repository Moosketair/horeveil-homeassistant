"""Qualify the beta 2 upgrade, selected mode and Recorder on disposable Core profiles."""

from argparse import ArgumentParser
import asyncio
from datetime import UTC, datetime, timedelta
from importlib import invalidate_caches
from importlib.metadata import version
from pathlib import Path
from shutil import copytree
import ssl
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import get_instance
from playwright.async_api import async_playwright, expect

from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _open_panel, _pair, _ROOT, _token
from real_realtime import core, SWITCH, write_config
from real_state_projection import InstalledServiceDomains, stamp
from real_storage_recovery import admin_socket, create_entry, enroll
from realtime_fixture import synthetic_event


def install_beta2(component):
    relative = Path("custom_components") / _DOMAIN
    copytree(_ROOT / relative, component)
    files = ("manifest.json", "state_entities.py", "state_sensor.py", "translations/fr.json", "translations/en.json")
    for file in files:
        (component / file).write_bytes(check_output([
            "git", "show", f"0.5.2-beta.2:{relative.as_posix()}/{file}",
        ], cwd=_ROOT))
    return files


async def show_details(page, entity, expected_name, expected_state, capture):
    await page.locator("home-assistant").evaluate("""(host, entityId) =>
        host.dispatchEvent(new CustomEvent('hass-more-info', {
            detail: {entityId}, bubbles: true, composed: true,
        }))""", entity)
    dialog = page.get_by_role("dialog")
    await expect(dialog).to_be_visible()
    more_info = page.locator("ha-more-info-dialog")
    await expect(more_info).to_contain_text(expected_name)
    await expect(more_info).to_contain_text(expected_state)
    if capture is not None:
        await page.screenshot(path=capture, animations="disabled")
    await page.keyboard.press("Escape")
    await expect(dialog).to_be_hidden()


async def run(profile, args):
    component = profile / "custom_components" / _DOMAIN
    files = install_beta2(component)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, args.language)
    with (profile / "configuration.yaml").open("a", encoding="utf-8") as config:
        config.write("history: {}\nlogbook: {}\n")
    base = origin + "/api/horeveil/direct/v1/"
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    category, new_category, first, second = (str(uuid4()) for _ in range(4))
    first_name, renamed = "Matin de recette", "Lever de recette"
    category_name = "Maison de recette"
    now = datetime.now(UTC).replace(microsecond=0)
    start = now - timedelta(minutes=1)
    fr = args.language == "fr"
    sensor_name = "Mode sélectionné" if fr else "Selected mode"
    absence = "Aucun" if fr else "None"
    anonymous = "Nom non partagé" if fr else "Name not shared"

    def capture(name):
        return args.captures / f"{args.language}-{name}.png" if args.captures else None

    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async def post(route, payload):
            response = await check_request(client, "POST", base + route, 200, **sign(route, payload))
            assert response["result"] == "accepted"

        def registry_entry(hass, key, scoped_category=category):
            registry = er.async_get(hass)
            unique = f"{entry.entry_id}/state/{stream}/{scoped_category}/state_{key}"
            if entity_id := registry.async_get_entity_id("sensor", _DOMAIN, unique):
                return registry.async_get(entity_id)
            return None

        async def advance(hass, revision, config, *, share=True, new=False):
            current_rows = [row | {"configuration": config, "label": category_name if share else None}]
            if new:
                current_rows.append(current_rows[0] | {"id": new_category, "label": None})
            await post("states", payload | {"revision": revision, "consent_generation": 1 if share else 2,
                                            "categories": current_rows,
                                            "scope": ["configuration", "labels"] if share else ["configuration"]})
            await hass.async_block_till_done()

        async def automation(key, trigger, target=SWITCH):
            await check_request(client, "POST", origin + f"/api/config/automation/config/{key}", 200,
                                headers=headers, json={"alias": key, "triggers": [trigger], "actions": [
                                    {"action": "input_boolean.turn_on", "target": {"entity_id": target}},
                                ]})

        async def assert_triggered(hass, expected):
            if expected:
                for _ in range(40):
                    if hass.states.is_state(SWITCH, "on"):
                        break
                    await asyncio.sleep(0.1)
            assert hass.states.is_state(SWITCH, "on" if expected else "off")
            if expected:
                await hass.services.async_call("input_boolean", "turn_off", {"entity_id": SWITCH}, blocking=True)

        config = {"enabled": True, "mode_filtering": True, "mode_id": first, "mode_label": first_name}
        row = {"id": category, "label": category_name, "configuration": config, "runtime": None}
        async with core(profile, origin, service_descriptions=False) as hass:
            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            headers = {"Authorization": f"Bearer {admin['access_token']}"}
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            async with admin_socket(client, origin, admin) as ws:
                phone, sign, _, snapshot = await enroll(client, ws, origin)
                assert (await _pair(ws, "event_access", pairing_id=phone, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
            async with client.post(base + "status", **sign("status", {})) as response:
                assert response.status == 200 and response.headers["Horeveil-States"] == "1"
                stream = response.headers["Horeveil-Event-Stream-Id"]
            payload = {"event": "horeveil_state", "schema_version": 1, "stream_id": stream,
                       "installation_id": snapshot["installation_id"], "generated_at": stamp(now),
                       "phone_name": None, "forecast": None, "nap": None, "absences": None}
            await advance(hass, 1, config)
            old = registry_entry(hass, "selected_mode")
            assert registry_entry(hass, "selected_mode_name") is None
            old = er.async_get(hass).async_update_entity(old.entity_id, new_entity_id="sensor.mode_id_recette",
                                                        name="Identifiant personnalisé")
            await hass.async_block_till_done()
            for key, value in (("a05_uuid", second), ("a05_none", "none")):
                await automation(key, {"trigger": "state", "entity_id": old.entity_id, "to": value})
            assert hass.states.is_state(old.entity_id, first)

        for file in files:
            (component / file).write_bytes((_ROOT / "custom_components" / _DOMAIN / file).read_bytes())
        # Two Core lifecycles in one Python process must reload the custom integration.
        package = f"custom_components.{_DOMAIN}"
        for module in tuple(sys.modules):
            if module == package or module.startswith(package + "."):
                del sys.modules[module]
        invalidate_caches()

        async with core(profile, origin) as hass, async_playwright() as playwright:
            current = registry_entry(hass, "selected_mode")
            readable = registry_entry(hass, "selected_mode_name")
            assert (current.id, current.unique_id, current.entity_id, current.name) == (old.id, old.unique_id, old.entity_id, old.name)
            assert current.hidden_by is None and current.disabled_by is None
            assert current.original_name == ("Identifiant du mode sélectionné" if fr else "Selected mode ID")
            assert readable.device_id == current.device_id and not readable.hidden and not readable.disabled

            browser = await playwright.chromium.launch(channel=args.channel, args=["--ignore-certificate-errors"])
            context = await browser.new_context(locale=args.language, viewport={"width": 1200, "height": 830})
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin + "/") else route.abort())
            page, _ = await _open_panel(context, origin, token=admin)

            async def display(value, rendered, status, literal=None):
                state = hass.states.get(readable.entity_id)
                assert state.state == value
                assert state.attributes.get("selection_status") == status
                assert state.attributes.get("mode_name") == literal
                await page.wait_for_function("""([id, rendered]) => {
                    const hass = document.querySelector('home-assistant')?.hass;
                    const state = hass?.states[id];
                    return state && hass.formatEntityState(state) === rendered;
                }""", arg=[readable.entity_id, rendered], timeout=10000)

            await display(first_name, first_name, "named", first_name)
            await page.goto(origin + f"/config/devices/device/{readable.device_id}")
            await expect(page.get_by_text(sensor_name, exact=True).first).to_be_visible(timeout=10000)
            await expect(page.get_by_text(first_name, exact=True).first).to_be_visible()
            if target := capture("appareil"):
                await page.screenshot(path=target, animations="disabled")

            # A native category device trigger keeps its catalogue choices and mode filter.
            catalogue = {"event": "horeveil_catalog", "schema_version": 1, "stream_id": stream,
                         "installation_id": payload["installation_id"], "revision": 1, "consent_generation": 1,
                         "catalog_enabled": True, "share_names": True, "share_modes": True, "families": ["mode_changes"],
                         "categories": [{"id": category, "label": category_name}], "alarms": [],
                         "modes": [{"id": first, "category_id": category, "label": first_name},
                                   {"id": second, "category_id": category, "label": renamed}]}
            await post("catalog", catalogue)
            from custom_components.horeveil.device_trigger import async_get_trigger_capabilities, async_get_triggers

            triggers = await async_get_triggers(hass, readable.device_id)
            trigger = next(item for item in triggers if item["type"] == "mode_changed")
            capabilities = await async_get_trigger_capabilities(hass, trigger)
            selector, = capabilities["extra_fields"].schema.values()
            assert {option["value"] for option in selector.config["options"]} == {"all", f"{stream}/{first}", f"{stream}/{second}"}
            await automation("a05_native_filter", trigger | {"new_mode": f"{stream}/{second}"})
            await hass.async_block_till_done()
            for sequence, identity in enumerate((first, second), 1):
                event = synthetic_event(payload["installation_id"], stream, sequence, datetime.now(UTC),
                                        event_type="mode_changed", category_id=category, mode_id=identity,
                                        consent_generation=1)
                for key in ("alarm_id", "occurrence_id", "episode_id", "sound_started_at"):
                    del event[key]
                await post("events", event)
                await hass.async_block_till_done()
                await assert_triggered(hass, identity == second)

            await advance(hass, 2, config | {"mode_id": second, "mode_label": "Soir de recette"}, new=True)
            fresh_id = registry_entry(hass, "selected_mode", new_category)
            fresh_name = registry_entry(hass, "selected_mode_name", new_category)
            assert fresh_id.hidden_by == er.RegistryEntryHider.INTEGRATION and fresh_id.disabled_by is None
            assert not fresh_name.hidden and not fresh_name.disabled and hass.states.is_state(fresh_id.entity_id, second)
            await display("Soir de recette", "Soir de recette", "named", "Soir de recette")
            await assert_triggered(hass, True)
            changed = config | {"mode_id": second, "mode_label": renamed, "mode_filtering": False}
            await advance(hass, 3, changed, new=True)
            await display(renamed, renamed, "named", renamed)
            await assert_triggered(hass, False)
            assert hass.states.is_state(old.entity_id, second)
            filter_id = er.async_get(hass).async_get_entity_id(
                "binary_sensor", _DOMAIN, f"{entry.entry_id}/state/{stream}/{category}/state_mode_filtering",
            )
            assert hass.states.is_state(filter_id, "off")
            await show_details(page, readable.entity_id, sensor_name, renamed, capture("nom-renomme"))

            unknown = "Inconnu" if fr else "Unknown"
            unavailable = "Indisponible" if fr else "Unavailable"
            literals = (("Aucun", "Aucun"), ("none", "none"), ("unknown", unknown), ("unavailable", unavailable),
                        ("no_mode_selected", absence), ("mode_name_not_shared", anonymous))
            for revision, (literal, rendered) in enumerate(literals, 4):
                await advance(hass, revision, changed | {"mode_label": literal}, new=True)
                await display(literal, rendered, "named", literal)

            await advance(hass, 10, changed | {"mode_label": None}, share=False)
            await display("mode_name_not_shared", anonymous, "mode_name_not_shared")
            assert hass.states.get(old.entity_id).attributes["mode_name"] is None
            assert hass.states.is_state(old.entity_id, second)
            await show_details(page, readable.entity_id, sensor_name, anonymous, capture("nom-non-partage"))
            await get_instance(hass).async_block_till_done()
            history = await check_request(client, "GET", origin + f"/api/history/period/{stamp(start)}", 200,
                                          headers=headers, params={"filter_entity_id": f"{readable.entity_id},{old.entity_id}"})
            recorded = {series[0]["entity_id"]: series for series in history}
            assert {first_name, renamed, "mode_name_not_shared"} <= {state["state"] for state in recorded[readable.entity_id]}
            assert all("mode_name" not in state["attributes"] for state in recorded[old.entity_id])

            await advance(hass, 11, changed | {"mode_id": None, "mode_label": None}, share=False)
            await display("no_mode_selected", absence, "no_mode_selected")
            assert hass.states.is_state(old.entity_id, "none")
            await assert_triggered(hass, True)
            await show_details(page, readable.entity_id, sensor_name, absence, capture("aucun-mode"))
            await advance(hass, 12, None, share=False)
            await display("unavailable", unavailable, None)
            assert registry_entry(hass, "selected_mode_name").unique_id == readable.unique_id
            assert registry_entry(hass, "selected_mode").entity_id == old.entity_id
            await browser.close()

    print(f"PASS Core {version('homeassistant')} / frontend {version('home-assistant-frontend')} / {args.language}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=["fr", "en"], required=True)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    if args.captures:
        args.captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="horeveil-a05-") as directory, \
            patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
        asyncio.run(run(Path(directory), args))
