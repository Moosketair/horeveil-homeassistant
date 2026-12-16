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
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from homeassistant.components.recorder import get_instance
from playwright.async_api import async_playwright, expect
from real_automation_ux import install_candidate
from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _free_port, _open_panel, _pair, _token, _ws
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft, stamp
from real_storage_recovery import admin_socket, create_entry, enroll

CARD = "horeveil-next-alarm"
DASH = "hor-reveil"


def check_history(profile, entity):
    with closing(sqlite3.connect(profile / "home-assistant_v2.db")) as db:
        rows = db.execute(
            """SELECT a.shared_attrs FROM states s JOIN states_meta m USING(metadata_id)
               LEFT JOIN state_attributes a USING(attributes_id) WHERE m.entity_id = ?""",
            (entity,),
        ).fetchall()
    assert rows, "Recorder did not store the sensor status"
    private = {"occurrences", "categories", "phone_name", "generated_at", "received_at",
               "forecast_end", "forecast_until", "coverage", "horeveil_card_schema"}
    assert all(not private.intersection(json.loads(attrs or "{}")) for (attrs,) in rows)


async def run(profile, folder):
    install_candidate(profile)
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
                         "cards":[cards[1] | {"entity":fixtures[1][2]}]}]}
            for op, args in [("lovelace/dashboards/create", {"title":"Horéveil","url_path":DASH,"mode":"storage"}),
                             ("lovelace/config/save", {"url_path":DASH,"config":config})]:
                result = await _ws(ws, op, **args)
                assert result["success"], result.get("error")
        browser = await pw.chromium.launch(channel="chrome", args=["--ignore-certificate-errors"])
        async with browser:
            context = await browser.new_context(locale="fr", viewport={"width":1360,"height":920})
            await context.route("**/*", lambda route: route.continue_()
                                if route.request.url.startswith(origin+"/") else route.abort())
            context.on("page", lambda p: p.on("pageerror", lambda err: print("Frontend", str(getattr(err,"stack",None) or err)[:1300], flush=True)))
            page, _ = await _open_panel(context, origin, token=admin)
            await page.goto(f"{origin}/{DASH}/sections")
            instances = page.locator(CARD)
            await expect(instances).to_have_count(3,timeout=20000)
            await page.locator("#ha-launch-screen").wait_for(state="detached")
            prefix = version("homeassistant")
            for idx, (name,width,scheme) in enumerate([("compact",390,"light"),("standard",900,"dark"),("horizontal",1360,"light")]):
                await page.set_viewport_size({"width":width,"height":900})
                await page.emulate_media(color_scheme=scheme)
                card = instances.nth(idx)
                await expect(card.get_by_text("Lever en douceur",exact=True)).to_be_visible()
                assert await card.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                await page.wait_for_timeout(450)
                await card.screenshot(animations="disabled",path=folder/f"{prefix}-{name}.png")
            await page.goto(f"{origin}/{DASH}/masonry")
            await expect(instances.get_by_text("Réveil atelier",exact=True)).to_be_visible()
            assert not await instances.get_by_text("Lever en douceur").count()
            await page.goto(f"{origin}/{DASH}/sections?edit=1")
            await expect(instances.first).to_be_visible()
            await edit_card(page, folder, prefix)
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
            await context.set_offline(True)
            await page.locator("home-assistant").evaluate("el=>el.hass.connection.socket.close()")
            await expect(instances.first.get_by_text("Données indisponibles",exact=True)).to_be_visible()
            withdrawn = data | {"revision":6,"consent_generation":2,"scope":["phone_name"],"categories":[],
                                "forecast":None,"forecast_targets":{"coverage":None,"references":[]},
                                "phone_name":None,"nap":None,"absences":None}
            await submit(sign, withdrawn)
            await context.set_offline(False)
            await expect(instances.first.get_by_text("partage",exact=False)).to_be_visible(timeout=30000)
            assert not await instances.first.get_by_text("Chambre",exact=True).count()
            await page.reload()
            await expect(instances.first.get_by_text("partage",exact=False)).to_be_visible()
            await submit(sign, withdrawn | {"revision":7,"consent_generation":3,"scope":[]})
            await expect(instances.first.locator(".status")).to_be_visible()
            assert not await instances.first.locator(".time").count()
            await page.goto(f"{origin}/{DASH}/masonry")
            await expect(instances.get_by_text("Réveil atelier",exact=True)).to_be_visible()
            await get_instance(hass).async_block_till_done()
            await hass.async_add_executor_job(check_history, profile, entity)
            print(f"PASS Core {prefix}, frontend {version('home-assistant-frontend')}",flush=True)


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
    await editor.locator("ha-selector-boolean").filter(has_text="Heure cible").locator("ha-switch").click()
    await expect(dialog.locator(CARD+" .time")).to_have_count(0)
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
    folder = parser.parse_args().captures
    folder.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(prefix="horeveil-05a-") as directory:
        with patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
            asyncio.run(run(Path(directory), folder))
