# Local development secrets

Docker Compose requires a private `JWT_SECRET` from the ignored root `.env` file. The checked-in Compose configuration has no fallback secret, so the backend will not start with a predictable signing key.

Create the local file once:

```sh
umask 077
printf 'JWT_SECRET=%s\n' "$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" > .env
```

The development `.env` is ignored by Git and excluded from Docker build contexts. Do not replace an existing `.env` unless intentionally rotating the secret; rotation invalidates existing login tokens. Production secrets belong in the deployment platform's protected environment or secret manager.

Paid certificate issuance and transfers also require Stripe test/live API and webhook signing keys in the backend environment. Without them, checkout and webhook routes fail closed. CertSig uses the local Ed25519 private key at `vault_system/secrets/certsig_ed25519.pem`; preserve it in the private vault and do not commit it.
