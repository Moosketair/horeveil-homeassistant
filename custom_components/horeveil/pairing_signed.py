"""Scoped, signed requests for the native pairing profile."""

import asyncio
from base64 import urlsafe_b64decode, urlsafe_b64encode
from http import HTTPStatus
from ipaddress import ip_address
import re
from time import time
from types import SimpleNamespace

from aiohttp import web
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_der_public_key
from http_message_signatures import HTTPMessageVerifier, HTTPSignatureKeyResolver, InvalidSignature, algorithms
from homeassistant.exceptions import HomeAssistantError

from .catalog import MAX_CATALOG_BODY, parse_catalog
from .pairing import InvalidPairingCredential, PairingClockSkew, PairingStatus
from .pairing_http import (
    PairingHttp, _InvalidRequest, _credential, _decode_32, _read_json, _response, _single_header, _uuid,
)
from .phone_metadata import MAX_REVISION, PhoneMetadataStore
from .realtime import MAX_EVENT_BODY, parse_event
from .realtime_receiver import RealtimeReceiver
from .receiver import SnapshotRequestError, _reply, async_read_snapshot_body
from .state_snapshot import MAX_STATE_BODY, decode_state

DIRECT_BASE = "/api/horeveil/direct/v1"
_COMPONENTS = ("@method", "@target-uri", "content-type", "content-digest", "horeveil-server-id")
_FIELDS = {"claim_id", "installation_id", "pairing_id", "server_id", "challenge", "public_key_spki"}
_METADATA_FIELDS = {"phone_metadata", "calendar_revision"}
_METADATA_CAPABILITY = "Horeveil-Phone-Metadata"
_METADATA_RESULT = "Horeveil-Phone-Metadata-Result"
EVENT_CAPABILITY = "Horeveil-Events"
EVENT_ACCESS = "Horeveil-Events-Access"
EVENT_STREAM = "Horeveil-Event-Stream-Id"
CATALOG_CAPABILITY = "Horeveil-Catalog"
EVENT_EXTENSIONS = "Horeveil-Event-Extensions"
_SPKI = re.compile(r"[A-Za-z0-9_-]{122}", re.ASCII)
_DIGEST = re.compile(r"sha-256=:[A-Za-z0-9+/]{43}=:", re.ASCII)


class _Key(HTTPSignatureKeyResolver):
    def __init__(self, pairing_id, public_key):
        self.pairing_id = str(pairing_id)
        self.public_key = public_key

    def resolve_public_key(self, key_id):
        return self.public_key if key_id == self.pairing_id else None


class _Verifier(HTTPMessageVerifier):
    def validate_created_and_expires(self, sig_input, max_age=None):
        # Apply the Horéveil window below, after authenticating these parameters.
        return None


def _verify(request, body, operation, pairing_id, public_key, origin, server_id):
    try:
        key = load_der_public_key(public_key)
        if (not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1)
                or key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo) != public_key):
            raise InvalidPairingCredential("Invalid key")
        headers = {name: _single_header(request, name) for name in (
            "Content-Type", "Content-Digest", "Signature", "Signature-Input", "Horeveil-Server-Id",
        )}
        if headers["Horeveil-Server-Id"] != str(server_id) or not _DIGEST.fullmatch(headers["Content-Digest"]):
            raise InvalidPairingCredential("Invalid signed headers")
        if "," in headers["Signature"] or "," in headers["Signature-Input"]:
            raise InvalidPairingCredential("Expected one signature")
        target = f"{origin}{DIRECT_BASE}/{operation}"
        message = SimpleNamespace(method=request.method, url=target, headers=headers)
        verifier = _Verifier(signature_algorithm=algorithms.ECDSA_P256_SHA256, key_resolver=_Key(pairing_id, key))
        result, = verifier.verify(message, max_age=None, expect_tag=f"horeveil-{operation}-v1",
                                  expect_label="sig1", require_components=_COMPONENTS, body=body)
        parameters = result.parameters
        if set(parameters) != {"created", "expires", "nonce", "keyid", "tag", "alg"}:
            raise InvalidPairingCredential("Incomplete signature")
        now = int(time())
        created, expires = parameters["created"], parameters["expires"]
        nonce = _uuid(parameters["nonce"])
        if (nonce.version != 4 or type(created) is not int or type(expires) is not int
                or not created < expires <= created + 120):
            raise InvalidPairingCredential("Invalid signature window")
        if not now - 120 <= created <= now + 30 or expires < now - 30:
            raise PairingClockSkew("Signature outside the accepted window")
        return nonce, expires + 30, now
    except PairingClockSkew:
        raise
    except (InvalidSignature, UnsupportedAlgorithm, ValueError, TypeError):
        raise InvalidPairingCredential("Invalid signature") from None


def _source(request):
    try:
        return ip_address(request.remote) if request.remote else None
    except ValueError:
        return None


class SignedPairingHttp(PairingHttp):
    def __init__(self, registry, phone_metadata: PhoneMetadataStore, events: RealtimeReceiver | None = None):
        super().__init__(registry, local_source=_source, direct=True)
        self._phone_metadata = phone_metadata
        self._events = events
        self._event_ingress = PairingHttp(registry, local_source=_source, direct=True)
        self._catalog_ingress = PairingHttp(registry, local_source=_source, direct=True)
        self._states_ingress = PairingHttp(registry, local_source=_source, direct=True)

    async def states(self, request: web.Request, hass) -> web.Response:
        if self._events is None:
            return _response({"error": "not_found"}, 404)

        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/states":
                raise _InvalidRequest
            pairing_id, secret = _credential(request)
            _, body = await _read_json(request, None, max_body=MAX_STATE_BODY)

            def verify(key, origin, server_id):
                return _verify(request, body, "states", pairing_id, key, origin, server_id)

            async def publish(association):
                try:
                    snapshot = decode_state(body)
                except ValueError:
                    return _response({"result": "invalid_state"}, 400)
                try:
                    status, result = await self._events.states.async_receive(association, snapshot, body)
                except (HomeAssistantError, OSError):
                    return _response({"result": "state_storage_unavailable"}, 503)
                return _response(result, status)

            return await _finish_publication(
                hass, self._registry.async_publish_direct(pairing_id, secret, verify, publish, catalog=True),
            )

        return await self._states_ingress._run(request, handler)

    async def events(self, request: web.Request, hass) -> web.Response:
        events = self._events
        if events is None:
            return _response({"error": "not_found"}, 404)

        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/events":
                raise _InvalidRequest
            arrival = events.arrival()
            pairing_id, secret = _credential(request)
            payload, body = await _read_json(request, None, max_body=MAX_EVENT_BODY)

            def verify(key, origin, server_id):
                return _verify(request, body, "events", pairing_id, key, origin, server_id)

            async def publish(association):
                try:
                    event = parse_event(payload, allow_catalog=True)
                except ValueError:
                    return _response({"result": "invalid_event"}, 400)
                try:
                    status, result = await events.async_receive(association, event, arrival)
                except (HomeAssistantError, OSError):
                    return _response({"result": "event_storage_unavailable"}, 503)
                return _response({"result": result}, status)

            return await _finish_publication(
                hass, self._registry.async_publish_direct(pairing_id, secret, verify, publish, event=True),
            )

        return await self._event_ingress._run(request, handler)

    async def catalog(self, request: web.Request, hass) -> web.Response:
        events = self._events
        if events is None:
            return _response({"error": "not_found"}, 404)

        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/catalog":
                raise _InvalidRequest
            pairing_id, secret = _credential(request)
            payload, body = await _read_json(request, None, max_body=MAX_CATALOG_BODY)

            def verify(key, origin, server_id):
                return _verify(request, body, "catalog", pairing_id, key, origin, server_id)

            async def publish(association):
                try:
                    catalogue = parse_catalog(payload, body)
                except ValueError:
                    return _response({"result": "invalid_catalog"}, 400)
                try:
                    status, result = await events.async_receive_catalog(association, catalogue, body)
                except (HomeAssistantError, OSError):
                    return _response({"result": "catalog_storage_unavailable"}, 503)
                return _response(result, status)

            return await _finish_publication(
                hass, self._registry.async_publish_direct(pairing_id, secret, verify, publish, catalog=True),
            )

        return await self._catalog_ingress._run(request, handler)

    async def calendar(self, request: web.Request, hass, find_receiver) -> web.Response:
        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/calendar":
                raise _InvalidRequest
            pairing_id, secret = _credential(request)
            try:
                body = await async_read_snapshot_body(request)
            except SnapshotRequestError as error:
                return _reply(error.status, error.result)

            def verify(key, origin, server_id):
                return _verify(request, body, "calendar", pairing_id, key, origin, server_id)

            async def publish(association):
                receiver = await find_receiver(pairing_id)
                if receiver is None:
                    return _reply(HTTPStatus.FORBIDDEN, "source_not_authorized")

                async def record(snapshot):
                    await self._phone_metadata.async_update(pairing_id, snapshot.phone_metadata, snapshot.revision)

                return await receiver.async_handle_direct(
                    body, pairing_id, association.installation_id, on_accepted=record,
                )

            return await _finish_publication(hass, self._registry.async_publish_calendar(pairing_id, secret, verify, publish))

        return await self._run(request, handler)

    async def signed(self, request: web.Request, operation: str) -> web.Response:
        async def handler(request):
            if request.raw_path != f"{DIRECT_BASE}/{operation}":
                raise _InvalidRequest
            pairing_id, secret = _credential(request)
            fields = _FIELDS if operation == "enroll" else {"confirmed"} if operation == "activate" else set()
            payload, body = await _read_json(
                request, fields, alternative_fields=_METADATA_FIELDS if operation == "status" else None,
            )
            enrollment = None
            on_active_status = None
            metadata_result = None
            on_signed_status = None
            event_access = "unavailable"
            stream_id = None
            catalog_headers = {"Horeveil-Catalog-Status": "unavailable"}
            states_headers = {"Horeveil-States-Access": "unavailable"}
            if operation == "status" and self._events is not None:
                async def on_signed_status():
                    nonlocal event_access, stream_id, catalog_headers, states_headers
                    try:
                        stream_id = await self._events.async_stream(pairing_id)
                    except (HomeAssistantError, OSError):
                        return
                    event_access = "enabled" if stream_id else "disabled"
                    try:
                        catalog_headers = await self._events.async_catalog_status(pairing_id)
                    except (HomeAssistantError, OSError):
                        pass
                    try:
                        states_headers = await self._events.states.async_status(pairing_id)
                    except (HomeAssistantError, OSError):
                        pass

            if "phone_metadata" in payload:
                revision = payload["calendar_revision"]
                if type(revision) is not int or not 0 <= revision <= MAX_REVISION:
                    raise _InvalidRequest

                async def on_active_status():
                    nonlocal metadata_result
                    metadata_result = await self._phone_metadata.async_update(
                        pairing_id, payload["phone_metadata"], revision, via_status=True,
                    )

            if operation == "activate" and payload["confirmed"] is not True:
                raise _InvalidRequest
            if operation == "enroll":
                encoded = payload["public_key_spki"]
                if not isinstance(encoded, str) or not _SPKI.fullmatch(encoded):
                    raise _InvalidRequest
                key = urlsafe_b64decode(encoded + "==")
                if (len(key) != 91 or urlsafe_b64encode(key).decode().rstrip("=") != encoded
                        or _uuid(payload["pairing_id"]) != pairing_id
                        or _uuid(payload["server_id"]) != self._registry.server_id):
                    raise _InvalidRequest
                _decode_32(payload["challenge"])
                enrollment = (key, _uuid(payload["claim_id"]), _uuid(payload["installation_id"]), payload["challenge"])

            def verify(key, origin, server_id):
                return _verify(request, body, operation, pairing_id, key, origin, server_id)

            state = await self._registry.async_direct_request(
                pairing_id, secret, operation, verify, enrollment=enrollment, on_active_status=on_active_status,
                **({"on_signed_status": on_signed_status} if on_signed_status else {}),
            )
            response = _response({"pairing_id": str(pairing_id), "server_id": str(self._registry.server_id),
                                  "state": state.value, "profile": "signed-v1"})
            if operation == "status" and state is PairingStatus.ACTIVE:
                response.headers[_METADATA_CAPABILITY] = "1"
                if metadata_result is not None:
                    response.headers[_METADATA_RESULT] = metadata_result
                if self._events is not None:
                    response.headers[EVENT_CAPABILITY] = "1"
                    response.headers[EVENT_ACCESS] = event_access
                    response.headers[CATALOG_CAPABILITY] = "1"
                    response.headers[EVENT_EXTENSIONS] = "catalog-consent-1, active-mode-1"
                    response.headers.update(catalog_headers)
                    response.headers["Horeveil-States"] = "1"
                    response.headers.update(states_headers)
                    if stream_id is not None:
                        response.headers[EVENT_STREAM] = stream_id
            return response

        return await self._run(request, handler)


async def _finish_publication(hass, operation):
    task = hass.async_create_task(operation)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Finish the tracked transaction without logging request data.
        await asyncio.gather(task, return_exceptions=True)
        raise
