"""Exercise the signed state projection on a disposable Home Assistant Core."""

from argparse import ArgumentParser
import asyncio
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from importlib import import_module
from importlib.metadata import version
import json
from pathlib import Path
from shutil import copytree
import ssl
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.helpers import device_registry as dr, entity_registry as er
from playwright.async_api import async_playwright, expect

from real_pairing_native import check_request
from real_pairing_smoke import _DOMAIN, _ROOT, _certificate_files, _confirm_http_trial, _free_port, _open_panel, _pair, _token
from real_realtime import core, write_config
from real_storage_recovery import admin_socket, create_entry, enroll


class InstalledServiceDomains:
    """Resolve descriptions on demand in the Windows fixture without voice dependencies."""

    def get(self, domain):
        return import_module(f"homeassistant.components.{domain}")


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def occurrence(category, name, sound, target):
    return {"id": f"{uuid4()}/{sound.date()}", "category_id": category, "name": name,
            "sound_start": stamp(sound), "target_at": stamp(target)}


def draft(installation, stream, category, mode, now, *, runtime_age=0):
    target = now + timedelta(hours=2)
    return {
        "event": "horeveil_state", "schema_version": 1, "installation_id": installation, "stream_id": stream,
        "revision": 1, "consent_generation": 1, "generated_at": stamp(now - timedelta(seconds=runtime_age)),
        "scope": ["configuration", "forecast", "runtime", "absences", "labels", "phone_name"],
        "phone_name": "Cuisine 👩‍👩‍👧‍👦", "categories": [{
            "id": category, "label": "Maison",
            "configuration": {"enabled": True, "mode_filtering": True, "mode_id": mode, "mode_label": "Matin"},
            "runtime": {"ringing": True, "snoozes": [stamp(now + timedelta(minutes=m)) for m in (1, 3)]},
        }],
        "forecast": {"expires_at": stamp(now + timedelta(days=1)),
                     "window_end_exclusive": stamp(now + timedelta(days=30)), "occurrences": [
            occurrence(category, "Progressif", target - timedelta(minutes=5), target),
            occurrence(None, "Indépendant", target - timedelta(minutes=10), target - timedelta(minutes=10)),
        ]},
        "nap": {"phase": "countdown", "ends_at": stamp(now + timedelta(minutes=5))},
        "absences": {"expires_at": stamp(now + timedelta(days=2)), "periods": [
            {"id": str(uuid4()), "kind": kind, "name": name, "category_ids": [category],
             "starts_at": stamp(now + timedelta(days=start)), "ends_at": stamp(now + timedelta(days=end))}
            for kind, name, start, end in [("holiday", "Congé", -2, 1), ("rtt", "Pont", -1, 2),
                                            ("rest", "Repos", 1, 2), ("other", "Pause", 1, 3)]
        ]},
    }


async def native_automations(hass, client, origin, admin, mode, target):
    headers = {"Authorization": f"Bearer {admin['access_token']}"}
    for key, alias, trigger in (
        ("hor_mode", "Recette Horéveil · mode", {"trigger": "state", "entity_id": mode, "to": "none"}),
        ("hor_heure", "Recette Horéveil · heure", {"trigger": "time", "at": target}),
    ):
        await check_request(client, "POST", f"{origin}/api/config/automation/config/{key}", 200, headers=headers,
                            json={"alias": alias, "triggers": [trigger], "conditions": [], "actions": [
                                {"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.realtime_light"}},
                            ]})
    await hass.async_block_till_done()


async def captures(directory, channel, origin, admin, entities, calendar):
    directory.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel=channel, args=["--ignore-certificate-errors"])
        context = await browser.new_context(viewport={"width": 1320, "height": 940}, locale="fr")
        await context.route("**/*", lambda route: route.continue_()
                            if route.request.url.startswith(origin + "/") else route.abort())
        page, _ = await _open_panel(context, origin, token=admin)
        await page.goto(origin + "/calendar")
        await expect(page.get_by_text("Progressif", exact=True).first).to_be_visible(timeout=15000)
        await page.screenshot(path=directory / "calendrier-categorie.png", animations="disabled")
        for key in ("hor_mode", "hor_heure"):
            await page.goto(origin + f"/config/automation/edit/{key}")
            await expect(page.get_by_text("Recette Horéveil", exact=False).first).to_be_visible(timeout=15000)
            await page.screenshot(path=directory / f"{key}.png", animations="disabled")
        # Inspect actual states in the frontend instead of seeding dashboard values.
        await page.goto(origin + "/developer-tools/state")
        for name, entity in entities.items():
            await page.wait_for_function(
                "id => Boolean(document.querySelector('home-assistant')?.hass?.states?.[id])", arg=entity,
            )
            await page.locator("home-assistant").evaluate("""(host, entityId) =>
                host.dispatchEvent(new CustomEvent('hass-more-info', {
                    detail: {entityId}, bubbles: true, composed: true,
                }))""", entity)
            dialog = page.get_by_role("dialog")
            await expect(dialog).to_be_visible()
            await page.screenshot(path=directory / f"{name}.png", animations="disabled")
            await page.keyboard.press("Escape")
            await expect(dialog).to_be_hidden()
        await browser.close()


async def run(profile, args):
    copytree(_ROOT / "custom_components" / _DOMAIN, profile / "custom_components" / _DOMAIN)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, "fr")
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    category, mode = str(uuid4()), str(uuid4())
    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async def status(prepare):
            async with client.post(base + "status", **prepare("status", {})) as reply:
                assert reply.status == 200 and reply.headers["Horeveil-States"] == "1"
                return reply.headers.copy()

        async def post(prepare, payload, code=200, result="accepted"):
            body = await check_request(client, "POST", base + "states", code, **prepare("states", payload))
            assert body["result"] == result, body
            return body

        async with core(profile, origin, service_descriptions=args.captures is not None) as hass:
            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            entry_id = entry.entry_id

            def entity(domain, stream, key, scoped=False):
                subkey = f"{category}/" if scoped else ""
                unique = f"{entry_id}/state/{stream}/{subkey}state_{key}"
                return er.async_get(hass).async_get_entity_id(domain, _DOMAIN, unique)

            async with admin_socket(client, origin, admin) as ws:
                phones = [await enroll(client, ws, origin) for _ in range(2)]
                for phone, sign, _, _ in phones:
                    assert (await status(sign))["Horeveil-States-Access"] == "disabled"
                    assert (await _pair(ws, "event_access", pairing_id=phone, entry_id=entry_id, allow_late=False,
                                        confirmed=True))["success"]
            phone, sign, _, snapshot = phones[0]
            other, other_sign, _, other_snapshot = phones[1]
            access = await status(sign)
            assert access["Horeveil-States-Access"] == "enabled"
            stream = access["Horeveil-Event-Stream-Id"]
            other_stream = (await status(other_sign))["Horeveil-Event-Stream-Id"]
            now = datetime.now(UTC)
            state = draft(snapshot["installation_id"], stream, category, mode, now)
            state_other = draft(other_snapshot["installation_id"], other_stream, category, mode, now, runtime_age=295)
            await post(other_sign, state, 403, "installation_mismatch")
            await post(sign, state | {"scope": ["runtime"]}, 400, "invalid_state")
            await post(sign, state | {"forecast": state["forecast"] | {
                "window_end_exclusive": state["forecast"]["occurrences"][0]["sound_start"],
                "expires_at": stamp(now + timedelta(minutes=10)),
            }}, 400, "invalid_state")
            ack = await post(sign, state)
            await post(other_sign, state_other)
            assert await post(sign, state, 200, "duplicate") == ack | {"result": "duplicate"}
            await post(sign, state | {"phone_name": "Autre"}, 409, "state_revision_conflict")
            await hass.async_block_till_done()

            clock = entity("sensor", stream, "received_at")
            phone_name = entity("sensor", stream, "phone_name")
            mode_entity = entity("sensor", stream, "selected_mode", True)
            cat_enabled = entity("binary_sensor", stream, "category_enabled", True)
            filtering = entity("binary_sensor", stream, "mode_filtering", True)
            ring = entity("binary_sensor", stream, "ringing", True)
            other_ring = entity("binary_sensor", other_stream, "ringing", True)
            snooze = entity("sensor", stream, "snooze_until", True)
            nap = entity("binary_sensor", stream, "nap")
            phone_target = entity("sensor", stream, "next_target")
            phone_next = entity("sensor", stream, "next_name")
            phone_category = entity("sensor", stream, "next_category")
            sound = entity("sensor", stream, "next_sound", True)
            target = entity("sensor", stream, "next_target", True)
            absence = entity("binary_sensor", stream, "absence")
            next_absence = entity("sensor", stream, "next_absence")
            calendar = entity("calendar", stream, "category_calendar", True)
            assert hass.states.get(mode_entity).attributes["mode_name"] == "Matin"
            assert hass.states.is_state(mode_entity, mode)
            assert hass.states.is_state(cat_enabled, "on") and hass.states.is_state(filtering, "on")
            assert hass.states.is_state(ring, "on") and hass.states.is_state(nap, "on")
            assert hass.states.get(snooze).attributes["pending_deadlines"] == 2
            assert hass.states.is_state(phone_next, "Indépendant")
            assert hass.states.is_state(phone_category, "Sans catégorie")
            assert hass.states.get(phone_target).state < hass.states.get(sound).state < hass.states.get(target).state
            assert {row["kind"] for row in hass.states.get(absence).attributes["periods"]} == {"holiday", "rtt"}
            assert len(hass.states.get(next_absence).attributes["periods"]) == 2
            assert hass.states.is_state(calendar, "off")
            results = await hass.services.async_call("calendar", "get_events", {
                "entity_id": calendar, "start_date_time": now.isoformat(),
                "end_date_time": (now + timedelta(days=1)).isoformat(),
            }, blocking=True, return_response=True)
            assert [event["summary"] for event in results[calendar]["events"]] == ["Progressif"], results
            assert er.async_get(hass).async_get(other_ring).device_id != er.async_get(hass).async_get(ring).device_id
            phone_device = er.async_get(hass).async_get(phone_name).device_id
            registry = dr.async_get(hass)
            registry.async_update_device(phone_device, name_by_user="Nom dans HA")
            await hass.async_block_till_done()
            assert hass.states.is_state(phone_name, "Nom dans HA")
            # A different revision may carry a renamed mode and a removed phone name.
            state2 = state | {"revision": 2, "consent_generation": 2,
                              "scope": [group for group in state["scope"] if group != "phone_name"], "phone_name": None}
            row = state["categories"][0]
            state2["categories"] = [row | {"configuration": row["configuration"] | {
                "enabled": False, "mode_filtering": False, "mode_label": "Lever",
            }}]
            await post(sign, state2 | {"consent_generation": 1}, 409, "state_consent_generation_conflict")
            await post(sign, state2)
            await post(sign, state, 409, "state_revision_old")
            await hass.async_block_till_done()
            assert hass.states.is_state(phone_name, "Nom dans HA")
            assert "Cuisine" not in registry.async_get(phone_device).name
            assert entity("sensor", stream, "selected_mode", True) == mode_entity
            assert hass.states.is_state(mode_entity, mode)
            assert hass.states.get(mode_entity).attributes["mode_name"] == "Lever"
            assert hass.states.is_state(cat_enabled, "off") and hass.states.is_state(filtering, "off")
            for _ in range(60):
                if hass.states.is_state(other_ring, "unavailable"):
                    break
                await asyncio.sleep(0.1)
            assert hass.states.is_state(other_ring, "unavailable"), hass.states.get(other_ring)
            assert hass.states.is_state(ring, "on") and hass.states.is_state(calendar, "off")

            await native_automations(hass, client, origin, admin, mode_entity, phone_target)
            pilot = "input_boolean.realtime_light"
            assert hass.states.is_state(pilot, "off")
            row = state2["categories"][0]
            config = row["configuration"] | {"mode_id": None, "mode_label": None}
            mode_change = state2 | {"revision": 3, "categories": [row | {"configuration": config}]}
            await post(sign, mode_change)
            await hass.async_block_till_done()
            for _ in range(40):
                if hass.states.is_state(pilot, "on"):
                    break
                await asyncio.sleep(0.1)
            assert hass.states.is_state(pilot, "on"), "Native mode automation did not run"
            await hass.services.async_call("input_boolean", "turn_off", {"entity_id": pilot}, blocking=True)
            imminent = datetime.now(UTC) + timedelta(seconds=8)
            fast_alarm = occurrence(None, "Essai heure", imminent - timedelta(seconds=2), imminent)
            state2 = state2 | {"revision": 4, "forecast": state2["forecast"] | {
                "occurrences": [fast_alarm, *state2["forecast"]["occurrences"]],
            }}
            await post(sign, state2)
            for _ in range(140):
                if hass.states.is_state(pilot, "on"):
                    break
                await asyncio.sleep(0.1)
            assert hass.states.is_state(pilot, "on"), "Native time automation did not run"
            for _ in range(25):
                if hass.states.is_state(phone_next, "Indépendant"):
                    break
                await asyncio.sleep(0.1)
            assert hass.states.is_state(phone_next, "Indépendant")
            assert hass.states.is_state(mode_entity, mode)
            first_received = hass.states.get(clock).state
            print(f"Core {version('homeassistant')} · mode and timestamp automations passed", flush=True)
            if args.captures is not None:
                await captures(args.captures, args.channel, origin, admin,
                               {"prochain-reveil": phone_target, "sonnerie-perimee": other_ring}, calendar)

        async with core(profile, origin, service_descriptions=args.captures is not None) as hass:
            assert hass.states.is_state(clock, first_received)
            assert hass.states.is_state(mode_entity, mode)
            assert hass.states.is_state(other_ring, "unavailable")
            assert (await status(sign))["Horeveil-States-Revision"] == "4"
            revoked = state2 | {"revision": 5, "consent_generation": 3, "scope": [], "categories": [],
                                "forecast": None, "nap": None, "absences": None}
            await post(sign, revoked)
            body_path = profile / ".cache" / f"horeveil.states_{phone}"
            body_path.unlink()
            lost = await status(sign)
            assert lost["Horeveil-States-Status"] == "missing" and lost["Horeveil-States-Revision"] == "5"
            await post(sign, state2, 409, "state_revision_old")
            await post(sign, revoked, 200, "restored")
            await hass.async_block_till_done()
            assert hass.states.get(mode_entity) is None or hass.states.is_state(mode_entity, "unavailable")
            assert hass.states.is_state(other_ring, "unavailable")
            await post(sign, state2 | {"revision": 6, "consent_generation": 4})
            await hass.async_block_till_done()
            assert hass.states.is_state(mode_entity, mode), hass.states.get(mode_entity)
            async with admin_socket(client, origin, admin) as ws:
                assert (await _pair(ws, "revoke", pairing_id=phone, confirmed=True))["success"]
            assert not (profile / ".cache" / f"horeveil.states_{phone}").exists()
            assert (profile / ".cache" / f"horeveil.states_{other}").exists()
            # Simulate the missing grant and state guard with only the event guard left.
            grants_path = profile / ".cache" / "horeveil.realtime"
            grants = json.loads(grants_path.read_text(encoding="utf-8"))
            grants["data"]["grants"].pop(other)
            grants_path.write_text(json.dumps(grants), encoding="utf-8")
            (profile / ".cache" / f"horeveil.states_guard_{other}").unlink()
            async with admin_socket(client, origin, admin) as ws:
                assert (await _pair(ws, "revoke", pairing_id=other, confirmed=True))["success"]
            await hass.async_block_till_done()
            other_name = entity("sensor", other_stream, "phone_name")
            assert hass.states.get(other_name) is None or hass.states.is_state(other_name, "unavailable")
            assert not (profile / ".cache" / f"horeveil.states_{other}").exists()
    print(f"Core {version('homeassistant')} · signed states, isolation, freshness, calendar, restore and revocation passed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    descriptions = (patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains())
                    if args.captures is not None else nullcontext())
    with TemporaryDirectory(prefix="states-", dir=_ROOT / ".venv" / "qualification") as directory:
        with descriptions:
            asyncio.run(run(Path(directory), args))
