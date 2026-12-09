# Farm CertSig

Farm certificates use an Ed25519 digital signature over canonical JSON fields: certificate number, issue time, design, livestock snapshot, and SHA-256 record hash. The signature envelope stores its algorithm, public key identifier, public key, and detached signature. Public certificate lookup validates both the record hash and signature. The public key is available at `/api/certificate-commerce/certsig/public-key`.

## Key handling

The one-time private key is stored at `vault_system/secrets/certsig_ed25519.pem` with mode `0600`. That directory is ignored by Git and Docker build context and is bind-mounted into the backend only at runtime. Initialize a key once with:

```sh
python3 scripts/init_certsig_key.py
```

Do not regenerate a key over an existing key. Keep an encrypted off-host backup with the farm's other signing credentials. Losing the key does not alter previously stored certificates, but stops new signed issuance. The signer verifies old certificates using each certificate's embedded public key; clients should compare its key ID with the key published by the farm.

## Paid checkout configuration

Add `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` to the private Compose environment file. Configure Stripe to send `checkout.session.completed` and `checkout.session.expired` to:

```text
/api/certificate-commerce/stripe-webhook
```

The backend checks the webhook HMAC, session ID, amount, currency, and paid state before issuing a certificate or advancing a transfer. Issuance is $25 and an ownership transfer request is $10. If payment or signing configuration is missing, the checkout endpoint refuses to start a purchase. Never use a live card charge as a development verification step.

Ownership entries are append-only events created for a paid farm issuance and after an intended recipient accepts a paid transfer. They document farm-system records and do not independently establish legal title.
