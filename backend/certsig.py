"""Local CertSig envelope using Ed25519 signatures over canonical certificate data."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def _key_path() -> Path:
    configured = os.environ.get("CERTSIG_PRIVATE_KEY_PATH", "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[1] / "vault_system" / "secrets" / "certsig_ed25519.pem"


def _load_private_key() -> Ed25519PrivateKey:
    path = _key_path()
    try:
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    except FileNotFoundError as exc:
        raise RuntimeError("CertSig signing key is not initialized.") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise RuntimeError("CertSig signing key must be Ed25519.")
    return key


def _payload(record: Dict[str, Any]) -> bytes:
    body = {key: record[key] for key in ("certificate", "issued", "design", "snapshot", "hash")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _raw_public_key(key: Ed25519PublicKey) -> bytes:
    return key.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)


def public_key_document() -> Dict[str, str]:
    public_key = _raw_public_key(_load_private_key().public_key())
    return {
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(public_key).hexdigest()[:24],
        "public_key": _b64(public_key),
    }


def sign_certificate(record: Dict[str, Any]) -> Dict[str, str]:
    private_key = _load_private_key()
    public_key = _raw_public_key(private_key.public_key())
    return {
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(public_key).hexdigest()[:24],
        "public_key": _b64(public_key),
        "signature": _b64(private_key.sign(_payload(record))),
    }


def verify_certificate_signature(record: Dict[str, Any]) -> bool:
    envelope = record.get("certsig") or {}
    if envelope.get("algorithm") != "Ed25519":
        return False
    try:
        public_key_bytes = _unb64(envelope["public_key"])
        if hashlib.sha256(public_key_bytes).hexdigest()[:24] != envelope.get("key_id"):
            return False
        Ed25519PublicKey.from_public_bytes(public_key_bytes).verify(_unb64(envelope["signature"]), _payload(record))
        return True
    except (KeyError, ValueError, TypeError):
        return False
    except Exception:
        return False
