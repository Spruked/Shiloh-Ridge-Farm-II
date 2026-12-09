import hashlib
import hmac
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import certsig
from stripe_signatures import stripe_webhook_is_valid


def test_certsig_verifies_certificate_and_rejects_tampering(monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(certsig, "_load_private_key", lambda: key)
    record = {
        "certificate": "SRF-OWN-TEST",
        "issued": "2026-12-09T12:00:00+00:00",
        "design": "heritage",
        "snapshot": {"tag": "TEST-1", "sire": "Sire", "dam": "Dam"},
        "hash": hashlib.sha256(b"certificate data").hexdigest(),
    }
    record["certsig"] = certsig.sign_certificate(record)
    assert certsig.verify_certificate_signature(record)
    record["snapshot"]["tag"] = "ALTERED"
    assert not certsig.verify_certificate_signature(record)


def test_stripe_webhook_signature_and_timestamp():
    now = 1_800_000_000
    payload = json.dumps({"type": "checkout.session.completed"}).encode()
    secret = "whsec_test_only"
    digest = hmac.new(secret.encode(), str(now).encode() + b"." + payload, "sha256").hexdigest()
    assert stripe_webhook_is_valid(payload, f"t={now},v1={digest}", secret, now=now)
    assert not stripe_webhook_is_valid(payload + b" ", f"t={now},v1={digest}", secret, now=now)
    assert not stripe_webhook_is_valid(payload, f"t={now - 301},v1={digest}", secret, now=now)
