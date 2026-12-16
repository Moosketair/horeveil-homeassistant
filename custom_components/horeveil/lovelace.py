"""Serve the bundled Lovelace modules under a URL tied to their contents."""

from hashlib import sha256
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant


def _asset_version(directory: Path) -> str:
    digest = sha256()
    for module in sorted(directory.glob("*.js")):
        digest.update(module.name.encode())
        digest.update(sha256(module.read_bytes()).digest())
    return digest.hexdigest()[:20]


async def async_register_cards(hass: HomeAssistant) -> None:
    directory = Path(__file__).with_name("frontend")
    version = await hass.async_add_executor_job(_asset_version, directory)
    prefix = f"/horeveil-assets/{version}"
    await hass.http.async_register_static_paths([StaticPathConfig(prefix, str(directory), True)])
    add_extra_js_url(hass, f"{prefix}/horeveil-next-alarm.js")
    add_extra_js_url(hass, f"{prefix}/horeveil-overviews.js")
