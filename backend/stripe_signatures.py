"""Stripe webhook HMAC verification, isolated from application dependencies."""

import hashlib
import hmac
import time


def stripe_webhook_is_valid(payload: bytes, signature_header: str, secret: str, now: int | None = None) -> bool:
    fields = {}
    for item in signature_header.split(","):
        key, sep, value = item.partition("=")
        if sep:
            fields.setdefault(key, []).append(value)
    timestamps = fields.get("t", [])
    signatures = fields.get("v1", [])
    if not timestamps or not signatures:
        return False
    try:
        timestamp = int(timestamps[0])
    except ValueError:
        return False
    current_time = int(time.time()) if now is None else now
    if abs(current_time - timestamp) > 300:
        return False
    expected = hmac.new(secret.encode(), timestamps[0].encode() + b"." + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, value) for value in signatures)
