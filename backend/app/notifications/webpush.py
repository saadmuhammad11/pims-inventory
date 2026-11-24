"""Web push: the transport for browsers and installed web apps.

Three standards, implemented here with `cryptography` and `httpx`:
  - RFC 8291 / 8188: the message is encrypted for the one browser it is for
    (aes128gcm), so the push service that relays it (Google, Mozilla, Apple,
    Microsoft) cannot read it;
  - RFC 8292 (VAPID): a short-lived signed token tells the push service which
    server is sending;
  - RFC 8030: one HTTPS POST to the device's endpoint.

This is the one place in the backend that talks to the internet (the owner's
decision of 2026-11-19 - see CLAUDE.md). Keep what it sends small.
"""

import base64
import json
import os
import struct
import time
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.models.notifications import PushSubscription
from app.notifications.push import PushFailed, PushMessage, SubscriptionGone

RECORD_SIZE = 4096
# One record, less the 86-byte header, the 16-byte tag and the padding byte.
MAX_PAYLOAD = RECORD_SIZE - 86 - 16 - 1
VAPID_LIFETIME_SECONDS = 12 * 3600  # push services refuse more than 24 h
# The subscription no longer exists (uninstalled, permission withdrawn,
# expired), or was made for a different server key: it will never work again.
GONE = {403, 404, 410}


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def load_private_key(encoded: str) -> ec.EllipticCurvePrivateKey:
    """The VAPID private key as stored in .env: the raw 32-byte scalar, base64url."""
    return ec.derive_private_key(int.from_bytes(b64url_decode(encoded), "big"), ec.SECP256R1())


def public_key_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def valid_keys(p256dh: str, auth: str) -> bool:
    """Is this a usable pair of browser keys? (A P-256 point and a 16-byte secret.)"""
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(p256dh))
        return len(b64url_decode(auth)) == 16
    except (ValueError, TypeError):
        return False


def _hkdf(length: int, salt: bytes, info: bytes, key: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(key)


def encrypt(payload: bytes, p256dh: str, auth: str) -> bytes:
    """RFC 8291: `payload` as a single aes128gcm record only that browser can open."""
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"push payload is {len(payload)} bytes; the limit is {MAX_PAYLOAD}")
    receiver_bytes = b64url_decode(p256dh)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_bytes)
    sender = ec.generate_private_key(ec.SECP256R1())  # fresh for every message
    sender_bytes = public_key_bytes(sender.public_key())
    salt = os.urandom(16)

    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = _hkdf(
        32, b64url_decode(auth), b"WebPush: info\x00" + receiver_bytes + sender_bytes, shared
    )
    key = _hkdf(16, salt, b"Content-Encoding: aes128gcm\x00", ikm)
    nonce = _hkdf(12, salt, b"Content-Encoding: nonce\x00", ikm)
    # 0x02 marks the end of the last (here: only) record.
    sealed = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    header = salt + struct.pack(">IB", RECORD_SIZE, len(sender_bytes)) + sender_bytes
    return header + sealed


class WebPushChannel:
    """Sends to one browser subscription. Transport only - who is told what is
    decided in services/notifications."""

    name = "webpush"

    def __init__(
        self, *, public_key: str, private_key: str, subject: str, timeout: float, ttl_seconds: int
    ) -> None:
        self._public_key = public_key
        self._private_key = load_private_key(private_key)
        self._subject = subject
        self._timeout = timeout
        self._ttl = ttl_seconds
        self._client: httpx.Client | None = None

    def open(self) -> None:
        """One connection pool for a whole batch (`services/notifications.deliver`
        opens and closes it): a push service is a handful of hosts, so a batch
        reuses a few TLS connections instead of making one per device."""
        if self._client is None:
            self._client = httpx.Client(timeout=self._timeout, follow_redirects=False)

    def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client.close()

    def _authorization(self, endpoint: str) -> str:
        parts = urlsplit(endpoint)
        token = jwt.encode(
            {
                "aud": f"{parts.scheme}://{parts.netloc}",
                "exp": int(time.time()) + VAPID_LIFETIME_SECONDS,
                "sub": self._subject,
            },
            self._private_key,
            algorithm="ES256",
        )
        return f"vapid t={token}, k={self._public_key}"

    def send(self, subscription: PushSubscription, message: PushMessage) -> None:
        if not subscription.p256dh or not subscription.auth:
            raise SubscriptionGone("the subscription has no keys")
        body = encrypt(
            json.dumps(message.payload(), separators=(",", ":")).encode(),
            subscription.p256dh,
            subscription.auth,
        )
        headers = {
            "Authorization": self._authorization(subscription.endpoint),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(self._ttl),
            "Urgency": "normal",
        }
        client = self._client
        try:
            if client is not None:
                response = client.post(subscription.endpoint, content=body, headers=headers)
            else:
                response = httpx.post(
                    subscription.endpoint,
                    content=body,
                    headers=headers,
                    timeout=self._timeout,
                    follow_redirects=False,
                )
        except (httpx.HTTPError, RuntimeError) as exc:
            # No internet, DNS, timeout... The device is probably fine.
            # (RuntimeError: the batch's deadline passed and its connections
            # were closed under this request.)
            raise PushFailed(type(exc).__name__) from exc
        if response.status_code in GONE:
            raise SubscriptionGone(f"push service answered {response.status_code}")
        if response.status_code >= 300:
            raise PushFailed(f"push service answered {response.status_code}")
