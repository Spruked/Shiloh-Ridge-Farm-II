"""Paid issuance and append-only customer ownership history for farm certificates."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from stripe_signatures import stripe_webhook_is_valid


DESIGNS = {
    "heritage", "registry", "ranch", "pasture", "prestige", "presidential",
    "english", "western", "platinum", "signature",
}
ISSUANCE_PRICE_CENTS = 2500
TRANSFER_PRICE_CENTS = 1000


class CheckoutRequest(BaseModel):
    breeder_name: str = Field(min_length=1, max_length=120)
    farm_name: str = Field(min_length=1, max_length=120)
    farm_logo: str = Field(default="", max_length=1_400_000)
    name: str = Field(min_length=1, max_length=120)
    tag_number: str = Field(min_length=1, max_length=80)
    animal_type: str = Field(default="", max_length=60)
    breed: str = Field(default="", max_length=100)
    sex: str = Field(default="", max_length=40)
    date_of_birth: str = Field(default="", max_length=40)
    color: str = Field(default="", max_length=120)
    sire_name: str = Field(default="", max_length=120)
    sire_tag: str = Field(default="", max_length=80)
    dam_name: str = Field(default="", max_length=120)
    dam_tag: str = Field(default="", max_length=80)
    registration_number: str = Field(default="", max_length=120)
    owner: str = Field(default="", max_length=120)
    design: str = "heritage"

    @field_validator("breeder_name", "farm_name", "name", "tag_number")
    @classmethod
    def required_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("farm_logo")
    @classmethod
    def validate_logo(cls, value):
        if value and not value.startswith(("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")):
            raise ValueError("Farm logo must be a PNG, JPEG, or WebP image.")
        return value


class TransferRequest(BaseModel):
    recipient_email: EmailStr


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sign_revision(event: Dict[str, Any], signer: Callable) -> Dict[str, Any]:
    digest_body = {key: value for key, value in event.items() if key not in {"hash", "certsig"}}
    event["hash"] = hashlib.sha256(json.dumps(digest_body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    event["certsig"] = signer(event)
    return event


def _revision_valid(event: Dict[str, Any], verifier: Callable) -> bool:
    digest_body = {key: value for key, value in event.items() if key not in {"hash", "certsig"}}
    digest = hashlib.sha256(json.dumps(digest_body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    return digest == event.get("hash") and verifier(event)


def create_certificate_commerce_router(
    db: Any,
    verify_customer_token: Callable,
    verify_token: Callable,
    make_snapshot: Callable[[Dict[str, Any]], Dict[str, str]],
    digest_certificate: Callable[[Dict[str, Any]], str],
    sign_certificate: Callable[[Dict[str, Any]], Dict[str, str]],
    sign_ownership_revision: Callable[[Dict[str, Any]], Dict[str, str]],
    verify_signature: Callable[[Dict[str, Any]], bool],
    verify_ownership_revision: Callable[[Dict[str, Any]], bool],
    get_public_key: Callable[[], Dict[str, str]],
) -> APIRouter:
    router = APIRouter(prefix="/api/certificate-commerce", tags=["certificate commerce"])

    @router.post("/checkout")
    async def create_checkout(payload: CheckoutRequest, customer=Depends(verify_customer_token)):
        stripe_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
        if not stripe_key:
            raise HTTPException(status_code=503, detail="Card checkout is not configured.")
        try:
            get_public_key()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="CertSig signing key is not initialized.") from exc
        if payload.design not in DESIGNS:
            raise HTTPException(status_code=400, detail="Choose one of the ten available certificate designs.")
        animal = payload.model_dump()
        snapshot = make_snapshot(animal)
        snapshot.update({
            "breeder_name": payload.breeder_name.strip(),
            "farm_name": payload.farm_name.strip(),
            "farm_logo": payload.farm_logo,
            "owner": payload.owner.strip() or payload.breeder_name.strip(),
        })

        customer_id = customer["account"]["id"]
        email = customer["account"]["email"].lower()
        purchase_id = str(uuid.uuid4())
        now = _utcnow()
        purchase = {
            "id": purchase_id,
            "customer_id": customer_id,
            "customer_email": email,
            "snapshot": snapshot,
            "design": payload.design,
            "amount_total": ISSUANCE_PRICE_CENTS,
            "currency": "usd",
            "status": "checkout_pending",
            "created_at": now,
            "updated_at": now,
        }
        await db.certificate_purchases.insert_one({**purchase, "_id": purchase_id})
        origin = os.environ.get("PUBLIC_SITE_URL", "https://shilohridgekatahdins.com").rstrip("/")
        fields = {
            "mode": "payment",
            "success_url": f"{origin}/account/dashboard?certificate_checkout=success&session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{origin}/certificates?certificate_checkout=cancelled",
            "customer_email": email,
            "client_reference_id": purchase_id,
            "expires_at": str(int(time.time()) + 3600),
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][unit_amount]": str(ISSUANCE_PRICE_CENTS),
            "line_items[0][price_data][product_data][name]": f"Livestock certificate — {snapshot['tag']}",
            "line_items[0][price_data][product_data][description]": f"One signed livestock certificate for {snapshot['name']} from {snapshot['farm_name']}, including one selected design.",
            "metadata[purchase_id]": purchase_id,
            "metadata[customer_id]": customer_id,
            "metadata[animal_tag]": snapshot["tag"],
        }
        try:
            response = await asyncio.to_thread(
                requests.post,
                "https://api.stripe.com/v1/checkout/sessions",
                data=fields,
                auth=(stripe_key, ""),
                headers={"Idempotency-Key": f"certificate-purchase-{purchase_id}"},
                timeout=20,
            )
            response.raise_for_status()
            session = response.json()
            if not session.get("id") or not session.get("url"):
                raise ValueError("Stripe response did not include a hosted checkout session.")
        except Exception as exc:
            await db.certificate_purchases.delete_one({"id": purchase_id, "status": "checkout_pending"})
            raise HTTPException(status_code=502, detail="The payment provider could not create checkout. No certificate order was placed.") from exc
        await db.certificate_purchases.update_one(
            {"id": purchase_id},
            {"$set": {"stripe_session_id": session["id"], "updated_at": _utcnow()}},
        )
        return {"checkout_url": session["url"], "session_id": session["id"], "amount_cents": ISSUANCE_PRICE_CENTS, "currency": "usd"}

    @router.post("/demo", status_code=201)
    async def create_demo_certificate(payload: CheckoutRequest, customer=Depends(verify_customer_token)):
        """Create a locally signed, clearly marked demonstration certificate without payment."""
        if payload.design not in DESIGNS:
            raise HTTPException(status_code=400, detail="Choose one of the ten available certificate designs.")
        try:
            get_public_key()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="CertSig signing key is not initialized.") from exc

        account = customer["account"]
        snapshot = make_snapshot(payload.model_dump())
        snapshot.update({
            "breeder_name": payload.breeder_name,
            "farm_name": payload.farm_name,
            "farm_logo": payload.farm_logo,
            "owner": payload.owner.strip() or payload.breeder_name,
        })
        certificate_id = "SRF-DEMO-" + uuid.uuid4().hex[:16].upper()
        issued = _utcnow()
        record = {
            "certificate": certificate_id,
            "issued": issued,
            "design": payload.design,
            "snapshot": snapshot,
            "current_owner_id": account["id"],
            "current_owner_email": account["email"].lower(),
            "status": "demo",
            "demo": True,
        }
        record["hash"] = digest_certificate(record)
        record["certsig"] = sign_certificate(record)
        await db.commercial_certificates.insert_one({**record, "_id": certificate_id})
        event = _sign_revision({
            "id": f"demo:{certificate_id}",
            "certificate": certificate_id,
            "from_owner": account["email"].lower(),
            "from_owner_id": account["id"],
            "to_owner": account["email"].lower(),
            "to_owner_id": account["id"],
            "recorded_at": issued,
            "source": "demo_certificate_created",
        }, sign_ownership_revision)
        await db.certificate_ownership_events.insert_one({**event, "_id": event["id"]})
        return {key: record[key] for key in ("certificate", "issued", "design", "snapshot", "hash", "certsig", "demo")}

    @router.post("/customer/certificates/{certificate}/regenerate/checkout")
    async def regenerate_certificate_checkout(certificate: str, customer=Depends(verify_customer_token)):
        owner_id = customer["account"]["id"]
        cert_id = certificate.strip().upper()
        cert = await db.commercial_certificates.find_one({"_id": cert_id, "current_owner_id": owner_id}, {"_id": 0})
        if not cert:
            raise HTTPException(status_code=404, detail="Certificate is not owned by this account.")
        if cert.get("demo"):
            raise HTTPException(status_code=409, detail="Demo certificates cannot be regenerated as paid records. Complete paid checkout to issue a commercial certificate.")
        stripe_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
        if not stripe_key:
            raise HTTPException(status_code=503, detail="Card checkout is not configured.")
        request_id = str(uuid.uuid4())
        request_doc = {"id": request_id, "certificate": cert_id, "customer_id": owner_id, "status": "checkout_pending", "created_at": _utcnow()}
        await db.certificate_regeneration_requests.insert_one({**request_doc, "_id": request_id})
        origin = os.environ.get("PUBLIC_SITE_URL", "https://shilohridgekatahdins.com").rstrip("/")
        fields = {
            "mode": "payment", "success_url": f"{origin}/account/dashboard?certificate_regeneration=success&session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{origin}/account/dashboard?certificate_regeneration=cancelled", "customer_email": customer["account"]["email"].lower(),
            "client_reference_id": request_id, "expires_at": str(int(time.time()) + 3600),
            "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][unit_amount]": str(TRANSFER_PRICE_CENTS),
            "line_items[0][price_data][product_data][name]": f"Signed certificate regeneration — {cert_id}",
            "metadata[kind]": "certificate_regeneration", "metadata[regeneration_request_id]": request_id,
            "metadata[certificate]": cert_id,
        }
        try:
            response = await asyncio.to_thread(requests.post, "https://api.stripe.com/v1/checkout/sessions", data=fields,
                auth=(stripe_key, ""), headers={"Idempotency-Key": f"certificate-regeneration-{request_id}"}, timeout=20)
            response.raise_for_status()
            session = response.json()
            if not session.get("id") or not session.get("url"):
                raise ValueError("Stripe response did not include a hosted checkout session.")
        except Exception as exc:
            await db.certificate_regeneration_requests.delete_one({"id": request_id, "status": "checkout_pending"})
            raise HTTPException(status_code=502, detail="The payment provider could not create checkout. No regeneration order was placed.") from exc
        await db.certificate_regeneration_requests.update_one({"id": request_id}, {"$set": {"stripe_session_id": session["id"]}})
        return {"checkout_url": session["url"], "session_id": session["id"], "amount_cents": TRANSFER_PRICE_CENTS, "currency": "usd"}

    @router.post("/stripe-webhook")
    async def stripe_webhook(request: Request):
        secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
        if not secret:
            raise HTTPException(status_code=503, detail="Payment webhook is not configured.")
        raw = await request.body()
        signature = request.headers.get("Stripe-Signature", "")
        if not stripe_webhook_is_valid(raw, signature, secret):
            raise HTTPException(status_code=400, detail="Invalid payment signature.")
        try:
            event = json.loads(raw)
            session = event["data"]["object"]
        except (ValueError, KeyError, TypeError):
            raise HTTPException(status_code=400, detail="Invalid payment event.")
        purchase_id = (session.get("metadata") or {}).get("purchase_id") or session.get("client_reference_id")
        metadata = session.get("metadata") or {}
        if event.get("type") == "checkout.session.expired":
            if metadata.get("kind") == "ownership_transfer":
                await db.certificate_transfer_requests.update_one(
                    {"id": metadata.get("transfer_request_id"), "stripe_session_id": session.get("id"), "status": "checkout_pending"},
                    {"$set": {"status": "expired", "resolved_at": _utcnow()}},
                )
            elif metadata.get("kind") == "certificate_regeneration":
                await db.certificate_regeneration_requests.update_one(
                    {"id": metadata.get("regeneration_request_id"), "stripe_session_id": session.get("id"), "status": "checkout_pending"},
                    {"$set": {"status": "expired", "resolved_at": _utcnow()}},
                )
            elif purchase_id:
                await db.certificate_purchases.update_one(
                    {"id": purchase_id, "stripe_session_id": session.get("id"), "status": "checkout_pending"},
                    {"$set": {"status": "expired", "updated_at": _utcnow()}},
                )
            return {"received": True, "status": "expired"}
        if event.get("type") != "checkout.session.completed":
            return {"received": True}
        if not purchase_id:
            raise HTTPException(status_code=400, detail="Payment event is missing its purchase reference.")
        if metadata.get("kind") == "ownership_transfer":
            transfer_id = metadata.get("transfer_request_id")
            transfer = await db.certificate_transfer_requests.find_one({"id": transfer_id}, {"_id": 0}) if transfer_id else None
            if not transfer:
                raise HTTPException(status_code=404, detail="Ownership transfer request was not found.")
            if transfer.get("status") in {"pending", "accepted"}:
                return {"received": True, "status": transfer["status"]}
            if session.get("payment_status") != "paid":
                return {"received": True, "status": "awaiting_payment"}
            if (
                session.get("id") != transfer.get("stripe_session_id")
                or session.get("currency") != "usd"
                or session.get("amount_total") != TRANSFER_PRICE_CENTS
            ):
                await db.certificate_transfer_requests.update_one(
                    {"id": transfer_id}, {"$set": {"status": "payment_review", "resolved_at": _utcnow()}},
                )
                return {"received": True, "status": "payment_review"}
            await db.certificate_transfer_requests.update_one(
                {"id": transfer_id, "status": "checkout_pending"},
                {"$set": {"status": "pending", "paid_at": _utcnow()}},
            )
            return {"received": True, "status": "pending_acceptance"}
        if metadata.get("kind") == "certificate_regeneration":
            request_id = metadata.get("regeneration_request_id")
            request_doc = await db.certificate_regeneration_requests.find_one({"id": request_id}, {"_id": 0}) if request_id else None
            if not request_doc:
                raise HTTPException(status_code=404, detail="Certificate regeneration request was not found.")
            if request_doc.get("status") == "completed":
                return {"received": True, "status": "regenerated", "certificate": request_doc.get("replacement_certificate")}
            if session.get("payment_status") != "paid":
                return {"received": True, "status": "awaiting_payment"}
            if session.get("id") != request_doc.get("stripe_session_id") or session.get("currency") != "usd" or session.get("amount_total") != TRANSFER_PRICE_CENTS:
                await db.certificate_regeneration_requests.update_one({"id": request_id}, {"$set": {"status": "payment_review", "resolved_at": _utcnow()}})
                return {"received": True, "status": "payment_review"}
            original = await db.commercial_certificates.find_one({"_id": request_doc["certificate"], "current_owner_id": request_doc["customer_id"]}, {"_id": 0})
            if not original:
                raise HTTPException(status_code=409, detail="Certificate ownership changed during regeneration checkout.")
            replacement_id = "SRF-OWN-" + uuid.uuid4().hex[:16].upper()
            regenerated = {
                "certificate": replacement_id, "issued": _utcnow(), "design": original["design"],
                "snapshot": original["snapshot"], "parent_certificate": original["certificate"],
                "current_owner_id": original["current_owner_id"], "current_owner_email": original["current_owner_email"],
                "status": "issued",
            }
            regenerated["hash"] = digest_certificate(regenerated)
            regenerated["certsig"] = sign_certificate(regenerated)
            await db.commercial_certificates.insert_one({**regenerated, "_id": replacement_id})
            revision = _sign_revision({
                "id": f"regeneration:{request_id}", "certificate": replacement_id,
                "from_owner": original["current_owner_email"], "from_owner_id": original["current_owner_id"],
                "to_owner": original["current_owner_email"], "to_owner_id": original["current_owner_id"],
                "recorded_at": regenerated["issued"], "source": "verified_paid_regeneration",
                "source_reference": session["id"], "previous_certificate": original["certificate"],
            }, sign_ownership_revision)
            await db.certificate_ownership_events.update_one({"id": revision["id"]}, {"$setOnInsert": revision}, upsert=True)
            await db.certificate_regeneration_requests.update_one({"id": request_id}, {"$set": {"status": "completed", "replacement_certificate": replacement_id, "resolved_at": regenerated["issued"]}})
            return {"received": True, "status": "regenerated", "certificate": replacement_id}
        purchase = await db.certificate_purchases.find_one({"id": purchase_id}, {"_id": 0})
        if not purchase:
            raise HTTPException(status_code=404, detail="Certificate purchase was not found.")
        if session.get("payment_status") != "paid":
            return {"received": True, "status": "awaiting_payment"}
        if (
            session.get("id") != purchase.get("stripe_session_id")
            or session.get("currency") != purchase.get("currency")
            or session.get("amount_total") != purchase.get("amount_total")
        ):
            await db.certificate_purchases.update_one(
                {"id": purchase_id}, {"$set": {"status": "payment_review", "updated_at": _utcnow()}},
            )
            return {"received": True, "status": "payment_review"}
        existing = await db.commercial_certificates.find_one({"purchase_id": purchase_id}, {"_id": 0})
        if existing:
            certificate_id = existing["certificate"]
            issued = existing["issued"]
        else:
            certificate_id = "SRF-OWN-" + uuid.uuid4().hex[:16].upper()
            issued = _utcnow()
            record = {
                "certificate": certificate_id,
                "issued": issued,
                "design": purchase["design"],
                "snapshot": purchase["snapshot"],
                "purchase_id": purchase_id,
                "current_owner_id": purchase["customer_id"],
                "current_owner_email": purchase["customer_email"],
                "status": "issued",
            }
            record["hash"] = digest_certificate(record)
            record["certsig"] = sign_certificate(record)
            try:
                await db.commercial_certificates.insert_one({**record, "_id": certificate_id})
            except Exception:
                existing = await db.commercial_certificates.find_one({"purchase_id": purchase_id}, {"_id": 0})
                if not existing:
                    raise
                certificate_id = existing["certificate"]
                issued = existing["issued"]
        initial_event = _sign_revision({
                "id": f"initial:{purchase_id}",
                "certificate": certificate_id,
                "from_owner": purchase["customer_email"],
                "from_owner_id": purchase["customer_id"],
                "to_owner": purchase["customer_email"],
                "to_owner_id": purchase["customer_id"],
                "recorded_at": issued,
                "source": "certificate_issued",
                "source_reference": session["id"],
            }, sign_ownership_revision)
        await db.certificate_ownership_events.update_one(
            {"id": f"initial:{purchase_id}"},
            {"$setOnInsert": initial_event},
            upsert=True,
        )
        await db.certificate_purchases.update_one(
            {"id": purchase_id, "status": {"$ne": "paid_issued"}},
            {"$set": {"status": "paid_issued", "certificate": certificate_id, "updated_at": issued}},
        )
        return {"received": True, "certificate": certificate_id}

    @router.get("/verify/{certificate}")
    async def verify_commercial_certificate(certificate: str):
        record = await db.commercial_certificates.find_one({"_id": certificate.strip().upper()}, {"_id": 0})
        if not record:
            raise HTTPException(status_code=404, detail="Certificate not found.")
        if digest_certificate(record) != record.get("hash"):
            raise HTTPException(status_code=409, detail="Certificate record integrity check failed.")
        if not verify_signature(record):
            raise HTTPException(status_code=409, detail="Certificate CertSig signature verification failed.")
        fields = ("certificate", "issued", "design", "snapshot", "hash", "certsig")
        return {key: record[key] for key in fields + (("demo",) if record.get("demo") else ())}

    @router.get("/certsig/public-key")
    async def certsig_public_key():
        try:
            return get_public_key()
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="CertSig signing key is not initialized.") from exc

    @router.get("/customer/certificates")
    async def customer_certificates(customer=Depends(verify_customer_token)):
        return await db.commercial_certificates.find(
            {"current_owner_id": customer["account"]["id"]},
            {"_id": 0, "purchase_id": 0, "current_owner_id": 0, "current_owner_email": 0},
        ).sort("issued", -1).to_list(500)

    @router.get("/admin/purchases")
    async def admin_certificate_purchases(username=Depends(verify_token)):
        return await db.certificate_purchases.find(
            {}, {"_id": 0, "id": 1, "customer_email": 1, "livestock_id": 1, "snapshot": 1, "design": 1, "amount_total": 1, "currency": 1, "status": 1, "certificate": 1, "created_at": 1, "updated_at": 1},
        ).sort("created_at", -1).to_list(500)

    @router.get("/admin/transfers")
    async def admin_certificate_transfers(username=Depends(verify_token)):
        return await db.certificate_transfer_requests.find(
            {}, {"_id": 0, "checkout_url": 0},
        ).sort("requested_at", -1).to_list(500)

    @router.get("/customer/checkout/{session_id}")
    async def customer_checkout_status(session_id: str, customer=Depends(verify_customer_token)):
        owner_id = customer["account"]["id"]
        purchase = await db.certificate_purchases.find_one(
            {"stripe_session_id": session_id, "customer_id": owner_id},
            {"_id": 0, "status": 1, "certificate": 1},
        )
        if purchase:
            return {"status": purchase["status"], "certificate": purchase.get("certificate")}
        transfer = await db.certificate_transfer_requests.find_one(
            {"stripe_session_id": session_id, "from_owner_id": owner_id},
            {"_id": 0, "status": 1, "certificate": 1},
        )
        if transfer:
            return {"status": transfer["status"], "certificate": transfer["certificate"]}
        regeneration = await db.certificate_regeneration_requests.find_one(
            {"stripe_session_id": session_id, "customer_id": owner_id},
            {"_id": 0, "status": 1, "replacement_certificate": 1},
        )
        if regeneration:
            return {"status": "regenerated" if regeneration["status"] == "completed" else regeneration["status"], "certificate": regeneration.get("replacement_certificate")}
        raise HTTPException(status_code=404, detail="Checkout session not found for this customer account.")

    @router.get("/customer/certificates/{certificate}/ownership")
    async def certificate_ownership_history(certificate: str, customer=Depends(verify_customer_token)):
        cert = await db.commercial_certificates.find_one(
            {"_id": certificate.strip().upper(), "current_owner_id": customer["account"]["id"]}, {"_id": 0, "certificate": 1, "parent_certificate": 1},
        )
        if not cert:
            raise HTTPException(status_code=404, detail="Certificate not found in this customer account.")
        chain = []
        cursor = cert
        seen = set()
        while cursor and cursor.get("certificate") not in seen:
            current_id = cursor.get("certificate")
            if not current_id:
                break
            seen.add(current_id)
            chain.append(current_id)
            parent = cursor.get("parent_certificate")
            cursor = await db.commercial_certificates.find_one({"_id": parent}, {"_id": 0, "certificate": 1, "parent_certificate": 1}) if parent else None
        events = await db.certificate_ownership_events.find({"certificate": {"$in": chain}}, {"_id": 0}).sort("recorded_at", 1).to_list(None)
        for event in events:
            event["signature_status"] = "verified" if _revision_valid(event, verify_ownership_revision) else "legacy_unsigned" if not event.get("certsig") else "invalid"
            if event["signature_status"] == "invalid":
                raise HTTPException(status_code=409, detail="An ownership revision signature could not be verified.")
        return events

    @router.post("/customer/certificates/{certificate}/transfers", status_code=201)
    async def request_certificate_transfer(certificate: str, payload: TransferRequest, customer=Depends(verify_customer_token)):
        cert_id = certificate.strip().upper()
        owner_id = customer["account"]["id"]
        cert = await db.commercial_certificates.find_one({"_id": cert_id, "current_owner_id": owner_id}, {"_id": 0})
        if not cert:
            raise HTTPException(status_code=404, detail="Certificate is not owned by this account.")
        if cert.get("demo"):
            raise HTTPException(status_code=409, detail="Demo certificates cannot be transferred. Complete paid checkout to issue an ownership-transferable certificate.")
        recipient_email = str(payload.recipient_email).lower()
        recipient = await db.customer_accounts.find_one({"email": recipient_email}, {"_id": 0, "id": 1})
        if not recipient:
            raise HTTPException(status_code=404, detail="The new owner must create a farm customer account first.")
        if recipient["id"] == owner_id:
            raise HTTPException(status_code=400, detail="Choose a different customer account.")
        pending = await db.certificate_transfer_requests.find_one(
            {"certificate": cert_id, "from_owner_id": owner_id, "to_owner_id": recipient["id"], "status": {"$in": ["pending", "checkout_pending"]}},
            {"_id": 0, "id": 1, "status": 1, "checkout_url": 1},
        )
        if pending:
            return {"id": pending["id"], "status": pending["status"], "checkout_url": pending.get("checkout_url")}
        stripe_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
        if not stripe_key:
            raise HTTPException(status_code=503, detail="Card checkout is not configured.")
        request_id = str(uuid.uuid4())
        transfer_doc = {
            "id": request_id,
            "certificate": cert_id,
            "from_owner_id": owner_id,
            "from_owner_email": customer["account"]["email"].lower(),
            "to_owner_id": recipient["id"],
            "to_owner_email": recipient_email,
            "status": "checkout_pending",
            "requested_at": _utcnow(),
        }
        await db.certificate_transfer_requests.insert_one({**transfer_doc, "_id": request_id})
        origin = os.environ.get("PUBLIC_SITE_URL", "https://shilohridgekatahdins.com").rstrip("/")
        fields = {
            "mode": "payment",
            "success_url": f"{origin}/account/dashboard?transfer_checkout=success&session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{origin}/account/dashboard?transfer_checkout=cancelled",
            "customer_email": customer["account"]["email"].lower(),
            "client_reference_id": request_id,
            "expires_at": str(int(time.time()) + 3600),
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][unit_amount]": str(TRANSFER_PRICE_CENTS),
            "line_items[0][price_data][product_data][name]": f"Livestock certificate ownership transfer — {cert_id}",
            "metadata[kind]": "ownership_transfer",
            "metadata[transfer_request_id]": request_id,
            "metadata[certificate]": cert_id,
        }
        try:
            response = await asyncio.to_thread(
                requests.post, "https://api.stripe.com/v1/checkout/sessions", data=fields,
                auth=(stripe_key, ""), headers={"Idempotency-Key": f"certificate-transfer-{request_id}"}, timeout=20,
            )
            response.raise_for_status()
            session = response.json()
            if not session.get("id") or not session.get("url"):
                raise ValueError("Stripe response did not include a hosted checkout session.")
        except Exception as exc:
            await db.certificate_transfer_requests.delete_one({"id": request_id, "status": "checkout_pending"})
            raise HTTPException(status_code=502, detail="The payment provider could not create checkout. No transfer order was placed.") from exc
        await db.certificate_transfer_requests.update_one(
            {"id": request_id}, {"$set": {"stripe_session_id": session["id"], "checkout_url": session["url"], "amount_total": TRANSFER_PRICE_CENTS}},
        )
        return {"id": request_id, "status": "checkout_pending", "checkout_url": session["url"], "amount_cents": TRANSFER_PRICE_CENTS, "currency": "usd"}

    @router.get("/customer/transfers")
    async def pending_certificate_transfers(customer=Depends(verify_customer_token)):
        return await db.certificate_transfer_requests.find(
            {"to_owner_id": customer["account"]["id"], "status": "pending"}, {"_id": 0},
        ).sort("requested_at", -1).to_list(100)

    @router.post("/customer/transfers/{request_id}/accept")
    async def accept_certificate_transfer(request_id: str, customer=Depends(verify_customer_token)):
        recipient_id = customer["account"]["id"]
        transfer = await db.certificate_transfer_requests.find_one(
            {"id": request_id, "to_owner_id": recipient_id, "status": "pending"}, {"_id": 0},
        )
        if not transfer:
            raise HTTPException(status_code=404, detail="Pending transfer request not found.")
        cert_id = transfer["certificate"]
        now = _utcnow()
        result = await db.commercial_certificates.update_one(
            {"_id": cert_id, "current_owner_id": transfer["from_owner_id"]},
            {"$set": {"current_owner_id": recipient_id, "current_owner_email": customer["account"]["email"].lower()}},
        )
        if result.modified_count != 1:
            current = await db.commercial_certificates.find_one({"_id": cert_id}, {"_id": 0, "current_owner_id": 1})
            if not current or current.get("current_owner_id") != recipient_id:
                await db.certificate_transfer_requests.update_one({"id": request_id, "status": "pending"}, {"$set": {"status": "superseded", "resolved_at": now}})
                raise HTTPException(status_code=409, detail="The certificate owner changed before this request was accepted.")
        revision = _sign_revision({
                "id": f"transfer:{request_id}",
                "certificate": cert_id,
                "from_owner": transfer["from_owner_email"],
                "from_owner_id": transfer["from_owner_id"],
                "to_owner": customer["account"]["email"].lower(),
                "to_owner_id": recipient_id,
                "recorded_at": now,
                "source": "accepted_customer_transfer",
                "source_reference": request_id,
            }, sign_ownership_revision)
        await db.certificate_ownership_events.update_one(
            {"id": f"transfer:{request_id}"},
            {"$setOnInsert": revision},
            upsert=True,
        )
        await db.certificate_transfer_requests.update_one(
            {"id": request_id, "status": "pending"}, {"$set": {"status": "accepted", "resolved_at": now}},
        )
        return {"certificate": cert_id, "status": "accepted", "recorded_at": now}

    return router
