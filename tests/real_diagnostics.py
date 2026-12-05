"""Verify Horéveil diagnostics against an isolated Core and its native frontend."""

from argparse import ArgumentParser
import asyncio
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
import re
from shutil import copytree
import ssl
from statistics import median
from subprocess import check_output
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from aiohttp import ClientSession, TCPConnector, ThreadedResolver
from playwright.async_api import async_playwright, expect

from real_pairing_native import check_request
from real_pairing_smoke import _certificate_files, _confirm_http_trial, _DOMAIN, _free_port, _open_panel, _pair, _ROOT, _token
from real_realtime import core, write_config
from real_state_projection import InstalledServiceDomains, draft, stamp
from real_storage_recovery import admin_socket, create_entry, enroll
from realtime_fixture import synthetic_event

BASELINE = "4255bd895e70be23f5f89b0c731faaab36e9674e"
PRIVATE = "Horéveil marqueur privé de recette"
SAMPLES = 12


async def native_export(origin, admin, language, channel, output):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel=channel, args=["--ignore-certificate-errors"])
        context = await browser.new_context(locale=language, viewport={"width": 1360, "height": 900})

        async def local_only(route):
            if route.request.url.startswith(origin + "/"):
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", local_only)
        page, _panel = await _open_panel(context, origin, token=admin)
        await page.goto(origin + "/config/integrations/integration/horeveil")
        entry_menu = page.get_by_role("button", name="Menu", exact=True).nth(1)
        await expect(entry_menu).to_be_visible(timeout=15000)
        await entry_menu.click()
        download_item = page.get_by_text(re.compile("Télécharger les diagnostics|Download diagnostics", re.I)).first
        await expect(download_item).to_be_visible()
        if output is not None:
            await page.screenshot(path=output / f"diagnostics-menu-{language}.png", animations="disabled")
        async with page.expect_download() as downloaded:
            await download_item.click()
        report = json.loads((await (await downloaded.value).path()).read_text(encoding="utf-8"))
        assert report["data"]["format"] == 1
        await browser.close()


async def qualify(profile, args):
    component = Path("custom_components") / _DOMAIN
    if args.baseline:
        with ZipFile(BytesIO(check_output(["git", "archive", "--format=zip", BASELINE, component.as_posix()], cwd=_ROOT))) as archive:
            archive.extractall(profile)
    else:
        copytree(_ROOT / component, profile / component, ignore=lambda _, names: {"__pycache__"} & set(names))
    _certificate_files(profile, None)
    origin = f"https://127.0.0.1:{_free_port()}"
    write_config(profile, origin, args.language)
    tls = ssl.create_default_context(cafile=profile / "ca.pem")
    base = origin + "/api/horeveil/direct/v1/"
    async with ClientSession(connector=TCPConnector(ssl=tls, resolver=ThreadedResolver())) as client:
        async with core(profile, origin, service_descriptions=False) as hass:
            admin = await _token(hass, "Administrateur de recette", origin, administrator=True)
            await _confirm_http_trial(client, origin, admin)
            entry = await create_entry(hass)
            other = await create_entry(hass)
            async with admin_socket(client, origin, admin) as ws:
                phone, prepare, calendar_url, snapshot = await enroll(client, ws, origin)
                second, prepare_other, _, other_snapshot = await enroll(client, ws, origin)
                assert (await _pair(ws, "calendar_source", pairing_id=phone, entry_id=entry.entry_id,
                                    confirmed=True))["success"]
                if not args.baseline:
                    no_grant = synthetic_event(snapshot["installation_id"], str(uuid4()), 1, datetime.now(UTC))
                    reply = await check_request(client, "POST", base + "events", 403, **prepare("events", no_grant))
                    assert reply["result"] == "events_not_authorized"
                    malformed = prepare("calendar", snapshot)
                    malformed["headers"]["Content-Type"] = "text/plain"
                    assert (await check_request(client, "POST", calendar_url, 415, **malformed))["result"] == "json_required"
                assert (await _pair(ws, "event_access", pairing_id=phone, entry_id=entry.entry_id,
                                    allow_late=False, confirmed=True))["success"]
                assert (await _pair(ws, "event_access", pairing_id=second, entry_id=other.entry_id,
                                    allow_late=False, confirmed=True))["success"]

            async def submit(operation, payload, expected=200, *, sign=prepare):
                return await check_request(client, "POST", base + operation, expected, **sign(operation, payload))

            async def stream(sign, app_version):
                metadata = {"app_version": app_version, "model": PRIVATE}
                async with client.post(base + "status", **sign("status", {"phone_metadata": metadata, "calendar_revision": 1})) as response:
                    assert response.status == 200 and response.headers["Horeveil-States-Forecast-Targets"] == "1"
                    return response.headers["Horeveil-Event-Stream-Id"]

            first_stream, second_stream = await stream(prepare, "2.7.4"), await stream(prepare_other, "2.6.1")
            now = datetime.now(UTC).replace(microsecond=0)
            category, mode = str(uuid4()), str(uuid4())
            projection = draft(snapshot["installation_id"], first_stream, category, mode, now)
            projection["phone_name"] = PRIVATE
            samples = []
            for revision in range(1, SAMPLES + 1):
                prepared = prepare("states", projection | {"revision": revision})
                started = perf_counter()
                async with client.post(base + "states", **prepared) as response:
                    assert response.status == 200 and (await response.json())["result"] == "accepted"
                samples.append((perf_counter() - started) * 1000)
            print(f"Core {version('homeassistant')} {'baseline' if args.baseline else 'candidate'}: "
                  f"{SAMPLES} signed projections, median {median(samples):.2f} ms", flush=True)
            if args.baseline:
                return

            from custom_components.horeveil import diagnostic_journal as journal_api
            from custom_components.horeveil.const import STATE_ENTRIES

            legacy = draft(other_snapshot["installation_id"], second_stream, str(uuid4()), str(uuid4()), now)
            assert (await submit("states", legacy, sign=prepare_other))["result"] == "accepted"
            assert (await check_request(client, "POST", calendar_url, 200, **prepare("calendar", snapshot)))["result"] == "accepted"
            assert (await submit("states", projection | {"revision": SAMPLES}))["result"] == "duplicate"
            state = hass.data[STATE_ENTRIES][entry.entry_id].phones[first_stream]
            assert state.snapshot.revision == SAMPLES
            event = synthetic_event(snapshot["installation_id"], first_stream, 1, now)
            assert (await submit("events", event))["result"] == "accepted"
            assert (await submit("events", event))["result"] == "duplicate"
            expired = synthetic_event(snapshot["installation_id"], first_stream, 2, now - timedelta(minutes=5))
            assert (await submit("events", expired))["result"] == "expired"
            rejected = synthetic_event(snapshot["installation_id"], str(uuid4()), 3, now)
            assert (await submit("events", rejected, 409))["result"] == "stream_mismatch"
            future_at = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=20)
            sources = [{"category_id": source, "complete_from": stamp(future_at)} for source in (None, category)]
            future = projection | {"schema_version": 2, "revision": SAMPLES + 1, "generated_at": stamp(future_at),
                                   "forecast_targets": {"coverage": {"sources": sources}, "references": []}}
            assert (await submit("states", future))["result"] == "accepted"
            future_phone = hass.data[STATE_ENTRIES][entry.entry_id].phones[first_stream]
            assert future_phone.read(None, "state_forecast_validity")[1] == "not_yet_valid"
            assert future_at in future_phone.deadlines
            withdrawal = projection | {"schema_version": 2, "revision": SAMPLES + 2, "consent_generation": 2, "scope": [],
                                      "phone_name": None, "categories": [], "forecast": None, "nap": None,
                                      "absences": None, "forecast_targets": {"coverage": None, "references": []}}
            journal = hass.data[journal_api.JOURNAL]
            with patch.object(journal_api, "_write", side_effect=PermissionError):
                assert (await submit("states", withdrawal))["result"] == "accepted"
                await journal.flush()
                assert journal.unavailable
            await journal.flush()
            assert not journal.unavailable
            assert first_stream not in hass.data[STATE_ENTRIES][entry.entry_id].phones

            user = await _token(hass, "Utilisateur de recette", origin, administrator=False)
            async def get_report(target, credentials=admin, expected=200):
                headers = {"Authorization": f"Bearer {credentials['access_token']}"}
                async with client.get(f"{origin}/api/diagnostics/config_entry/{target.entry_id}", headers=headers) as response:
                    assert response.status == expected, response.status
                    if response.ok:
                        return (await response.json(content_type=None))["data"]

            first, second_report = await get_report(entry), await get_report(other)
            await get_report(entry, user, expected=401)
            first_data, second_data = (next(iter(item["phones"].values())) for item in (first, second_report))
            assert first_data["last_reported_app_version"] == "2.7.4"
            assert second_data["last_reported_app_version"] == "2.6.1"
            assert first_data["state_forecast"]["validity"] == "not_shared"
            assert first_data["state_forecast"]["observed_schema"] == 2
            assert second_data["state_forecast"]["validity"] == "valid"
            assert first_data["last_event_received"]["sequence"] == 2
            assert first_data["last_event_published"]["sequence"] == 1
            assert any(row["code"] == "events_not_authorized" for row in first["journal"]["observations"])
            assert any(row["code"] == "json_required" for row in first["unattributed_instance_observations"])
            public = json.dumps(first, ensure_ascii=False)
            for private in (PRIVATE, phone, second, first_stream, entry.entry_id, "2.6.1", event["event_id"]):
                assert private not in public
            assert not any(row["flow"] == "events" and row["code"] != "source_changed"
                           for row in second_report["journal"]["observations"])
            if args.channel:
                with patch("homeassistant.helpers.service._base_components", return_value=InstalledServiceDomains()):
                    await native_export(origin, admin, args.language, args.channel, args.captures)

            async def clear(credentials, expected):
                async with client.post(origin + "/api/services/horeveil/clear_diagnostic_journal", json={},
                                       headers={"Authorization": f"Bearer {credentials['access_token']}"}) as response:
                    assert response.status == expected, response.status

            await clear(user, 401)
            assert journal.path.is_file()
            await clear(admin, 200)
            assert not journal.path.exists()
            clean = await get_report(entry)
            assert not clean["journal"]["observations"]
            assert next(iter(clean["phones"].values()))["state_forecast"]["validity"] == "not_shared"
            assert clean["calendar"] == first["calendar"]
            assert (await submit("events", event))["result"] == "duplicate"

        async with core(profile, origin, service_descriptions=False) as restored:
            await restored.async_block_till_done()
            assert restored.data[journal_api.JOURNAL].path.is_file()
            assert any(row["code"] == "duplicate" for row in await restored.data[journal_api.JOURNAL].read())
            from homeassistant.helpers import entity_registry

            entity = entity_registry.async_get(restored).async_get_entity_id("event", _DOMAIN, f"{entry.entry_id}_realtime")
            assert restored.states.get(entity).state == "unknown"
    print("Diagnostics protocol, isolation, redaction, access, clear, restart: OK", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--channel")
    parser.add_argument("--language", choices=("en", "fr"), default="fr")
    parser.add_argument("--captures", type=Path)
    options = parser.parse_args()
    if options.captures:
        options.captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="diagnostics-core-", dir=_ROOT / ".venv") as directory:
        asyncio.run(qualify(Path(directory), options))
