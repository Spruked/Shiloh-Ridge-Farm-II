"""Initialize the farm's local CertSig Ed25519 signing key once."""

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


key_path = Path(os.environ.get("CERTSIG_PRIVATE_KEY_PATH", "vault_system/secrets/certsig_ed25519.pem"))
key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
os.chmod(key_path.parent, 0o700)
if key_path.exists():
    raise SystemExit("CertSig key already exists; refusing to replace it.")

private_key = Ed25519PrivateKey.generate()
pem = private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
)
fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "wb") as key_file:
    key_file.write(pem)
os.chmod(key_path, 0o600)
print("CertSig signing key initialized in the ignored vault secrets directory.")
