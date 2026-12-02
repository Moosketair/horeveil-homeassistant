"""Disposable Core and browser qualification of the actual Horéveil event path."""

from argparse import ArgumentParser
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
import re
from shutil import copytree
import ssl
from tempfile import TemporaryDirectory
from time import monotonic

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant import bootstrap, loader
from homeassistant.components.onboarding.const import STEPS
from homeassistant.config import async_hass_config_yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.helpers.storage import Store
from playwright.async_api import async_playwright, expect
import yaml

from real_pairing_native import check_request
from real_pairing_smoke import _DOMAIN, _ROOT, _certificate_files, _confirm_http_trial, _free_port, _open_panel, _token
from real_storage_recovery import admin_socket, create_entry, enroll, quarantine_clock
from realtime_fixture import synthetic_event

LIGHT = "light.lumiere_de_recette"
SWITCH = "input_boolean.realtime_light"
ALIAS = "Recette Horéveil"


@asynccontextmanager
async def core(profile, origin, *, service_descriptions=True):
    hass = HomeAssistant(str(profile))
    loader.async_setup(hass)
    try:
        await Store(hass, 4, "onboarding", private=True).async_save({"done": list(STEPS)})
        config = await async_hass_config_yaml(hass)
        assert await bootstrap.async_from_config_dict(config, hass) is hass
        await hass.async_start()
        await hass.async_block_till_done()
        assert hass.http.server_port == int(origin.rsplit(":", 1)[1])
        if service_descriptions:
            await async_get_all_descriptions(hass)
        yield hass
    finally:
        await hass.async_stop(force=True)


def write_config(profile, origin, language):
    config = {
        "homeassistant": {"internal_url": origin, "time_zone": "UTC", "language": language},
        "http": {"server_host": ["127.0.0.1"], "server_port": int(origin.rsplit(":", 1)[1]),
                 "ssl_certificate": str(profile / "serveur.pem"), "ssl_key": str(profile / "serveur.key")},
        "frontend": {}, "config": {}, "lovelace": {}, "recorder": {}, "horeveil": {},
        "input_boolean": {"realtime_light": {"initial": False}},
        "template": [{"light": [{
            "name": "Lumière de recette", "unique_id": "horeveil_realtime_fixture_light",
            "state": "{{ is_state('input_boolean.realtime_light', 'on') }}",
            "turn_on": [{"action": "input_boolean.turn_on", "target": {"entity_id": SWITCH}}],
            "turn_off": [{"action": "input_boolean.turn_off", "target": {"entity_id": SWITCH}}],
        }]}],
    }
    (profile / "configuration.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True) + "automation: !include automations.yaml\n", encoding="utf-8",
    )
    (profile / "automations.yaml").write_text("[]\n", encoding="utf-8")


async def add_automation(page, origin, language, screenshot):
    async def click(pattern):
        await page.get_by_text(pattern, exact=True).last.click(timeout=5000)

    fr = language == "fr"
    await page.goto(origin + "/config/automation/dashboard")
    await click("Créer une automatisation" if fr else "Create automation")
    await page.locator("ha-dialog-new-automation ha-list-item").first.click()
    await click("Ajouter un déclencheur" if fr else "Add trigger")
    picker = page.locator("add-automation-element-dialog")
    query = picker.locator("ha-input-search input")
    event_name = "Événements Horéveil" if fr else "Horéveil events"
    await query.fill(event_name)
    await picker.locator("ha-automation-add-search").get_by_text(event_name, exact=False).first.click()
    await picker.get_by_role("button", name=re.compile(r"^(Un événement a été reçu|Event received)")).click()
    await page.locator("ha-selector-state ha-generic-picker").first.click()
    await click("Arrêt volontaire" if fr else "Alarm dismissed")
    if screenshot:
        await page.screenshot(path=screenshot / "declencheur.png", animations="disabled")
    await click("Ajouter une action" if fr else "Add action")
    await query.fill("Lumière de recette")
    await picker.locator("ha-automation-add-search").get_by_text("Lumière de recette", exact=False).first.click()
    await picker.get_by_role("button", name=re.compile(r"^(Allumer|Turn on)")).first.click()
    if screenshot:
        await page.screenshot(path=screenshot / "editeur.png", animations="disabled")
    save = "Enregistrer" if fr else "Save"
    await page.get_by_role("button", name=save, exact=True).click()
    dialog = page.locator("ha-dialog-automation-save")
    await dialog.locator("ha-input input").fill(ALIAS)
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and "/api/config/automation/config/" in response.url) as saved:
        await dialog.locator("ha-button[slot='primaryAction']").click()
    response = await saved.value
    assert response.ok, (response.status, await response.text())
    await expect(dialog).to_be_hidden()
    await page.wait_for_url(re.compile(r"/config/automation/edit/"))


async def run(profile, args):
    copytree(_ROOT / "custom_components" / _DOMAIN, profile / "custom_components" / _DOMAIN)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, args.language)
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    screenshots = args.screenshots
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async with core(profile, origin) as hass:
            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            entry_id = entry.entry_id
            entity = entity_registry.async_get(hass).async_get_entity_id("event", _DOMAIN, f"{entry_id}_realtime")
            assert hass.states.get(entity).state == "unknown"
            async with admin_socket(client, origin, admin) as ws:
                phone, prepare, calendar_url, snapshot = await enroll(client, ws, origin)

            async def event_status():
                async with client.post(base + "status", **prepare("status", {})) as response:
                    assert response.status == 200 and response.headers["Horeveil-Events"] == "1"
                    return response.headers["Horeveil-Events-Access"], response.headers.get("Horeveil-Event-Stream-Id")

            async def publish(body, expected, status=200):
                result = await check_request(client, "POST", base + "events", status, **prepare("events", body))
                assert result == {"result": expected}, result

            assert await event_status() == ("disabled", None)
            await check_request(client, "POST", calendar_url, 403, **prepare("calendar", snapshot))
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(channel=args.channel, args=["--ignore-certificate-errors"])
                context = await browser.new_context(viewport={"width": 1280, "height": 960}, locale=args.language)

                async def local_only(route):
                    if route.request.url.startswith(origin + "/"):
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", local_only)
                page, panel = await _open_panel(context, origin, token=admin)
                page.set_default_timeout(10000)
                destination = panel.get_by_role("combobox", name="Destination des événements", exact=False)
                late = panel.get_by_role("checkbox", name="Accepter les événements tardifs")
                await expect(destination).to_have_value("")
                await expect(late).not_to_be_checked()
                await expect(late).to_be_disabled()
                await destination.select_option(entry_id)
                await panel.get_by_role("button", name="Enregistrer la réception").click()
                await panel.get_by_role("button", name="Confirmer", exact=True).click()
                await expect(panel.get_by_text("La réception des événements a été mise à jour", exact=False)).to_be_visible()
                if screenshots:
                    await page.screenshot(path=screenshots / "autorisation.png", animations="disabled")
                access, stream = await event_status()
                assert access == "enabled" and stream
                try:
                    await add_automation(page, origin, args.language, screenshots)
                except Exception:
                    if screenshots:
                        await page.screenshot(path=screenshots / "diagnostic.png", animations="disabled")
                    raise

                await hass.async_block_till_done()
                config, = yaml.safe_load((profile / "automations.yaml").read_text("utf-8"))
                assert config["alias"] == ALIAS
                trigger, = config["triggers"]
                assert trigger["trigger"] == "event.received" and trigger["options"]["event_type"] == ["alarm_dismissed"]
                assert entity in str(trigger["target"])
                assert LIGHT in str(config["actions"])
                print(f"Core {version('homeassistant')} · {args.language}: automation saved by editor", flush=True)

                async def light(state):
                    for _ in range(30):
                        if hass.states.is_state(LIGHT, state):
                            return
                        await asyncio.sleep(0.05)
                    raise AssertionError(f"Fixture light expected {state}")

                async def turn_off():
                    await hass.services.async_call("light", "turn_off", {"entity_id": LIGHT}, blocking=True)
                    await light("off")

                await light("off")
                bodies = []
                previous_state = None
                for sequence in (1, 2):
                    body = synthetic_event(snapshot["installation_id"], stream, sequence, datetime.now(UTC))
                    bodies.append(body)
                    sent = monotonic()
                    await publish(body, "accepted")
                    await light("on")
                    state = hass.states.get(entity)
                    assert state.attributes["occurred_at"] == body["occurred_at"]
                    assert state.attributes["delivery"] == "normal"
                    assert previous_state is None or state.state > previous_state
                    previous_state = state.state
                    print(f"Light activation {sequence}: {(monotonic() - sent)*1000:.0f} ms (local fixture)", flush=True)
                    if screenshots and sequence == 2:
                        await page.wait_for_function(
                            "id => document.querySelector('home-assistant')?.hass?.states[id]?.state === 'on'", arg=LIGHT,
                        )
                        await page.locator("home-assistant").evaluate("""(host, entityId) => {
                            host.dispatchEvent(new CustomEvent('hass-more-info', {
                                detail: {entityId}, bubbles: true, composed: true,
                            }));
                        }""", LIGHT)
                        details = page.locator("ha-more-info-dialog more-info-light ha-more-info-state-header")
                        await expect(details).to_be_visible()
                        await page.screenshot(path=screenshots / "lumiere.png", animations="disabled")
                    await turn_off()
                await publish(body, "duplicate")
                await hass.async_block_till_done()
                await light("off")
                hass.config_entries.async_update_entry(entry, title="Réception de recette renommée")
                await hass.config_entries.async_reload(entry_id)
                await hass.async_block_till_done()
                assert entity_registry.async_get(hass).async_get_entity_id("event", _DOMAIN, f"{entry_id}_realtime") == entity
                assert hass.states.get(entity).state == "unknown" and await event_status() == ("enabled", stream)
                await publish(body, "duplicate")
                await hass.async_block_till_done()
                await light("off")
                await browser.close()

        async with core(profile, origin) as hass:
            assert hass.states.get(entity).state == "unknown"
            assert await event_status() == ("enabled", stream)
            await publish(bodies[0], "duplicate")
            await publish(bodies[1], "duplicate")
            await hass.async_block_till_done()
            assert hass.states.is_state(LIGHT, "off")
            third = synthetic_event(snapshot["installation_id"], stream, 3, datetime.now(UTC))
            await publish(third, "accepted")
            await hass.async_block_till_done()
            assert hass.states.is_state(LIGHT, "on")
            store = profile / ".cache" / "horeveil.realtime"
            saved = store.read_bytes()
            store.write_bytes(b"{")
            fourth = synthetic_event(snapshot["installation_id"], stream, 4, datetime.now(UTC))
            with quarantine_clock():
                await publish(fourth, "event_storage_unavailable", 503)
            assert not store.exists() and list(store.parent.glob(store.name + ".corrupt.*"))
            await publish(fourth, "event_storage_unavailable", 503)
            assert await event_status() == ("unavailable", None)
            store.write_bytes(saved)
            await publish(third, "duplicate")
            assert (await check_request(client, "POST", calendar_url, 403, **prepare("calendar", snapshot)))["result"] == "source_not_authorized"
        print("Reload, Core restart, duplicate suppression, quarantine, and restoration verified.", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("fr", "en"), required=True)
    parser.add_argument("--channel", help="Use an installed Playwright browser channel")
    parser.add_argument("--screenshots", type=Path)
    with TemporaryDirectory(prefix="horeveil-realtime-", dir=_ROOT / ".venv" / "qualification") as directory:
        asyncio.run(run(Path(directory), parser.parse_args()))
