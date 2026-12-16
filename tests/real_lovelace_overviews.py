"""Qualify the four Horéveil cards against two locally signed phone projections."""
import argparse
import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
import json
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.components.recorder import get_instance
from playwright.async_api import async_playwright, expect
from real_automation_ux import install_candidate
from real_lovelace import check_history
from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _free_port, _open_panel, _pair, _token, _ws
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft, stamp
from real_storage_recovery import admin_socket, create_entry, enroll

DASHBOARD = "test-horeveil"
CARDS = ("horeveil-next-alarm", "horeveil-my-alarms", "horeveil-planning", "horeveil-summary")
CLOCK, ALARMS, PLAN, SUMMARY = CARDS
LABELS = {
    "fr": {
        "save": "Enregistrer", "done": "Terminer", "shown": "Informations affichées",
        "edit": "Modifier le tableau de bord",
        "category": "Catégorie", "phone": "Téléphone", "empty": "Aucune occurrence",
        "unknown": "Prochaine occurrence inconnue", "partial": "Couverture partielle ou inconnue",
        "activation": "Activation individuelle inconnue", "expired": "Prévision périmée",
        "unavailable": "Données indisponibles", "withdrawn": "Partage des prévisions désactivé",
        "selection": "réveils sélectionnés", "known": "Occurrences connues",
        "planned": "Occurrences prévues",
    },
    "en": {
        "save": "Save", "done": "Done", "shown": "Displayed information",
        "edit": "Edit dashboard",
        "category": "Category", "phone": "Phone", "empty": "No occurrences",
        "unknown": "Next occurrence unknown", "partial": "Partial or unknown coverage",
        "activation": "Individual activation unknown", "expired": "Forecast expired",
        "unavailable": "Data unavailable", "withdrawn": "Forecast sharing is off",
        "selection": "selected alarms", "known": "Known occurrences", "planned": "Scheduled occurrences",
    },
}


def phone_payload(installation, stream, bedroom, workshop, common_alarm, empty_alarm, now, index):
    tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    data = draft(installation, stream, bedroom, str(uuid4()), now)
    data.update(schema_version=2, phone_name=("Chambre", "Atelier")[index])
    data["categories"].append(
        {"id": workshop, "label": "Autre catégorie", "configuration": None, "runtime": None}
    )
    data["categories"][0]["label"] = ("Maison", "Travail")[index]
    names = (("Lever en douceur", "Levée tôt"), ("Réveil atelier", "Départ atelier"))[index]
    data["forecast"]["occurrences"] = [
        {"id": f"{common_alarm}/{(tomorrow+timedelta(days=offset)).date()}",
         "category_id": bedroom, "name": names[0],
         "sound_start": stamp(tomorrow + timedelta(days=offset, hours=hour)),
         "target_at": stamp(tomorrow + timedelta(days=offset, hours=hour, minutes=5))}
        for offset, hour in ((0, 7), (1, 8))
    ]
    sibling_id = str(uuid4())
    data["forecast"]["occurrences"].append(
        {"id": f"{sibling_id}/{tomorrow.date()}", "category_id": workshop, "name": names[1],
         "sound_start": stamp(tomorrow + timedelta(hours=9)), "target_at": stamp(tomorrow + timedelta(hours=9))}
    )
    data["forecast_targets"] = {"coverage": {"sources": [
        {"category_id": identity, "complete_from": stamp(now)} for identity in (bedroom, workshop, None)
    ]}, "references": []}
    catalog = {
        "event": "horeveil_catalog", "schema_version": 1, "installation_id": installation,
        "stream_id": stream, "revision": 1, "consent_generation": 1, "catalog_enabled": True,
        "share_names": True, "share_modes": False, "families": ["ringing"],
        "categories": [{"id": item["id"], "label": item["label"]} for item in data["categories"]],
        "alarms": [
            {"id": common_alarm, "category_id": bedroom, "label": names[0]},
            {"id": sibling_id, "category_id": workshop, "label": names[1]},
            {"id": empty_alarm, "category_id": bedroom, "label": ("Lecture", "Contrôle atelier")[index]},
        ],
        "modes": [],
    }
    return data, catalog


def card_config(entity):
    configs = {card: {"type": f"custom:{card}", "entity": entity} for card in CARDS}
    configs[PLAN].update(horizon="3", show={"category": True, "first_sound": True})
    return configs


def dashboard_configs(fixtures, category, known_alarm):
    a, b = [card_config(fixture["entity"]) for fixture in fixtures]
    filtered = {**a[PLAN], "category": category, "alarms": [known_alarm]}
    return {"views": [
        {"title": "Chambre", "path": "sections", "type": "sections", "sections": [
            {"type": "grid", "cards": list(a.values())},
        ]},
        {"title": "Chambre · Masonry", "path": "masonry", "type": "masonry", "cards": list(a.values())},
        {"title": "Atelier", "path": "atelier", "type": "masonry", "cards": list(b.values())},
        {"title": "Filtres", "path": "filtres", "type": "sections", "sections": [
            {"type": "grid", "cards": [filtered, {**a[SUMMARY], "category": category, "alarms": [known_alarm]}]},
        ]},
    ]}


async def verify_counts(page, count, label):
    summary = page.locator(SUMMARY)
    await expect(summary.locator(".measure")).to_have_text(str(count))
    if label:
        await expect(summary.get_by_text(label,exact=True)).to_be_visible()


async def verify_matrix(page, origin, folder, prefix):
    for view in ("sections", "masonry"):
        await page.goto(f"{origin}/{DASHBOARD}/{view}")
        await page.locator("#ha-launch-screen").wait_for(state="detached")
        for width in (390, 900, 1360):
            await page.set_viewport_size({"width": width, "height": 1000})
            for scheme, dark in (("light", False), ("dark", True)):
                await page.emulate_media(color_scheme=scheme)
                await page.wait_for_function(
                    'dark => document.querySelector("home-assistant")?.hass?.themes?.darkMode === dark',
                    arg=dark,
                )
                for tag in CARDS:
                    card = page.locator(tag)
                    await expect(card).to_be_visible(timeout=15_000)
                    fits = await card.locator("ha-card").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    assert fits, (view, width, scheme, tag)
                    if view == "sections" and width == 1360:
                        await card.screenshot(path=folder / f"{prefix}-{tag}-{scheme}.png", animations="disabled")
    await page.emulate_media(color_scheme="light")


async def verify_editors(page, origin, folder, prefix, labels):
    base = f"{origin}/{DASHBOARD}/sections"
    await page.goto(base)
    await page.get_by_role("button", name=labels["edit"], exact=True).click()
    for index, tag in enumerate(CARDS[1:], 1):
        await expect(page.locator(tag)).to_be_visible(timeout=15_000)
        await page.get_by_role("button", name="Edit card", exact=True).nth(index).press("Enter")
        editor = page.locator(f"{tag}-editor")
        await expect(editor).to_be_visible(timeout=15_000)
        dialog = page.locator("hui-dialog-edit-card")
        preview = dialog.locator(tag)
        await expect(preview.locator("ha-card")).to_be_visible()
        title = f"Recette {tag.removeprefix('horeveil-')}"
        text = editor.locator("ha-selector-text input").first
        await text.fill("Titre transitoire")
        await expect(preview.get_by_text("Titre transitoire",exact=True)).to_be_visible()
        await text.fill(title)
        await expect(preview.get_by_text(title,exact=True)).to_be_visible()
        label = labels["phone"] if tag == SUMMARY else labels["category"]
        content = "Chambre" if tag == SUMMARY else "Maison"
        await expect(preview.get_by_text(content,exact=True).first).to_be_visible()
        await editor.get_by_text(labels["shown"],exact=True).click()
        toggle = editor.locator("ha-selector-boolean").filter(has_text=label).locator("ha-switch")
        await toggle.click()
        await expect(preview.get_by_text(content,exact=True)).to_have_count(0)
        await toggle.evaluate("el => el.scrollIntoView({block:'center'})")
        await page.screenshot(path=folder / f"{prefix}-{tag}-editeur.png",animations="disabled")
        await dialog.get_by_role("button", name=labels["save"], exact=True).click()
        await expect(editor).to_have_count(0)
    await page.get_by_role("button", name=labels["done"], exact=True).click()
    await page.reload()
    await page.get_by_role("button", name=labels["edit"], exact=True).click()
    for index, tag in enumerate(CARDS[1:], 1):
        editor = page.locator(f"{tag}-editor")
        title = f"Recette {tag.removeprefix('horeveil-')}"
        content = "Chambre" if tag == SUMMARY else "Maison"
        await expect(page.locator(tag).get_by_text(title,exact=True)).to_be_visible(timeout=15_000)
        await expect(page.locator(tag).get_by_text(content,exact=True)).to_have_count(0)
        await page.get_by_role("button", name="Edit card", exact=True).nth(index).press("Enter")
        await expect(editor.locator("ha-selector-text input").first).to_have_value(title)
        await page.keyboard.press("Escape")
        await expect(editor).to_have_count(0)
    await page.get_by_role("button", name=labels["done"], exact=True).click()


async def verify_states(page, origin, folder, prefix, labels, fixtures, submit, mark_phase):
    alarms, planning = page.locator(ALARMS), page.locator(PLAN)
    await expect(alarms.get_by_text("Lecture",exact=True)).to_be_visible(timeout=15_000)
    await expect(alarms.get_by_text(labels["activation"],exact=True)).to_be_visible()
    await expect(alarms.get_by_text(labels["empty"],exact=False)).to_be_visible()
    await expect(planning.get_by_text("Lever en douceur",exact=True)).to_have_count(2)
    await expect(planning.get_by_text("Levée tôt",exact=True)).to_be_visible()
    assert await planning.locator("section time").evaluate_all(
        "nodes => nodes.map(node => node.dateTime).join() === nodes.map(node => node.dateTime).sort().join()"
    )
    await verify_counts(page, 2, labels["planned"])
    await page.get_by_role("tab", name="Filtres", exact=True).click()
    await expect(planning.locator("time")).to_have_count(2)
    await expect(planning.get_by_text("Levée tôt",exact=True)).to_have_count(0)
    await verify_counts(page, 1, None)
    await page.get_by_role("tab", name="Atelier", exact=True).click()
    await expect(alarms.get_by_text("Réveil atelier",exact=True)).to_be_visible()
    await expect(alarms.get_by_text("Lever en douceur",exact=True)).to_have_count(0)
    await expect(alarms.get_by_text("Contrôle atelier",exact=True)).to_be_visible()
    await page.get_by_role("tab", name="Chambre", exact=True).click()
    sign, original, catalog = (fixtures[0][key] for key in ("sign", "states", "catalog"))
    partial = deepcopy(original)
    partial["revision"] = 2
    partial["forecast_targets"]["coverage"]["sources"][0]["complete_from"] = None
    await submit("states",sign,partial)
    await expect(alarms.get_by_text(labels["unknown"],exact=True)).to_be_visible()
    await expect(planning.get_by_text(labels["partial"],exact=True).first).to_be_visible()
    await verify_counts(page, 2, labels["known"])
    await page.screenshot(path=folder / f"{prefix}-couverture-partielle.png",animations="disabled")
    drop = deepcopy(catalog)
    drop.update(revision=2,consent_generation=2,alarms=catalog["alarms"][:2])
    await submit("catalog",sign,drop)
    await expect(alarms.get_by_text("Lecture",exact=True)).to_have_count(0)
    await expect(alarms.get_by_text("Lever en douceur",exact=True)).to_be_visible()
    previous = datetime.now(UTC) - timedelta(minutes=1)
    expired = deepcopy(original)
    expired.update(revision=3,generated_at=stamp(previous))
    expired["forecast"]["expires_at"] = stamp(previous + timedelta(seconds=10))
    for src in expired["forecast_targets"]["coverage"]["sources"]:
        src["complete_from"] = stamp(previous)
    await submit("states",sign,expired)
    for tag in CARDS:
        await expect(page.locator(tag).get_by_text(labels["expired"],exact=True)).to_be_visible()
    await page.screenshot(path=folder / f"{prefix}-expiration.png",animations="disabled")
    await submit("states",sign,original | {"revision": 4})
    await expect(alarms.get_by_text("Lever en douceur",exact=True)).to_be_visible()
    # Native Core coalesces device_registry_updated events for 500 ms.
    # Finish that refresh from the expiration/restore before the separate outage.
    await page.wait_for_timeout(750)
    # Drain native request/reply traffic before taking the subscription offline.
    # This leaves the active event subscriptions in place for reconnection.
    await page.wait_for_function("""() => {
        const connection = document.querySelector("home-assistant")?.hass?.connection;
        return connection?.connected && [...connection.commands.values()].every(item => "subscribe" in item);
    }""")
    mark_phase("coupure WebSocket")
    await page.locator("home-assistant").evaluate("""el => {
        const connection = el.hass.connection;
        const send = connection.sendMessagePromise;
        connection.sendMessagePromise = function (message, ...args) {
            if (!this.connected) {
                console.info("horeveil test rejection trace", message.type, new Error().stack);
            }
            return send.call(this, message, ...args);
        };
        connection.suspendReconnectUntil(new Promise(resolve => { window.resumeFixture = resolve; }));
        connection.suspend();
    }""")
    for tag in CARDS:
        await expect(page.locator(tag).get_by_text(labels["unavailable"],exact=True)).to_be_visible()
    await page.screenshot(path=folder / f"{prefix}-indisponible.png",animations="disabled")
    withdrawn = original | {
        "revision": 5, "consent_generation": 2, "scope": ["phone_name"], "categories": [],
        "forecast": None, "forecast_targets": {"coverage": None, "references": []},
        "phone_name": None, "nap": None, "absences": None,
    }
    await submit("states",sign,withdrawn)
    mark_phase("reprise WebSocket")
    await page.evaluate("window.resumeFixture()")
    for tag in CARDS:
        await expect(page.locator(tag).get_by_text(labels["withdrawn"],exact=True)).to_be_visible(timeout=30_000)
        await expect(page.locator(tag).get_by_text("Lever en douceur",exact=True)).to_have_count(0)
    await page.screenshot(path=folder / f"{prefix}-retrait.png",animations="disabled")
    mark_phase("rechargement")
    await page.reload()
    try:
        await expect(alarms.get_by_text(labels["withdrawn"],exact=True)).to_be_visible(timeout=15_000)
    except AssertionError:
        print("Rechargement", await page.evaluate("""tags => ({
            definitions: tags.map(tag => [tag,Boolean(customElements.get(tag))]),
            assets: performance.getEntriesByType("resource")
                .filter(entry => entry.name.includes("/horeveil-assets/"))
                .map(entry => [new URL(entry.name).pathname,entry.responseStatus]),
        })""", CARDS),flush=True)
        raise
    await page.get_by_role("tab", name="Atelier", exact=True).click()
    await expect(alarms.get_by_text("Réveil atelier",exact=True)).to_be_visible()


async def run(profile, folder, language):
    install_candidate(profile)
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, language)
    ssl_context = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    async with core(profile, origin) as hass, ClientSession(
        connector=TCPConnector(ssl=ssl_context, resolver=ThreadedResolver()),
    ) as client, async_playwright() as pw:
        admin = await _token(hass, "Recette locale", origin, administrator=True)
        await _confirm_http_trial(client, origin, admin)
        entry = await create_entry(hass)

        async def submit(operation, sign, data):
            ack = await check_request(client,"POST",base+operation,200,**sign(operation,data))
            assert ack["result"] == "accepted", (operation, ack.get("result"))
            await hass.async_block_till_done()

        shared = tuple(str(uuid4()) for _ in range(4))
        fixtures = []
        async with admin_socket(client, origin, admin) as ws:
            for index in range(2):
                phone, sign, _, calendar = await enroll(client, ws, origin)
                assert (await _pair(ws,"event_access",pairing_id=phone,entry_id=entry.entry_id,
                                    allow_late=False,confirmed=True))["success"]
                async with client.post(base+"status", **sign("status", {})) as response:
                    stream = response.headers["Horeveil-Event-Stream-Id"]
                states, catalog = phone_payload(calendar["installation_id"],stream,*shared,datetime.now(UTC),index)
                await submit("states",sign,states)
                await submit("catalog",sign,catalog)
                entity = next(state for state in hass.states.async_all("sensor")
                              if state.attributes.get("horeveil_card_schema") == 1
                              and state.attributes.get("phone_name") == states["phone_name"])
                assert len(entity.attributes["alarms"]) == 3
                fixtures.append({"sign": sign, "states": states, "catalog": catalog, "entity": entity.entity_id})
            for op, data in [
                ("lovelace/dashboards/create", {"title":"Horéveil Recette", "url_path":DASHBOARD, "mode":"storage"}),
                ("lovelace/config/save", {"url_path":DASHBOARD, "config":dashboard_configs(fixtures,shared[0],shared[2])}),
            ]:
                result = await _ws(ws,op,**data)
                assert result["success"], result.get("error")

        async with await pw.chromium.launch(channel="chrome",args=["--ignore-certificate-errors"]) as browser:
            context = await browser.new_context(locale=language,viewport={"width":1360,"height":1000},
                                                ignore_https_errors=True)
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin+"/") else route.abort())
            errors = []
            phase = "chargement"

            def mark_phase(label):
                nonlocal phase
                phase = label

            def observe(page):
                def report(error):
                    errors.append((phase, str(error)))
                    print("JavaScript", phase, error, flush=True)

                page.on("pageerror", report)
                page.on("console", lambda message: print(phase, message.text, flush=True)
                        if message.text.startswith(("horeveil test rejection","Failed to load extra module")) else None)

                def wire(socket):
                    pending = {}

                    def sent(payload):
                        message = json.loads(payload)
                        if "id" in message:
                            pending[message["id"]] = message["type"]

                    def received(payload):
                        batch = json.loads(payload)
                        for item in batch if isinstance(batch,list) else [batch]:
                            if item.get("type") == "result":
                                command = pending.pop(item["id"],None)
                                if item.get("success") is False:
                                    print("WebSocket",phase,command,item.get("error",{}).get("code"),flush=True)

                    socket.on("framesent",sent)
                    socket.on("framereceived",received)
                    socket.on("close",lambda: print("WebSocket",phase,"requêtes en cours:",
                                                     sorted(pending.values()),flush=True)
                              if phase in ("coupure WebSocket","reprise WebSocket") and pending else None)

                page.on("websocket",wire)

            context.on("page", observe)
            await context.add_init_script("""window.addEventListener("unhandledrejection", ({reason}) => {
                if (!(reason instanceof Error)) {
                    console.info("horeveil test rejection", JSON.stringify(reason));
                }
            });""")
            page, _ = await _open_panel(context, origin, token=admin)
            prefix = f"{version('homeassistant')}-{language}"
            phase = "matrice"
            await verify_matrix(page,origin,folder,prefix)
            phase = "éditeurs"
            await verify_editors(page,origin,folder,prefix,LABELS[language])
            phase = "états et reconnexion"
            await verify_states(page,origin,folder,prefix,LABELS[language],fixtures,submit,mark_phase)
            await get_instance(hass).async_block_till_done()
            for fixture in fixtures:
                await hass.async_add_executor_job(check_history,profile,fixture["entity"])
            assert not errors, errors
            print(f"PASS Core {prefix}, frontend {version('home-assistant-frontend')}: quatre cartes, éditeurs, états signés et Recorder",
                  flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", required=True, type=Path)
    parser.add_argument("--language", choices=LABELS, default="fr")
    args = parser.parse_args()
    args.captures.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(prefix="horeveil-05-lovelace-") as directory:
        with patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
            asyncio.run(run(Path(directory),args.captures,args.language))
