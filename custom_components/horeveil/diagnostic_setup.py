"""Register the local journal and its explicit administrator action."""

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .diagnostic_journal import DiagnosticJournal, JOURNAL


def setup_diagnostics(hass):
    if JOURNAL in hass.data:
        return
    journal = hass.data[JOURNAL] = DiagnosticJournal(hass)
    journal.start()
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, journal.close)

    async def clear(call):
        user = await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_admin:
            raise Unauthorized
        try:
            await journal.clear()
        except OSError:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="diagnostic_clear_failed") from None

    async_register_admin_service(hass, DOMAIN, "clear_diagnostic_journal", clear)
