# Checkout_Module_v1/app.py

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from models import OrderCreate, ProductPydantic, CouponPydantic, Base, OrderDB, Product, Coupon
from payment_router import process_payment, confirm_payment
from order_ledger import register_product, get_product, create_coupon, get_coupon, apply_coupon, get_ledger
from config import settings
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import uuid
import stripe
from database import engine, SessionLocal
from sqlalchemy.orm import Session
import json

stripe.api_key = settings.STRIPE_SECRET_KEY

# Database setup (SQLite for demo)
from database import engine
from sqlalchemy.orm import sessionmaker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Initialize missing tables without destroying existing orders.
# Existing schema changes require an explicit, separately reviewed migration.
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

app = FastAPI()
app.mount("/static", StaticFiles(directory="."), name="static")

@app.get("/admin")
def admin_dashboard():
    return FileResponse("admin.html")

@app.post("/register-product")
def register_product_endpoint(product: ProductPydantic):
    # TODO: Auth via X-App-Key header
    try:
        registered = register_product(product.model_dump())
        return {"status": "registered", "product": registered.ppid}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/create-coupon")
def create_coupon_endpoint(coupon: CouponPydantic):
    # TODO: Admin auth
    try:
        created = create_coupon(coupon.model_dump())
        return {"status": "created", "coupon": created.code}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# Temporary in-memory storage
orders = {}

@app.post("/checkout")
def checkout(order: OrderCreate, db: Session = Depends(get_db)):
    try:
        # Validate product
        product = get_product(order.product_id)
        if not product or not product.active:
            raise HTTPException(status_code=400, detail="Invalid or inactive product ID")

        # Infer app_type from PPID
        try:
            app_code = order.product_id.split('-')[1]
            inferred_app_type = settings.APP_CODE_MAP[app_code]
        except (IndexError, KeyError):
            raise HTTPException(status_code=400, detail="Invalid PPID structure or unknown app code")

        # Check ownership
        if inferred_app_type != product.app_type:
            raise HTTPException(status_code=403, detail="Product belongs to a different app")

        # Apply coupon if provided
        effective_base = product.base_price_usd
        if order.coupon_code:
            coupon = get_coupon(order.coupon_code)
            if not coupon:
                raise HTTPException(status_code=400, detail="Invalid coupon")
            try:
                effective_base = apply_coupon(coupon, effective_base, inferred_app_type, order.source_app)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))

        # Calculate tax (US only, simplified)
        tax_rate = 0.08 if product.tax_category == "standard" else 0.0
        tax_amount = effective_base * tax_rate
        expected_total = effective_base + tax_amount

        # Check price variance (penny rounding tolerance)
        price_diff = abs(order.final_price_usd - expected_total)
        if price_diff > 0.01:  # $0.01 tolerance for rounding
            raise HTTPException(status_code=400, detail="Price variance too high")

        result = process_payment(order.model_copy(update={"final_price_usd": expected_total}), db, product, inferred_app_type, tax_amount)
        if result.get("status") == "error":
            raise HTTPException(status_code=502, detail="Payment initiation failed")
        order_id = result.get("order_id", str(uuid.uuid4()))
        if result.get("status") == "fiat_pending":
            # Persist the authoritative expected payment before returning its URL.
            db.add(OrderDB(
                id=str(uuid.uuid4()),
                order_id=order_id,
                product_id=product.ppid,
                app_type=inferred_app_type,
                final_price_usd=expected_total,
                tax_amount=tax_amount,
                payment_method="fiat",
                status="pending",
                stripe_session_id=result["stripe_session_id"],
            ))
            db.commit()
        else:
            orders[order_id] = {"order": order, "app_type": inferred_app_type, "product": product}

        # Customize response
        response = {
            "order_id": order_id,
            "timestamp": datetime.utcnow().isoformat(),
            "payment_details": result,
            "product_name": product.product_name,
            "subtotal_usd": effective_base,
            "tax_amount_usd": tax_amount,
            "total_usd": expected_total,
            "logo_url": product.product_metadata.get("logo_url") if product.product_metadata else None,
            "custom_msg": (product.product_metadata.get("lang_strings", {}).get("checkout_msg") if product.product_metadata else None) or "Proceeding to payment..."
        }
        return response
    except Exception as e:
        print(f"Error in checkout: {e}")
        raise

def _confirm_paid_stripe_session(session, db: Session):
    """Only a verified Stripe session can transition a persisted fiat order."""
    metadata = session.get("metadata") or {}
    order_id = metadata.get("order_id")
    if not order_id:
        raise HTTPException(status_code=400, detail="Missing checkout order reference")
    order = db.query(OrderDB).filter(OrderDB.order_id == order_id).first()
    if order is None:
        # A webhook arriving before the pending order is committed must retry.
        raise HTTPException(status_code=503, detail="Checkout order not available")
    expected_cents = int((Decimal(str(order.final_price_usd)) * 100).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    ))
    if (
        order.payment_method != "fiat"
        or session.get("id") != order.stripe_session_id
        or metadata.get("product_id") != order.product_id
        or metadata.get("app_type") != order.app_type
        or session.get("currency") != "usd"
        or session.get("amount_total") != expected_cents
        or session.get("mode") != "payment"
    ):
        raise HTTPException(status_code=400, detail="Stripe payment does not match order")
    if session.get("payment_status") != "paid":
        return {"status": "fiat_pending"}
    intent = session.get("payment_intent")
    if not isinstance(intent, str) or not intent:
        raise HTTPException(status_code=400, detail="Missing payment intent")
    if order.status == "paid":
        if order.stripe_payment_intent_id != intent:
            raise HTTPException(status_code=409, detail="Payment intent mismatch")
        return {"status": "fiat_confirmed"}
    if order.status != "pending":
        raise HTTPException(status_code=409, detail="Order not payable")
    changed = db.query(OrderDB).filter(
        OrderDB.order_id == order_id,
        OrderDB.status == "pending",
    ).update({
        OrderDB.status: "paid",
        OrderDB.stripe_payment_intent_id: intent,
        OrderDB.confirmed_at: datetime.utcnow(),
    }, synchronize_session=False)
    db.commit()
    if not changed:
        db.expire_all()
        current = db.query(OrderDB).filter(OrderDB.order_id == order_id).first()
        if not current or current.status != "paid" or current.stripe_payment_intent_id != intent:
            raise HTTPException(status_code=409, detail="Conflicting payment state")
    return {"status": "fiat_confirmed"}


@app.post("/confirm/{order_id}")
def confirm(order_id: str, db: Session = Depends(get_db)):
    persisted = db.query(OrderDB).filter(OrderDB.order_id == order_id).first()
    if persisted and persisted.payment_method == "fiat":
        if not persisted.stripe_session_id:
            raise HTTPException(status_code=409, detail="Order has no Stripe session")
        try:
            session = stripe.checkout.Session.retrieve(persisted.stripe_session_id)
        except stripe.error.StripeError as exc:
            raise HTTPException(status_code=502, detail="Payment verification unavailable") from exc
        result = _confirm_paid_stripe_session(session, db)
    else:
        # Preserve the existing crypto path; it needs a separate security review.
        order_data = orders.get(order_id)
        if not order_data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = order_data["order"]
        if order.payment_method.value == "fiat":
            raise HTTPException(status_code=409, detail="No durable fiat order")
        result = confirm_payment(order_id, order, order_data["app_type"], order_data["product"])
    return {
        "order_id": order_id,
        "timestamp": datetime.utcnow().isoformat(),
        "confirmation_details": result,
    }


@app.post("/stripe-webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    if not sig_header or not settings.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=400, detail="Webhook verification unavailable")
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid payload")
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid signature")

    if event["type"] in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        _confirm_paid_stripe_session(event["data"]["object"], db)
    return {"status": "success"}


@app.get("/success")
def success(order_id: str = None):
    if order_id:
        return {"message": "Checkout returned. Payment must be verified server-side."}
    return {"message": "Checkout returned. Payment verification required."}

@app.get("/cancel")
def cancel():
    return {"message": "Payment cancelled"}

@app.get("/admin/products")
def list_products(db: Session = Depends(get_db)):
    products = db.query(Product).all()
    return [{"id": p.id, "ppid": p.ppid, "app_type": p.app_type, "product_name": p.product_name, "base_price_usd": p.base_price_usd, "tax_category": p.tax_category, "active": p.active} for p in products]

@app.get("/admin/coupons")
def list_coupons(db: Session = Depends(get_db)):
    coupons = db.query(Coupon).all()
    result = []
    for c in coupons:
        result.append({
            "code": c.code,
            "discount_type": c.discount_type,
            "discount_value": c.discount_value,
            "target_apps": json.loads(c.target_apps),
            "source_apps": json.loads(c.source_apps) if c.source_apps else None,
            "max_uses": c.max_uses,
            "uses_count": c.uses_count,
            "expiry_date": c.expiry_date
        })
    return result

@app.get("/admin/orders")
def list_orders(db: Session = Depends(get_db)):
    orders = db.query(OrderDB).all()
    return [{"order_id": o.order_id, "product_id": o.product_id, "app_type": o.app_type, "subtotal_usd": o.final_price_usd - o.tax_amount, "tax_amount_usd": o.tax_amount, "total_usd": o.final_price_usd, "status": o.status, "tx_hash": o.tx_hash, "block_number": o.block_number, "block_hash": o.block_hash, "confirmed_at": o.confirmed_at} for o in orders]