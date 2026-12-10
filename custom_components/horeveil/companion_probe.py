"""Opt-in, temporary Companion transport probe. Runs only a signed ping."""
import asyncio
from dataclasses import dataclass, field
from http import HTTPStatus
from math import floor
import re
from time import monotonic
from uuid import UUID, uuid4

from homeassistant.exceptions import HomeAssistantError
from .pairing_http import PairingHttp, _InvalidRequest, _credential, _read_json, _response, _uuid
from .pairing_signed import DIRECT_BASE, _source, _verify

FETCH = "companion-probe-fetch"
ACK = "companion-probe-ack"
ACTION = "fr.moosketair.horeveil.COMPANION_PROBE_V1"
PACKAGE = "fr.moosketair.horeveil"
RECEIVER = f"{PACKAGE}.platform.homeassistant.CompanionProbeReceiver"
VALID_SECONDS = 10
COOLDOWN_SECONDS = 15
OBSERVE_SECONDS = 60
_NOTIFY = re.compile(r"notify\.mobile_app_[a-z0-9_]{1,120}", re.ASCII)


def _ms(duration):
    return floor(max(0, duration) * 1000)


def _v4(value):
    parsed = _uuid(value)
    if parsed.version != 4:
        raise _InvalidRequest
    return parsed


def _duration(value, limit=10_000):
    if type(value) is not int or not 0 <= value <= limit:
        raise _InvalidRequest
    return value


@dataclass(slots=True)
class Probe:
    pairing_id: UUID
    created: float
    probe_id: UUID = field(default_factory=uuid4)
    completed: asyncio.Event = field(default_factory=asyncio.Event)
    handoff: str = "pending"
    handoff_ms: int | None = None
    fetch_received_ms: int | None = None
    fetch_authorized_ms: int | None = None
    receipt: UUID | None = None
    receiver_to_fetch_ms: int | None = None
    process_to_receiver_ms: int | None = None
    processed: dict | None = None
    confirmed_ms: int | None = None
    expired_stage: str | None = None

    @property
    def deadline(self):
        return self.created + VALID_SECONDS

    def report(self, now):
        result = "pending"
        if self.confirmed_ms is not None:
            result = "confirmed"
        elif self.expired_stage is not None:
            result = "expired"
        elif now >= self.deadline:
            result = "not_confirmed"
        return {
            "result": result,
            "probe_id": str(self.probe_id),
            "valid_ms": VALID_SECONDS * 1000,
            "handoff": self.handoff,
            "handoff_ms": self.handoff_ms,
            "receiver_reported": self.fetch_received_ms is not None,
            "fetch_received_ms": self.fetch_received_ms,
            "fetch_authorized_ms": self.fetch_authorized_ms,
            "receiver_to_fetch_ms": self.receiver_to_fetch_ms,
            "process_to_receiver_ms": self.process_to_receiver_ms,
            "ping_reported": self.processed,
            "end_to_end_ms": self.confirmed_ms,
            "expired_stage": self.expired_stage,
        }


class CompanionProbe(PairingHttp):
    def __init__(self, registry, *, clock=monotonic):
        super().__init__(registry, local_source=_source, clock=clock, direct=True)
        self.latest: Probe | None = None

    async def start(self, pairing_id, send):
        # Recheck after the await so simultaneous calls cannot replace a live probe.
        if self.latest is not None and self._clock() < self.latest.created + COOLDOWN_SECONDS:
            return {"result": "refused", "reason": "cooldown"}
        if pairing_id not in await self._registry.async_list_active(signed_only=True):
            return {"result": "refused", "reason": "inactive_association"}
        now = self._clock()
        if self.latest is not None and now < self.latest.created + COOLDOWN_SECONDS:
            return {"result": "refused", "reason": "cooldown"}
        probe = self.latest = Probe(pairing_id, now)
        try:
            async with asyncio.timeout(max(0, probe.deadline - self._clock())):
                try:
                    await send({
                        "message": "command_broadcast_intent",
                        "data": {
                            "intent_action": ACTION,
                            "intent_package_name": PACKAGE,
                            "intent_class_name": RECEIVER,
                            "intent_extras": f"probe_id:{probe.probe_id}",
                            "ttl": 0,
                        },
                    })
                except (HomeAssistantError, OSError):
                    # An ambiguous notification error cannot undo a fetch already received.
                    probe.handoff = "error"
                else:
                    probe.handoff = "accepted"
                probe.handoff_ms = _ms(self._clock() - probe.created)
                await probe.completed.wait()
        except TimeoutError:
            if probe.handoff == "pending":
                probe.handoff = "unknown"
        return probe.report(self._clock())

    def report(self):
        now = self._clock()
        if self.latest is None or now >= self.latest.created + OBSERVE_SECONDS:
            return {"result": "no_recent_probe"}
        return self.latest.report(now)

    async def handle(self, request, route):
        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/{route}":
                raise _InvalidRequest
            received_at = self._clock()
            pairing_id, secret = _credential(request)
            fields = (
                {"probe_id", "installation_id", "receiver_to_fetch_ms", "process_to_receiver_ms"}
                if route == FETCH else {"probe_id", "installation_id", "receipt", "fetch_rtt_ms", "fetch_to_ping_ms"}
            )
            payload, body = await _read_json(request, fields, max_body=512)
            probe_id = _v4(payload["probe_id"])
            installation_id = _uuid(payload["installation_id"])
            if route == FETCH:
                receiver_to_fetch = _duration(payload["receiver_to_fetch_ms"])
                process_to_receiver = payload["process_to_receiver_ms"]
                if process_to_receiver is not None:
                    _duration(process_to_receiver, 60_000)
            else:
                receipt = _v4(payload["receipt"])
                fetch_rtt = _duration(payload["fetch_rtt_ms"])
                fetch_to_ping = _duration(payload["fetch_to_ping_ms"])
                if fetch_rtt > fetch_to_ping:
                    raise _InvalidRequest

            def verify(key, origin, server_id):
                return _verify(request, body, route, pairing_id, key, origin, server_id)

            async def accept(association):
                probe = self.latest
                now = self._clock()
                if (probe is None or probe.probe_id != probe_id or probe.pairing_id != association.pairing_id
                        or installation_id != association.installation_id or now >= probe.created + OBSERVE_SECONDS):
                    return _response({"error": "probe_unavailable"}, HTTPStatus.NOT_FOUND)
                if route == ACK and (probe.receipt is None or receipt != probe.receipt):
                    return _response({"error": "probe_unavailable"}, HTTPStatus.NOT_FOUND)
                if route == FETCH and probe.fetch_received_ms is None:
                    probe.fetch_received_ms = _ms(received_at - probe.created)
                    probe.receiver_to_fetch_ms = receiver_to_fetch
                    probe.process_to_receiver_ms = process_to_receiver
                if probe.confirmed_ms is not None:
                    return _response({"error": "already_confirmed"}, HTTPStatus.CONFLICT)
                if route == FETCH and probe.receipt is not None:
                    return _response({"error": "already_fetched"}, HTTPStatus.CONFLICT)
                if now >= probe.deadline or _ms(probe.deadline - now) == 0:
                    if probe.expired_stage is None:
                        probe.expired_stage = "fetch" if route == FETCH else "ack"
                    if route == ACK and probe.processed is None:
                        probe.processed = {"fetch_rtt_ms": fetch_rtt, "fetch_to_ping_ms": fetch_to_ping}
                    return _response({"error": "probe_expired"}, HTTPStatus.GONE)
                if route == FETCH:
                    probe.receipt = uuid4()
                    probe.fetch_authorized_ms = _ms(now - probe.created)
                    return {
                        "probe_id": str(probe_id), "operation": "ping",
                        "receipt": str(probe.receipt), "remaining_ms": _ms(probe.deadline - now),
                    }
                probe.processed = {"fetch_rtt_ms": fetch_rtt, "fetch_to_ping_ms": fetch_to_ping}
                probe.confirmed_ms = _ms(now - probe.created)
                probe.completed.set()
                return {"result": "confirmed"}

            # The public broadcast ID does not authorize anything. Avoid touching replay
            # storage for unsolicited IDs or abandoned probes. Recheck under the signed gate.
            probe = self.latest
            if probe is None or probe.probe_id != probe_id or self._clock() >= probe.created + OBSERVE_SECONDS:
                return _response({"error": "probe_unavailable"}, HTTPStatus.NOT_FOUND)
            return await self._registry.async_publish_direct(pairing_id, secret, verify, accept)

        return await self._run(request, handler)


def setup_companion_probe(hass, registry):
    import probatio
    from homeassistant.components.http import HomeAssistantView
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import Unauthorized
    from homeassistant.helpers.service import async_register_admin_service

    from .const import DOMAIN

    runtime = CompanionProbe(registry)

    class ProbeView(HomeAssistantView):
        requires_auth = False

        def __init__(self, route):
            self._route = route
            self.url = f"{DIRECT_BASE}/{route}"
            self.name = f"api:horeveil:direct:{route}"

        async def post(self, request):
            return await runtime.handle(request, self._route)

    async def require_admin(call):
        user = await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
        if user is None or not user.is_active or not user.is_admin:
            raise Unauthorized

    async def start(call):
        await require_admin(call)
        try:
            pairing_id = _uuid(call.data["pairing_id"])
        except _InvalidRequest:
            return {"result": "refused", "reason": "invalid_association"}
        target = call.data["notify_service"]
        if not _NOTIFY.fullmatch(target):
            return {"result": "refused", "reason": "invalid_notify_service"}
        service = target.removeprefix("notify.")
        if not hass.services.has_service("notify", service):
            return {"result": "refused", "reason": "notify_unavailable"}

        async def send(payload):
            await hass.services.async_call("notify", service, payload, blocking=True, context=call.context)

        return await runtime.start(pairing_id, send)

    async def report(call):
        await require_admin(call)
        return runtime.report()

    schema = probatio.Schema(
        {probatio.Required("pairing_id"): str, probatio.Required("notify_service"): str},
        extra=probatio.PREVENT_EXTRA,
    )
    async_register_admin_service(
        hass, DOMAIN, "companion_probe", start, schema, supports_response=SupportsResponse.ONLY,
    )
    async_register_admin_service(
        hass, DOMAIN, "companion_probe_result", report, supports_response=SupportsResponse.ONLY,
    )
    for route in (FETCH, ACK):
        hass.http.register_view(ProbeView(route))
