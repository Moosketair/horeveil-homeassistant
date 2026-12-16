"""Exercise a signed pair of installations and the registered card on disposable Core."""
import argparse
import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
import json
from pathlib import Path
import sqlite3
import ssl
from subprocess import check_output
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.components.recorder import get_instance
from playwright.async_api import async_playwright, expect
from real_automation_ux import install_candidate
from real_pairing_native import check_request
from real_pairing_smoke import _ROOT, _certificate_files, _confirm_http_trial, _free_port, _open_panel, _pair, _token, _ws
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft, stamp
from real_storage_recovery import admin_socket, create_entry, enroll

CARD = "horeveil-next-alarm"
DASH = "hor-reveil"
BASELINE = "d25b2f63c945"


def check_history(profile, entity):
    with closing(sqlite3.connect(profile / "home-assistant_v2.db")) as db:
        rows = db.execute(
            """SELECT a.shared_attrs FROM states s JOIN states_meta m USING(metadata_id)
               LEFT JOIN state_attributes a USING(attributes_id) WHERE m.entity_id = ?""",
            (entity,),
        ).fetchall()
    assert rows, "Recorder did not store the sensor status"
    private = {"alarms", "occurrences", "categories", "phone_name", "generated_at", "received_at",
               "forecast_end", "forecast_until", "coverage", "horeveil_card_schema"}
    assert all(not private.intersection(json.loads(attrs or "{}")) for (attrs,) in rows)


async def run(profile, folder, baseline=False, native_reconnect=False):
    install_candidate(profile)
    if baseline:
        for module in ("editor.js", "model.js", "horeveil-next-alarm.js"):
            path = Path("custom_components/horeveil/frontend") / module
            (profile / path).write_bytes(check_output(["git", "show", f"{BASELINE}:{path.as_posix()}"], cwd=_ROOT))
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, "fr")
    ssl_context = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    async with core(profile, origin) as hass, ClientSession(
        connector=TCPConnector(ssl=ssl_context, resolver=ThreadedResolver())
    ) as client, async_playwright() as pw:
        admin = await _token(hass, "Recette locale", origin, administrator=True)
        await _confirm_http_trial(client, origin, admin)
        entry = await create_entry(hass)

        async def submit(sign, payload):
            result = await check_request(client, "POST", base+"states", 200, **sign("states", payload))
            assert result["result"] == "accepted"
            await hass.async_block_till_done()

        async with admin_socket(client, origin, admin) as ws:
            fixtures = []
            for index in range(2):
                phone, sign, _, calendar = await enroll(client, ws, origin)
                assert (await _pair(ws, "event_access", pairing_id=phone, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
                async with client.post(base+"status", **sign("status", {})) as response:
                    stream = response.headers["Horeveil-Event-Stream-Id"]
                category = str(uuid4())
                now = datetime.now(UTC)
                data = draft(calendar["installation_id"], stream, category, str(uuid4()), now)
                data.update(schema_version=2, phone_name=["Chambre", "Atelier"][index],
                            forecast_targets={"coverage":{"sources":[
                                {"category_id": value, "complete_from":data["generated_at"]}
                                for value in (category, None)]}, "references":[]})
                rows = data["forecast"]["occurrences"]
                rows[0]["name"] = ["Lever en douceur", "Réveil atelier"][index]
                rows.pop()
                await submit(sign, data)
                entity = next(s.entity_id for s in hass.states.async_all("sensor")
                              if s.attributes.get("horeveil_card_schema") and s.attributes.get("phone_name")==data["phone_name"])
                fixtures.append((sign, data, entity))
            sign, data, entity = fixtures[0]
            cards = [{"type":"custom:"+CARD,"entity":entity,"layout":layout,
                      "show":{"first_sound":True}} for layout in ("compact","standard","horizontal")]
            config = {"views":[{"title":"Chambre","path":"sections","type":"sections",
                        "sections":[{"type":"grid","cards":cards}]},
                        {"title":"Atelier","path":"masonry","type":"masonry",
                         "cards":[card | {"entity":fixtures[1][2]} for card in cards]},
                        {"title":"Largeur minimale","path":"narrow","type":"sections",
                         "sections":[{"type":"grid","cards":[
                             card | {"grid_options":{"columns":3,"rows":"auto"}} for card in cards
                         ]}]}]}
            if native_reconnect:
                config = {"views":[{"title":"Témoin","path":"sections","type":"sections",
                                    "sections":[{"type":"grid","cards":[
                                        {"type":"markdown","content":"Témoin natif"},
                                    ]}]}]}
            for op, args in [("lovelace/dashboards/create", {"title":"Horéveil","url_path":DASH,"mode":"storage"}),
                             ("lovelace/config/save", {"url_path":DASH,"config":config})]:
                result = await _ws(ws, op, **args)
                assert result["success"], result.get("error")
        browser = await pw.chromium.launch(channel="chrome", args=["--ignore-certificate-errors"])
        async with browser:
            context = await browser.new_context(
                locale="fr", viewport={"width":1360,"height":920}, ignore_https_errors=True,
            )
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin+"/") else route.abort())
            errors = []
            phase = "chargement"
            def report_error(error):
                entry = (phase, error.stack or str(error))
                errors.append(entry)
                print("Frontend", *entry, flush=True)

            await context.add_init_script("""(() => {
                window.addEventListener("unhandledrejection", ({reason}) => {
                    if (reason && typeof reason === "object" && !(reason instanceof Error)) {
                        console.info("Unhandled rejection details", JSON.stringify(reason));
                    }
                });
                const send = WebSocket.prototype.send;
                WebSocket.prototype.send = function (payload) {
                    if (window.horeveilTraceUnsubscribe && typeof payload === "string"
                        && payload.includes('"unsubscribe_events"')) {
                        console.info("Unsubscribe stack", new Error().stack);
                    }
                    return send.call(this, payload);
                };
            })()""")
            def observe(page):
                page.on("pageerror", report_error)
                page.on("console", lambda msg: print(msg.text, flush=True)
                        if msg.text.startswith(("Unhandled rejection details", "Unsubscribe stack")) else None)
                previous = {}
                def observe_socket(socket):
                    commands = {}
                    old_commands = previous.get(socket.url, {})

                    def sent(payload):
                        message = json.loads(payload)
                        if "id" in message:
                            previous[socket.url] = commands
                            commands[message["id"]] = (message["type"], message.get("subscription"))

                    def received(payload):
                        batch = json.loads(payload)
                        for message in batch if isinstance(batch, list) else [batch]:
                            if message.get("success") is False:
                                command, subscription = commands.get(message["id"], (None, None))
                                print("WebSocket", phase, command, commands.get(subscription), old_commands.get(subscription),
                                      message["error"].get("code"), flush=True)

                    socket.on("framesent", sent)
                    socket.on("framereceived", received)
                page.on("websocket", observe_socket)
            context.on("page", observe)
            page, _ = await _open_panel(context, origin, token=admin)
            await page.goto(f"{origin}/{DASH}/sections")
            instances = page.locator(CARD)
            if native_reconnect:
                await expect(page.get_by_text("Témoin natif",exact=True)).to_be_visible()
                await expect(instances).to_have_count(0)
                await page.locator("#ha-launch-screen").wait_for(state="detached")
                # Exercise the native client's old unsubscribe callback before
                # it receives the acknowledgement for the new subscription.
                await page.locator("home-assistant").evaluate("""async el => {
                    const connection = el.hass.connection;
                    const stop = await connection.subscribeEvents(() => {}, "horeveil_qualification_probe");
                    const onReady = () => {
                        connection.removeEventListener("ready", onReady);
                        void stop();
                    };
                    connection.addEventListener("ready", onReady);
                }""")
                phase = "coupure du témoin natif"
                await disconnect(context, page)
                await page.wait_for_function("document.querySelector('home-assistant').hass.connected === false")
                phase = "reconnexion du témoin natif"
                await context.set_offline(False)
                await page.wait_for_function("document.querySelector('home-assistant').hass.connected === true")
                await page.wait_for_timeout(6500)
                print(f"Témoin natif reconnecté, {len(errors)} erreur(s) JavaScript", flush=True)
                return
            await expect(instances).to_have_count(3,timeout=20000)
            await page.locator("#ha-launch-screen").wait_for(state="detached")
            prefix = version("homeassistant") + ("-avant" if baseline else "")
            for idx, (name,width,scheme) in enumerate([("compact",390,"light"),("standard",900,"dark"),("horizontal",1360,"light")]):
                await page.set_viewport_size({"width":width,"height":900})
                await page.emulate_media(color_scheme=scheme)
                card = instances.nth(idx)
                await expect(card.get_by_text("Lever en douceur",exact=True)).to_be_visible()
                assert await card.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                await page.wait_for_timeout(450)
                await card.screenshot(animations="disabled",path=folder/f"{prefix}-{name}.png")
            await page.goto(f"{origin}/{DASH}/masonry")
            await expect(instances.get_by_text("Réveil atelier",exact=True)).to_have_count(3)
            assert not await instances.get_by_text("Lever en douceur").count()
            if not baseline:
                await verify_layouts(page, origin)
            await page.goto(f"{origin}/{DASH}/sections?edit=1")
            await expect(instances.first).to_be_visible()
            phase = "éditeur"
            await edit_card(page, folder, prefix)
            phase = "états"
            await page.goto(f"{origin}/{DASH}/sections")
            normal = data["forecast"]["occurrences"][0].copy()
            normal.update(name="Lever normal",sound_start=normal["target_at"])
            await submit(sign, data | {"revision":2,"forecast":data["forecast"] | {"occurrences":[normal]}})
            await expect(instances.first.get_by_text("Lever normal",exact=True)).to_be_visible()
            await submit(sign, data | {"revision":3,"forecast":data["forecast"] | {"occurrences":[]}})
            await expect(instances.first.get_by_text("période couverte",exact=False)).to_be_visible()
            past = datetime.now(UTC) - timedelta(seconds=30)
            expired = data | {"revision":4,"generated_at":stamp(past), "forecast":data["forecast"] | {
                "expires_at":stamp(past+timedelta(seconds=10))}}
            expired["forecast_targets"] = {"coverage":{"sources":[
                {"category_id":src["category_id"],"complete_from":stamp(past)}
                for src in data["forecast_targets"]["coverage"]["sources"]]}, "references":[]}
            await submit(sign, expired)
            await expect(instances.first.get_by_text("Prévision périmée",exact=True)).to_be_visible()
            await submit(sign, data | {"revision":5})
            await expect(instances.first.get_by_text("Lever en douceur",exact=True)).to_be_visible()
            phase = "coupure réseau"
            await page.evaluate("window.horeveilTraceUnsubscribe = true")
            if baseline:
                await disconnect(context, page)
            else:
                await page.locator("home-assistant").evaluate("""el => {
                    const connection = el.hass.connection;
                    connection.suspendReconnectUntil(new Promise(resolve => {
                        window.horeveilResumeConnection = resolve;
                    }));
                    connection.suspend();
                }""")
            await expect(instances.first.get_by_text("Données indisponibles",exact=True)).to_be_visible()
            withdrawn = data | {"revision":6,"consent_generation":2,"scope":["phone_name"],"categories":[],
                                "forecast":None,"forecast_targets":{"coverage":None,"references":[]},
                                "phone_name":None,"nap":None,"absences":None}
            await submit(sign, withdrawn)
            phase = "reconnexion"
            if baseline:
                await context.set_offline(False)
            else:
                await page.evaluate("window.horeveilResumeConnection()")
            await expect(instances.first.get_by_text("partage",exact=False)).to_be_visible(timeout=30000)
            assert not await instances.first.get_by_text("Chambre",exact=True).count()
            phase = "rechargement"
            await page.reload()
            await expect(instances.first.get_by_text("partage",exact=False)).to_be_visible(timeout=20000)
            await submit(sign, withdrawn | {"revision":7,"consent_generation":3,"scope":[]})
            await expect(instances.first.locator(".status")).to_be_visible()
            assert not await instances.first.locator(".time").count()
            await page.goto(f"{origin}/{DASH}/masonry")
            await expect(instances.get_by_text("Réveil atelier",exact=True)).to_have_count(3)
            await get_instance(hass).async_block_till_done()
            await hass.async_add_executor_job(check_history, profile, entity)
            if not baseline:
                assert not errors, [label for label, _ in errors]
            print(f"PASS Core {prefix}, frontend {version('home-assistant-frontend')}",flush=True)


async def disconnect(context, page):
    await context.set_offline(True)
    await page.locator("home-assistant").evaluate("el=>el.hass.connection.socket?.close()")


async def verify_layouts(page, origin):
    for view in ("sections", "masonry", "narrow"):
        await page.goto(f"{origin}/{DASH}/{view}")
        cards = page.locator(CARD + " ha-card")
        await expect(cards).to_have_count(3)
        await page.locator("#ha-launch-screen").wait_for(state="detached")
        for width in ((390,) if view == "narrow" else (390, 900, 1360)):
            await page.set_viewport_size({"width":width,"height":920})
            for scheme, dark in (("light", False), ("dark", True)):
                await page.emulate_media(color_scheme=scheme)
                await page.wait_for_function(
                    """dark => document.querySelector("home-assistant")?.hass?.themes?.darkMode === dark""",
                    arg=dark,
                )
                layouts = await cards.evaluate_all("""cards => cards.map(card => ({
                    layout: card.classList[0],
                    fits: card.scrollWidth <= card.clientWidth + 1,
                    font: parseFloat(getComputedStyle(card.querySelector(".time")).fontSize),
                    height: card.clientHeight,
                }))""")
                min_font = 22 if view == "narrow" else 32
                assert all(layout["fits"] and layout["font"] >= min_font for layout in layouts), (view, width, scheme, layouts)
                compact, standard, _ = layouts
                if view != "narrow":
                    assert compact["height"] < standard["height"], (view, width, scheme, layouts)
        await page.emulate_media(color_scheme="light")


async def edit_card(page, folder, prefix):
    await page.get_by_role("button",name="Edit card",exact=True).first.press("Enter")
    editor = page.locator("horeveil-next-alarm-editor")
    await expect(editor).to_be_visible()
    dialog = page.locator("hui-dialog-edit-card")
    await expect(dialog.locator(CARD).get_by_text("Lever en douceur",exact=True)).to_be_visible()
    title = editor.locator("ha-selector-text input").first
    for value in ["Matin", "Réveil du matin"]:
        await title.fill(value)
        await expect(dialog.locator(CARD).get_by_text(value,exact=True)).to_be_visible()
    await page.screenshot(path=folder/f"{prefix}-editeur.png",animations="disabled")
    await editor.get_by_text("Informations affichées",exact=True).click()
    toggle = editor.locator("ha-selector-boolean").filter(has_text="Heure cible").locator("ha-switch")
    await toggle.click()
    await expect(dialog.locator(CARD+" .time")).to_have_count(0)
    await toggle.evaluate("el=>el.scrollIntoView({block:'center'})")
    await page.screenshot(path=folder/f"{prefix}-options.png",animations="disabled")
    await dialog.get_by_role("button",name="Enregistrer",exact=True).click()
    await expect(editor).to_have_count(0)
    await page.get_by_role("button",name="Terminer",exact=True).click()
    await page.reload()
    await expect(page.locator(CARD).first.get_by_text("Réveil du matin",exact=True)).to_be_visible()
    await page.goto(page.url.split("?")[0]+"?edit=1")
    await page.get_by_role("button",name="Edit card",exact=True).first.press("Enter")
    await expect(page.locator("horeveil-next-alarm-editor ha-selector-text input").first).to_have_value("Réveil du matin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", required=True, type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--native-reconnect", action="store_true")
    args = parser.parse_args()
    folder = args.captures
    folder.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(prefix="horeveil-05a-") as directory:
        with patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
            asyncio.run(run(Path(directory), folder, baseline=args.baseline, native_reconnect=args.native_reconnect))
