from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request, status, UploadFile, File, Form
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
try:
    from dotenv import load_dotenv
except Exception:
    def load_dotenv(*_args, **_kwargs):
        return False
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio
import os
import logging
import smtplib
import ssl
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import List, Optional, Dict, Any
import requests
import uuid
import json
import io
from urllib.parse import urlparse, unquote
import hashlib
from datetime import datetime, timezone, timedelta
import jwt
from passlib.context import CryptContext
import base64
from fastapi.responses import FileResponse
import tempfile
from fpdf import FPDF
from email.message import EmailMessage
try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except Exception:  # pragma: no cover - runtime dependency check
    Image = None
    ImageDraw = None
    ImageFont = None
    ImageOps = None

# Import new routers
from inventory import router as inventory_router, set_inventory_db
from sales import router as sales_router, set_sales_db
from accounting import router as accounting_router, set_accounting_db
from butch_core import butch_skg
from butch_routes import router as butch_router
from butch_voice import butch_voice
from butcher_compat_routes import router as butcher_compat_router, set_butcher_db
try:
    from worker_chat_routes import router as worker_chat_router, set_worker_chat_db
except ModuleNotFoundError:
    worker_chat_router = None

    def set_worker_chat_db(_db):
        return None
from admin_orb_routes import router as admin_orb_router, warmup_shep_stack
from substrate_routes import router as substrate_router
try:
    from mobile_capture import router as mobile_capture_router, set_mobile_capture_db
except ModuleNotFoundError:
    mobile_capture_router = None

    def set_mobile_capture_db(_db):
        return None
ENABLE_GPU_ROUTES = os.environ.get("SHILOH_ENABLE_GPU_ROUTES", "").strip().lower() in ("1", "true", "yes", "on")
if ENABLE_GPU_ROUTES:
    try:
        from gpu_inference import router as gpu_router, warmup_gpu_stack
    except ModuleNotFoundError:
        gpu_router = None

        async def warmup_gpu_stack():
            return None
else:
    gpu_router = None

    async def warmup_gpu_stack():
        return None
try:
    from routes.farm_goal_routes import create_farm_goal_router
except ModuleNotFoundError:
    def create_farm_goal_router(_db):
        return APIRouter()
try:
    from routes.farm_pricing_routes import create_farm_pricing_router
except ModuleNotFoundError:
    def create_farm_pricing_router(_db):
        return APIRouter()

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Initialize database connections for routers
set_inventory_db(db)
set_sales_db(db)
set_accounting_db(db)
set_mobile_capture_db(db)
set_worker_chat_db(db)
set_butcher_db(db)

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer(auto_error=False)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = os.environ['JWT_SECRET']
ALGORITHM = "HS256"
ADMIN_AUTH_BYPASS = os.environ.get("ADMIN_AUTH_BYPASS", "false").strip().lower() in ("1", "true", "yes", "on")
ADMIN_BYPASS_USER = os.environ.get("ADMIN_BYPASS_USER", "owner")
USDA_API_KEY = os.environ.get("USDA_API_KEY")
DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3100",
    "http://127.0.0.1:3100",
    "http://localhost:3200",
    "http://127.0.0.1:3200",
    "https://shilohridgekatahdins.com",
    "https://www.shilohridgekatahdins.com",
]


def _load_cors_origins() -> List[str]:
    configured = [
        origin.strip()
        for origin in os.environ.get("CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    return list(dict.fromkeys([*DEFAULT_CORS_ORIGINS, *configured]))


CORS_ORIGINS = _load_cors_origins()
LOGIN_RATE_LIMIT_WINDOW = timedelta(minutes=15)
LOGIN_LOCKOUT_DURATION = timedelta(minutes=15)
MAX_FAILED_LOGIN_ATTEMPTS = 5
login_attempt_tracker: Dict[str, Dict[str, Any]] = {}

# Models
class AdminUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class AdminLogin(BaseModel):
    username: str
    password: str

class AdminPasswordChange(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=10, max_length=128)

class Token(BaseModel):
    access_token: str
    token_type: str

class CustomerAccount(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: EmailStr
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CustomerProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    customer_id: str
    email: EmailStr
    full_name: str
    phone: Optional[str] = None
    address: Optional[str] = None
    profile_image_url: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CustomerRegister(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    phone: Optional[str] = None
    address: Optional[str] = None

class CustomerLogin(BaseModel):
    email: EmailStr
    password: str

class CustomerProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None

class CustomerAuthResponse(BaseModel):
    access_token: str
    token_type: str
    profile: CustomerProfile

class SalesCustomerCreate(BaseModel):
    name: str
    address: str = ""
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    customer_type: str = "individual"
    notes: Optional[str] = None

class FarmPricingRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    species: str = "lamb"
    pricing_type: str = "hoof_live"
    market_price: float = 0.0
    market_unit: str = "per_live_lb"
    farm_cost_per_head: float = 0.0
    processing_cost_per_head: float = 0.0
    target_sale_price: float = 0.0
    estimated_weight: float = 0.0
    source_name: Optional[str] = None
    source_url: Optional[str] = None
    effective_date: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class Livestock(BaseModel):
    def registry_compliance(self):
        compliance = {
            "parents_registered": bool(getattr(self, "sire_tag", None) and getattr(self, "dam_tag", None) and getattr(self, "sire_name", None) and getattr(self, "dam_name", None) and getattr(self, "sire_tag", "") != "" and getattr(self, "dam_tag", "") != "" and getattr(self, "sire_tag", "") != "N/A" and getattr(self, "dam_tag", "") != "N/A"),
            "coat_type_ok": getattr(self, "coat_type", None) in ["A", "B"] if getattr(self, "animal_type") == "sheep" else True,
            "blood_percentage_ok": getattr(self, "blood_percentage", None) is not None and getattr(self, "blood_percentage", 0) >= 87.5 if getattr(self, "animal_type") in ["sheep", "hog", "cattle"] else True,
            "permanent_id": bool(getattr(self, "tag_number", None)),
            "inspected": bool(getattr(self, "inspected", None)),
            "eligible_for_registration": False,
            "eligible_for_recording": getattr(self, "blood_percentage", None) is not None and getattr(self, "blood_percentage", 0) >= 50.0 if getattr(self, "animal_type") in ["sheep", "hog", "cattle"] else True,
        }
        compliance["eligible_for_registration"] = (
            compliance["parents_registered"] and compliance["coat_type_ok"] and compliance["blood_percentage_ok"] and compliance["permanent_id"] and compliance["inspected"]
        )
        return compliance
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    animal_type: str  # sheep, hog, cattle, chicken, dog
    tag_number: str
    birth_type: Optional[str] = None  # Sg, Tw, Tr, Nat
    breeding_type: Optional[str] = None  # Nat, AI, ET
    genotype: Optional[str] = None  # RR, QR, QQ, N/A
    date_of_birth: Optional[str] = None
    sex: Optional[str] = None  # R, E, M, F
    sire_name: Optional[str] = None
    sire_tag: Optional[str] = None
    dam_name: Optional[str] = None
    dam_tag: Optional[str] = None
    registration_number: Optional[str] = None
    flock_id: Optional[str] = None
    coat_type: Optional[str] = None  # A, B, C, N/A
    blood_percentage: Optional[float] = None
    inspected: Optional[bool] = None
    transfer_info: Optional[Dict[str, Any]] = None  # {name, address}
    weight: Optional[float] = None
    color: Optional[str] = None
    bloodline: Optional[str] = None
    price: Optional[float] = None
    status: str = "available"  # available, sold, breeding_stock, not_for_sale
    photos: List[str] = []
    capture_photo_url: Optional[str] = None
    capture_document_url: Optional[str] = None
    capture_gps: Optional[str] = None
    capture_timestamp: Optional[str] = None
    capture_device: Optional[str] = None
    ai_confidence: Optional[float] = None
    capture_confidence: Optional[float] = None
    body_condition_score: Optional[float] = None
    estimated_weight_kg: Optional[float] = None
    tag_confidence: Optional[float] = None
    tag_color: Optional[str] = None
    requires_review: bool = False
    review_reasons: List[str] = []
    review_flags: List[str] = []
    uploaded_by: Optional[str] = None
    description: Optional[str] = None
    health_records: Optional[str] = None
    nft_minted: bool = False
    nft_token_id: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class LivestockCreate(BaseModel):
    animal_type: str  # sheep, hog, cattle, chicken, dog
    tag_number: str
    name: Optional[str] = None  # Frontend sends this
    birth_type: Optional[str] = None  # Sg, Tw, Tr, Nat
    breeding_type: Optional[str] = None  # Nat, AI, ET
    genotype: Optional[str] = None  # RR, QR, QQ, N/A
    date_of_birth: Optional[str] = None
    sex: Optional[str] = None  # R, E, M, F - backend standard
    gender: Optional[str] = None  # Frontend sends this, map to sex
    sire_name: Optional[str] = None
    sire_tag: Optional[str] = None
    sire: Optional[str] = None  # Frontend sends this, map to sire_name
    dam_name: Optional[str] = None
    dam_tag: Optional[str] = None
    dam: Optional[str] = None  # Frontend sends this, map to dam_name
    registration_number: Optional[str] = None
    flock_id: Optional[str] = None
    coat_type: Optional[str] = None  # A, B, C, N/A
    blood_percentage: Optional[float] = None
    inspected: Optional[bool] = None
    transfer_info: Optional[Dict[str, Any]] = None  # {name, address}
    weight: Optional[float] = None
    color: Optional[str] = None
    bloodline: Optional[str] = None
    price: Optional[float] = None
    status: str = "available"
    photos: List[str] = []
    capture_photo_url: Optional[str] = None
    capture_document_url: Optional[str] = None
    capture_gps: Optional[str] = None
    capture_timestamp: Optional[str] = None
    capture_device: Optional[str] = None
    ai_confidence: Optional[float] = None
    capture_confidence: Optional[float] = None
    body_condition_score: Optional[float] = None
    estimated_weight_kg: Optional[float] = None
    tag_confidence: Optional[float] = None
    tag_color: Optional[str] = None
    requires_review: bool = False
    review_reasons: List[str] = []
    review_flags: List[str] = []
    uploaded_by: Optional[str] = None
    description: Optional[str] = None
    health_records: Optional[str] = None

class LivestockSale(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    livestock_id: str
    animal_type: str
    tag_number: str
    buyer_name: str
    buyer_address: str
    buyer_phone: Optional[str] = None
    buyer_email: Optional[str] = None
    sale_price: float
    sale_date: str
    payment_method: str = "cash"  # cash, check, wire, card
    payment_status: str = "completed"  # pending, completed, failed
    bill_of_sale_generated: bool = False
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class LivestockSaleCreate(BaseModel):
    livestock_id: str
    buyer_name: str
    buyer_address: str
    buyer_phone: Optional[str] = None
    buyer_email: Optional[str] = None
    sale_price: float
    sale_date: str
    payment_method: str = "cash"
    payment_status: str = "completed"
    notes: Optional[str] = None

class AccountingRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: str  # income, expense, asset, liability, equity
    category: str  # livestock_sales, feed, veterinary, equipment, etc.
    description: str
    amount: float
    date: str
    reference_id: Optional[str] = None  # livestock_id, invoice_id, etc.
    payment_method: Optional[str] = None
    vendor_customer: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class AccountingRecordCreate(BaseModel):
    type: str
    category: str
    description: str
    amount: float
    date: str
    reference_id: Optional[str] = None
    payment_method: Optional[str] = None
    vendor_customer: Optional[str] = None
    notes: Optional[str] = None

class ContactForm(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default=str(uuid.uuid4()))
    name: str
    email: EmailStr
    phone: Optional[str] = None
    message: str
    inquiry_type: str = "general"  # general, offer, animal_inquiry
    animal_id: Optional[str] = None
    offer_amount: Optional[float] = None
    status: str = "new"  # new, read, responded
    created_at: datetime = Field(default=datetime.now(timezone.utc))

class ContactFormCreate(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = None
    message: str
    inquiry_type: str = "general"  # general, offer, animal_inquiry
    animal_id: Optional[str] = None
    offer_amount: Optional[float] = None

class ContactSubmissionResponse(BaseModel):
    contact: ContactForm
    notification_sent: bool
    notification_error: Optional[str] = None

class TransferContactForm(BaseModel):
    animal_id: str
    buyer_name: str
    buyer_address: str
    message: Optional[str] = None

class AboutContent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = "about_page"
    title: str = "About Shiloh Ridge Farm"
    content: str
    mission: Optional[str] = None
    history: Optional[str] = None
    updated_at: datetime = Field(default=datetime.now(timezone.utc))

class AboutContentUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    mission: Optional[str] = None
    history: Optional[str] = None

class BlogContent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = "blog_page"
    title: str = "Farm Blog"
    posts: List[Dict[str, Any]] = Field(default_factory=list)
    updated_at: datetime = Field(default=datetime.now(timezone.utc))

class BlogContentUpdate(BaseModel):
    title: Optional[str] = None
    posts: Optional[List[Dict[str, Any]]] = None

class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = "site_settings"
    usda_api_key: Optional[str] = None
    email_api_key: Optional[str] = None
    ticker_api_key: Optional[str] = None
    livestock_api_key: Optional[str] = None
    polygon_wallet_address: Optional[str] = None
    polygon_api_key: Optional[str] = None
    updated_at: datetime = Field(default=datetime.now(timezone.utc))

class SettingsUpdate(BaseModel):
    usda_api_key: Optional[str] = None
    email_api_key: Optional[str] = None
    ticker_api_key: Optional[str] = None
    livestock_api_key: Optional[str] = None
    polygon_wallet_address: Optional[str] = None
    polygon_api_key: Optional[str] = None

class NFTRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    livestock_id: str
    token_id: Optional[str] = None
    contract_address: Optional[str] = None
    transaction_hash: Optional[str] = None
    metadata_uri: Optional[str] = None
    image_uri: Optional[str] = None
    status: str = "pending"  # pending, minting, minted, failed
    created_at: datetime = Field(default=datetime.now(timezone.utc))
    updated_at: datetime = Field(default=datetime.now(timezone.utc))

class NFTMintRequest(BaseModel):
    livestock_id: str

class Product(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str  # "Eggs", "Half Hog", "Whole Hog", "Sheep Meat", "Lamb Meat"
    category: str  # "eggs", "hog", "sheep"
    type: str  # "half_hog", "whole_hog", "eggs", "sheep_meat", "lamb_meat"
    description: str
    # price_per_unit/unit are used for simple products. For cut-based products use `cuts`.
    price_per_unit: Optional[float] = None
    unit: Optional[str] = None  # "dozen", "pound", "each"
    # Optional per-cut pricing structure. Example:
    # {"loin": {"normalized": 3.5, "premium": 4.5}, "belly": {"normalized": 2.75, "premium": 3.75}}
    cuts: Optional[Dict[str, Dict[str, float]]] = Field(default_factory=dict)
    min_order_quantity: int = 1
    max_order_quantity: Optional[int] = None
    available_quantity: Optional[int] = None  # None means unlimited/pre-order
    is_available: bool = True
    estimated_lead_time: str  # "2-4 weeks", "4-8 weeks", etc.
    photos: List[str] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ProductCreate(BaseModel):
    name: str
    category: str
    type: str
    description: str
    price_per_unit: Optional[float] = None
    unit: Optional[str] = None
    cuts: Optional[Dict[str, Dict[str, float]]] = {}
    min_order_quantity: int = 1
    max_order_quantity: Optional[int] = None
    available_quantity: Optional[int] = None
    is_available: bool = True
    estimated_lead_time: str
    photos: List[str] = []

class OrderItem(BaseModel):
    product_id: str
    quantity: int
    cut: Optional[str] = None
    pricing_tier: str = "normalized"  # "normalized" or "premium"
    price_per_unit: Optional[float] = None


class Order(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    customer_name: str
    customer_email: EmailStr
    customer_phone: str
    customer_address: str
    customer_id: Optional[str] = None
    order_items: List[Dict[str, Any]]  # stored as dicts with selected cut/pricing
    total_amount: float
    status: str = "pending"  # pending, confirmed, processing, ready, completed, cancelled
    notes: Optional[str] = None
    delivery_method: Optional[str] = None
    preferred_pickup_date: Optional[str] = None
    estimated_delivery: Optional[str] = None
    payment_method: Optional[str] = "fiat"
    payment_status: str = "pending"
    checkout_provider: Optional[str] = "farm_preorder"
    coupon_code: Optional[str] = None
    source_app: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OrderCreate(BaseModel):
    customer_name: str
    customer_email: EmailStr
    customer_phone: str
    customer_address: str
    order_items: List[OrderItem]
    notes: Optional[str] = None
    delivery_method: Optional[str] = None
    preferred_pickup_date: Optional[str] = None
    payment_method: Optional[str] = "fiat"
    coupon_code: Optional[str] = None
    source_app: Optional[str] = None

class Document(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    filename: str
    description: Optional[str] = None
    category: str  # "certificates", "reports", "applications", "other"
    file_path: str  # relative path from static files directory
    file_size: int
    mime_type: str
    is_public: bool = True  # whether visitors can download it
    uploaded_by: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class DocumentCreate(BaseModel):
    title: str
    description: Optional[str] = None
    category: str
    is_public: bool = True

# Helper functions
def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=7)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def create_customer_access_token(customer_id: str, email: str) -> str:
    return create_access_token({
        "sub": customer_id,
        "email": email,
        "role": "customer",
    })


def _login_attempt_key(username: str, client_host: Optional[str]) -> str:
    return f"{username.strip().lower()}|{client_host or 'unknown'}"


def _prune_login_attempts(now: datetime) -> None:
    expired_keys = []
    for key, state in login_attempt_tracker.items():
        last_failed_at = state.get("last_failed_at")
        blocked_until = state.get("blocked_until")
        if blocked_until and blocked_until > now:
            continue
        if last_failed_at and now - last_failed_at <= LOGIN_RATE_LIMIT_WINDOW:
            continue
        expired_keys.append(key)

    for key in expired_keys:
        login_attempt_tracker.pop(key, None)


def _ensure_login_allowed(key: str, now: datetime) -> None:
    state = login_attempt_tracker.get(key)
    if not state:
        return

    blocked_until = state.get("blocked_until")
    if blocked_until and blocked_until > now:
        remaining_minutes = max(1, int((blocked_until - now).total_seconds() // 60))
        raise HTTPException(
            status_code=429,
            detail=f"Too many login attempts. Please wait about {remaining_minutes} minute(s) and try again.",
        )


def _record_failed_login(key: str, now: datetime) -> None:
    state = login_attempt_tracker.get(key, {"count": 0, "last_failed_at": now, "blocked_until": None})
    if state.get("last_failed_at") and now - state["last_failed_at"] > LOGIN_RATE_LIMIT_WINDOW:
        state["count"] = 0
        state["blocked_until"] = None

    state["count"] += 1
    state["last_failed_at"] = now

    if state["count"] >= MAX_FAILED_LOGIN_ATTEMPTS:
        state["blocked_until"] = now + LOGIN_LOCKOUT_DURATION

    login_attempt_tracker[key] = state


def _clear_failed_login(key: str) -> None:
    login_attempt_tracker.pop(key, None)


def _build_contact_notification_message(contact: ContactForm) -> EmailMessage:
    recipient = os.environ.get("CONTACT_NOTIFICATION_EMAIL", "shilohridgefarm@gmail.com").strip() or "shilohridgefarm@gmail.com"
    sender = os.environ.get("SMTP_FROM_EMAIL", "").strip() or os.environ.get("SMTP_USERNAME", "").strip()

    message = EmailMessage()
    message["Subject"] = f"New Shiloh Ridge contact: {contact.inquiry_type.replace('_', ' ').title()}"
    message["To"] = recipient
    if sender:
        message["From"] = sender
    if contact.email:
        message["Reply-To"] = str(contact.email)

    lines = [
        "A new contact form was submitted on Shiloh Ridge Farm.",
        "",
        f"Name: {contact.name}",
        f"Email: {contact.email}",
        f"Phone: {contact.phone or 'Not provided'}",
        f"Inquiry Type: {contact.inquiry_type}",
        f"Animal ID: {contact.animal_id or 'N/A'}",
        f"Offer Amount: {contact.offer_amount if contact.offer_amount is not None else 'N/A'}",
        "",
        "Message:",
        contact.message,
        "",
        f"Submitted At: {contact.created_at.isoformat()}",
        f"Contact Record ID: {contact.id}",
    ]
    message.set_content("\n".join(lines))
    return message


def send_contact_notification(contact: ContactForm) -> tuple[bool, Optional[str]]:
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_username = os.environ.get("SMTP_USERNAME", "").strip()
    smtp_password = os.environ.get("SMTP_PASSWORD", "").strip()
    smtp_from_email = os.environ.get("SMTP_FROM_EMAIL", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_use_ssl = os.environ.get("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
    smtp_use_tls = os.environ.get("SMTP_USE_TLS", "true").strip().lower() not in {"0", "false", "no"}

    if not smtp_host or not smtp_username or not smtp_password:
        return False, "SMTP is not configured"

    message = _build_contact_notification_message(contact)
    if smtp_from_email:
        message["From"] = smtp_from_email
    elif "From" not in message:
        message["From"] = smtp_username

    try:
        if smtp_use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ssl.create_default_context(), timeout=20) as server:
                server.login(smtp_username, smtp_password)
                server.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                server.ehlo()
                if smtp_use_tls:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(message)
        return True, None
    except Exception as exc:
        logger.exception("Failed to send contact notification email")
        return False, str(exc)


def _send_email_message(message: EmailMessage) -> tuple[bool, Optional[str]]:
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_username = os.environ.get("SMTP_USERNAME", "").strip()
    smtp_password = os.environ.get("SMTP_PASSWORD", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_use_ssl = os.environ.get("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
    smtp_use_tls = os.environ.get("SMTP_USE_TLS", "true").strip().lower() not in {"0", "false", "no"}

    if not smtp_host or not smtp_username or not smtp_password:
        return False, "SMTP is not configured"

    try:
        if smtp_use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ssl.create_default_context(), timeout=20) as server:
                server.login(smtp_username, smtp_password)
                server.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                server.ehlo()
                if smtp_use_tls:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(message)
        return True, None
    except Exception as exc:
        logger.exception("Failed to send email")
        return False, str(exc)


FARM_EMAIL = "shilohridgefarm@gmail.com"


def _notify_farm_new_order(order: Dict[str, Any]) -> None:
    sender = os.environ.get("SMTP_FROM_EMAIL", "").strip() or os.environ.get("SMTP_USERNAME", "").strip()
    msg = EmailMessage()
    msg["Subject"] = f"New order placed — {order.get('customer_name') or order.get('customer_email')}"
    msg["To"] = FARM_EMAIL
    if sender:
        msg["From"] = sender
    lines = [
        "A new order was placed on Shiloh Ridge Farm.",
        "",
        f"Customer: {order.get('customer_name') or '—'}",
        f"Email:    {order.get('customer_email') or '—'}",
        f"Phone:    {order.get('customer_phone') or '—'}",
        f"Address:  {order.get('customer_address') or '—'}",
        "",
        "Items:",
    ]
    for item in order.get("order_items", []):
        lines.append(
            f"  - {item.get('quantity', 0)} x {item.get('product_name') or item.get('product_id')}"
            f" @ ${float(item.get('price_per_unit', 0) or 0):.2f}"
        )
    lines.extend([
        "",
        f"Total: ${float(order.get('total_amount', 0) or 0):.2f}",
        f"Pickup date: {order.get('preferred_pickup_date') or 'Not specified'}",
        f"Notes: {order.get('notes') or '—'}",
    ])
    msg.set_content("\n".join(lines))
    _send_email_message(msg)


def _notify_farm_new_registration(full_name: Optional[str], email: str, phone: Optional[str]) -> None:
    sender = os.environ.get("SMTP_FROM_EMAIL", "").strip() or os.environ.get("SMTP_USERNAME", "").strip()
    msg = EmailMessage()
    msg["Subject"] = f"New customer account: {full_name or email}"
    msg["To"] = FARM_EMAIL
    if sender:
        msg["From"] = sender
    msg.set_content("\n".join([
        "A new customer account was created on Shiloh Ridge Farm.",
        "",
        f"Name:  {full_name or '—'}",
        f"Email: {email}",
        f"Phone: {phone or '—'}",
    ]))
    _send_email_message(msg)


def send_order_status_notification(order: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    if not order.get("customer_email"):
        return False, "Order has no customer email"

    sender = os.environ.get("SMTP_FROM_EMAIL", "").strip() or os.environ.get("SMTP_USERNAME", "").strip()
    message = EmailMessage()
    message["Subject"] = f"Shiloh Ridge Farm order update: {order.get('status', 'pending').title()}"
    message["To"] = order["customer_email"]
    message["Cc"] = FARM_EMAIL
    if sender:
        message["From"] = sender

    customer_name = order.get("customer_name") or "Customer"
    lines = [
        f"Hello {customer_name},",
        "",
        f"Your Shiloh Ridge Farm order #{order.get('id', '')[-8:]} is now marked as {order.get('status', 'pending')}.",
        "",
        "Order summary:",
    ]
    for item in order.get("order_items", []):
        lines.append(
            f"- {item.get('quantity', 0)} x {item.get('product_name') or item.get('product_id')} at ${float(item.get('price_per_unit', 0) or 0):.2f}"
        )
    lines.extend(
        [
            "",
            f"Estimated total: ${float(order.get('total_amount', 0) or 0):.2f}",
            f"Fulfillment method: {order.get('delivery_method') or 'To be confirmed'}",
            f"Preferred date: {order.get('preferred_pickup_date') or 'Not specified'}",
            "",
            "We will continue to email you as your order moves forward.",
            "",
            "Shiloh Ridge Farm",
            "Dominic Hanway",
        ]
    )
    message.set_content("\n".join(lines))
    return _send_email_message(message)


def generate_order_invoice_pdf(order: Dict[str, Any]) -> str:
    generated_dir = ROOT_DIR / "documents" / "generated_invoices"
    generated_dir.mkdir(parents=True, exist_ok=True)
    invoice_path = generated_dir / f"invoice_{order['id']}.pdf"
    logo_path = ROOT_DIR.parent / "frontend" / "public" / "ShilohRidgeFarmicon256.png"

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    if logo_path.exists():
      pdf.image(str(logo_path), x=12, y=10, w=24)

    pdf.set_font("Arial", "B", 18)
    pdf.set_text_color(61, 90, 61)
    pdf.cell(0, 12, "Shiloh Ridge Farm", ln=True, align="R")
    pdf.set_font("Arial", "", 10)
    pdf.set_text_color(70, 70, 70)
    pdf.cell(0, 6, "20705 Quebec Road, Maitland, Missouri 64466", ln=True, align="R")
    pdf.cell(0, 6, "dominichanway@gmail.com | (660) 254-6226", ln=True, align="R")

    pdf.ln(8)
    pdf.set_draw_color(61, 90, 61)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(8)

    pdf.set_text_color(95, 50, 22)
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "Customer Invoice", ln=True)
    pdf.set_text_color(50, 50, 50)
    pdf.set_font("Arial", "", 11)
    pdf.cell(0, 7, f"Invoice #: {order['id'][-8:].upper()}", ln=True)
    pdf.cell(0, 7, f"Created: {order.get('created_at', datetime.now(timezone.utc).isoformat())}", ln=True)
    pdf.cell(0, 7, f"Order Status: {order.get('status', 'pending').title()}", ln=True)

    pdf.ln(6)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(0, 8, "Customer Information", ln=True)
    pdf.set_font("Arial", "", 11)
    pdf.multi_cell(
        0,
        6,
        (
            f"{order.get('customer_name', '')}\n"
            f"{order.get('customer_email', '')}\n"
            f"{order.get('customer_phone', '')}\n"
            f"{order.get('customer_address', '')}"
        ),
    )

    pdf.ln(4)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(85, 8, "Item")
    pdf.cell(25, 8, "Qty", align="C")
    pdf.cell(35, 8, "Unit Price", align="R")
    pdf.cell(35, 8, "Subtotal", ln=True, align="R")
    pdf.set_font("Arial", "", 11)

    for item in order.get("order_items", []):
        product_name = item.get("product_name") or item.get("product_id", "")
        quantity = int(item.get("quantity", 0) or 0)
        price_per_unit = float(item.get("price_per_unit", 0) or 0)
        subtotal = quantity * price_per_unit
        pdf.cell(85, 8, str(product_name)[:38])
        pdf.cell(25, 8, str(quantity), align="C")
        pdf.cell(35, 8, f"${price_per_unit:.2f}", align="R")
        pdf.cell(35, 8, f"${subtotal:.2f}", ln=True, align="R")

    pdf.ln(4)
    pdf.set_font("Arial", "B", 12)
    pdf.cell(145, 8, "Estimated Total", align="R")
    pdf.cell(35, 8, f"${float(order.get('total_amount', 0) or 0):.2f}", ln=True, align="R")

    pdf.ln(6)
    pdf.set_font("Arial", "", 10)
    pdf.multi_cell(
        0,
        6,
        (
            "This invoice is part of the Shiloh Ridge Farm pre-order system. "
            "Final availability, pickup, delivery, shipping timing, and any adjustments "
            "will be confirmed by Dominic by email."
        ),
    )

    pdf.output(str(invoice_path))
    return os.path.relpath(invoice_path, ROOT_DIR).replace("\\", "/")


NFT_CERTIFICATE_OUTPUT_DIR = ROOT_DIR.parent / "assets" / "images" / "nft_certificates"
NFT_CERTIFICATE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _safe_display_text(value: Any, fallback: str = "N/A") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _load_font(size: int, bold: bool = False):
    if ImageFont is None:
        return None

    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
        if bold
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _resolve_local_image_path(source: str) -> Optional[Path]:
    if not source:
        return None

    raw = source.strip()
    if not raw:
        return None

    parsed = urlparse(raw)
    path = raw
    if parsed.scheme in {"http", "https"} and parsed.path:
        path = parsed.path

    path = unquote(path).split("?", 1)[0].split("#", 1)[0]
    assets_root = (ROOT_DIR.parent / "assets" / "images").resolve()

    prefixes = ("/images/", "images/", "/assets/images/", "assets/images/")
    relative = None
    for prefix in prefixes:
        if path.startswith(prefix):
            relative = path[len(prefix):]
            break

    if relative is not None:
        candidate = (assets_root / relative).resolve()
        if assets_root in candidate.parents or candidate == assets_root:
            return candidate if candidate.exists() else None
        return None

    if path.startswith("/"):
        candidate = Path(path)
        return candidate if candidate.exists() else None

    candidate = (assets_root / path).resolve()
    if assets_root in candidate.parents or candidate == assets_root:
        return candidate if candidate.exists() else None
    return None


def _image_from_source(source: Optional[str]) -> Optional[Any]:
    if Image is None or not source:
        return None

    src = source.strip()
    if not src:
        return None

    if src.startswith("data:image/") and "," in src:
        try:
            encoded = src.split(",", 1)[1]
            payload = base64.b64decode(encoded)
            return Image.open(io.BytesIO(payload)).convert("RGB")
        except Exception:
            return None

    local_path = _resolve_local_image_path(src)
    if local_path:
        try:
            return Image.open(local_path).convert("RGB")
        except Exception:
            return None

    parsed = urlparse(src)
    if parsed.scheme in {"http", "https"}:
        try:
            response = requests.get(src, timeout=8)
            response.raise_for_status()
            return Image.open(io.BytesIO(response.content)).convert("RGB")
        except Exception:
            return None
    return None


def _fit_cover(image, width: int, height: int):
    if image is None:
        return None
    if ImageOps is None:
        return image.resize((width, height))
    return ImageOps.fit(image, (width, height), method=Image.Resampling.LANCZOS)


def _draw_label_value(draw, label_font, value_font, x: int, y: int, label: str, value: str):
    draw.text((x, y), label, fill="#4c5d54", font=label_font)
    draw.text((x, y + 26), value, fill="#16261d", font=value_font)


def _build_nft_certificate_assets(
    livestock: Dict[str, Any],
    nft_record_id: str,
    token_id: str,
    minted_by: str = "admin",
) -> tuple[str, str]:
    if Image is None or ImageDraw is None or ImageFont is None:
        raise RuntimeError("Pillow is required for NFT image generation but is not installed.")

    width, height = 1600, 2000
    canvas = Image.new("RGB", (width, height), "#f7f3e7")
    draw = ImageDraw.Draw(canvas)

    # Framed certificate surface.
    draw.rectangle([(46, 46), (width - 46, height - 46)], fill="#fffdf8", outline="#0f5132", width=6)
    draw.rectangle([(66, 66), (width - 66, height - 66)], outline="#b6863a", width=2)

    title_font = _load_font(58, bold=True)
    subtitle_font = _load_font(24, bold=False)
    section_title_font = _load_font(34, bold=True)
    label_font = _load_font(22, bold=True)
    value_font = _load_font(27, bold=False)
    body_font = _load_font(24, bold=False)

    logo = _image_from_source("/images/shilohlogo512.png")
    if logo is not None:
        logo = _fit_cover(logo, 120, 120)
        canvas.paste(logo, (120, 106))

    draw.text((270, 114), "NFT Certificate of Ownership", fill="#0f5132", font=title_font)
    draw.text((273, 194), "Shiloh Ridge Farm · Livestock Registry Asset", fill="#486055", font=subtitle_font)
    draw.line((110, 246, width - 110, 246), fill="#0f5132", width=3)

    animal_name = _safe_display_text(livestock.get("name") or livestock.get("tag_number"), "Livestock Record")
    draw.text((110, 280), animal_name, fill="#0f5132", font=section_title_font)
    draw.text((112, 326), f"Token {token_id}", fill="#6a7c71", font=subtitle_font)

    photo = None
    photos = livestock.get("photos") or []
    if isinstance(photos, list) and photos:
        photo = _image_from_source(str(photos[0]))
    if photo is None:
        photo = _image_from_source(livestock.get("capture_photo_url"))

    photo_x0, photo_y0, photo_w, photo_h = 110, 380, 540, 540
    draw.rectangle([(photo_x0 - 4, photo_y0 - 4), (photo_x0 + photo_w + 4, photo_y0 + photo_h + 4)], outline="#0f5132", width=3)
    if photo is not None:
        photo = _fit_cover(photo, photo_w, photo_h)
        canvas.paste(photo, (photo_x0, photo_y0))
    else:
        draw.rectangle([(photo_x0, photo_y0), (photo_x0 + photo_w, photo_y0 + photo_h)], fill="#e9ece8")
        draw.text((photo_x0 + 145, photo_y0 + 250), "No Photo", fill="#5b6b61", font=label_font)

    # Info panel.
    panel_x0, panel_y0 = 700, 382
    draw.rounded_rectangle((panel_x0, panel_y0, width - 110, photo_y0 + photo_h), radius=18, fill="#f6f8f3", outline="#d4dbd2", width=2)

    y = panel_y0 + 34
    row_gap = 78
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Tag Number", _safe_display_text(livestock.get("tag_number")))
    y += row_gap
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Animal Type", _safe_display_text(livestock.get("animal_type")).title())
    y += row_gap
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Registration", _safe_display_text(livestock.get("registration_number")))
    y += row_gap
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Date of Birth", _safe_display_text(livestock.get("date_of_birth")))
    y += row_gap
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Bloodline", _safe_display_text(livestock.get("bloodline")))
    y += row_gap
    _draw_label_value(draw, label_font, value_font, panel_x0 + 24, y, "Color", _safe_display_text(livestock.get("color")))

    details_y = 980
    draw.rounded_rectangle((110, details_y, width - 110, 1340), radius=18, fill="#f1f6f2", outline="#d0d7d1", width=2)
    draw.text((140, details_y + 26), "NFT Details", fill="#0f5132", font=section_title_font)

    _draw_label_value(draw, label_font, value_font, 140, details_y + 90, "Token ID", _safe_display_text(token_id))
    _draw_label_value(draw, label_font, value_font, 760, details_y + 90, "Status", "Minted")
    _draw_label_value(draw, label_font, value_font, 140, details_y + 200, "Contract", _safe_display_text("Polygon (Matic)"))
    _draw_label_value(draw, label_font, value_font, 760, details_y + 200, "Minted On", datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    description = _safe_display_text(livestock.get("description"), "")
    desc_label_y = 1388
    draw.text((110, desc_label_y), "Description", fill="#4c5d54", font=label_font)
    if description:
        words = description.split()
        lines: List[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            candidate_w = draw.textlength(candidate, font=body_font)
            if candidate_w <= width - 240:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        lines = lines[:4]
        for idx, line in enumerate(lines):
            draw.text((110, desc_label_y + 38 + idx * 34), line, fill="#1f2f26", font=body_font)

    footer_line_y = height - 210
    draw.line((110, footer_line_y, width - 110, footer_line_y), fill="#d3d9d4", width=2)
    draw.text((110, footer_line_y + 22), "This image is the official NFT ownership certificate for this livestock record.", fill="#41554a", font=subtitle_font)
    draw.text((110, footer_line_y + 64), f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} · Shiloh Ridge Farm", fill="#4c5d54", font=subtitle_font)

    image_filename = f"nft_certificate_{nft_record_id}.png"
    image_path = NFT_CERTIFICATE_OUTPUT_DIR / image_filename
    canvas.save(image_path, format="PNG", optimize=True)
    image_uri = f"/images/nft_certificates/{image_filename}"

    metadata_filename = f"nft_certificate_{nft_record_id}.json"
    metadata_path = NFT_CERTIFICATE_OUTPUT_DIR / metadata_filename
    metadata_uri = f"/images/nft_certificates/{metadata_filename}"

    now_iso = datetime.now(timezone.utc).isoformat()
    species = _safe_display_text(livestock.get("animal_type"), "").lower()
    breed = _safe_display_text(
        livestock.get("breed") or ("Katahdin" if species == "sheep" else ""),
        "",
    )
    sex = _safe_display_text(livestock.get("sex"), "").lower()
    registration_number = _safe_display_text(livestock.get("registration_number"), "")
    primary_image = _safe_display_text((livestock.get("photos") or [livestock.get("capture_photo_url")])[0], "")
    gallery = [str(p) for p in (livestock.get("photos") or []) if str(p).strip()]
    animal_id = _safe_display_text(livestock.get("animal_id") or livestock.get("id") or livestock.get("tag_number"), "")
    certificate_id = f"CERT-{_safe_display_text(animal_id, 'UNKNOWN').upper()}"

    metadata_payload = {
        "_id": nft_record_id,
        "animal_id": animal_id,
        "farm_tag": _safe_display_text(livestock.get("tag_number"), ""),
        "name": _safe_display_text(livestock.get("name"), ""),
        "species": species,
        "breed": breed,
        "sex": sex,
        "birth_date": _safe_display_text(livestock.get("date_of_birth"), ""),
        "birth_type": _safe_display_text(livestock.get("birth_type"), ""),
        "breeding_type": _safe_display_text(livestock.get("breeding_type"), ""),
        "genotype": _safe_display_text(livestock.get("genotype"), ""),
        "status": _safe_display_text(livestock.get("status"), "available"),
        "farm": {
            "farm_name": _safe_display_text(os.environ.get("FARM_NAME"), "Shiloh Ridge Farm"),
            "flock_id": _safe_display_text(livestock.get("flock_id"), "SRF"),
            "breeder_name": _safe_display_text(os.environ.get("FARM_BREEDER_NAME"), "Bryan Spruk"),
            "farm_region": _safe_display_text(os.environ.get("FARM_REGION"), "Maitland, Missouri"),
            "website": _safe_display_text(os.environ.get("FARM_WEBSITE"), "https://shilohridgekatahdins.com"),
        },
        "registration": {
            "registry": _safe_display_text(os.environ.get("LIVESTOCK_REGISTRY"), "KHSI"),
            "registration_status": "pending" if not registration_number else "registered",
            "registration_number": registration_number,
            "transfer_required": bool(livestock.get("transfer_info")),
        },
        "lineage": {
            "sire_name": _safe_display_text(livestock.get("sire_name"), ""),
            "sire_tag": _safe_display_text(livestock.get("sire_tag"), ""),
            "sire_registration_number": _safe_display_text(livestock.get("sire_registration_number"), ""),
            "dam_name": _safe_display_text(livestock.get("dam_name"), ""),
            "dam_tag": _safe_display_text(livestock.get("dam_tag"), ""),
            "dam_registration_number": _safe_display_text(livestock.get("dam_registration_number"), ""),
        },
        "measurements": {
            "current_weight_lbs": livestock.get("weight"),
            "weight_date": _safe_display_text(livestock.get("weight_date"), ""),
        },
        "health": {
            "health_status": _safe_display_text(livestock.get("health_status"), "farm-inspected"),
            "vaccination_status": _safe_display_text(livestock.get("vaccination_status"), "record_on_file"),
            "deworming_status": _safe_display_text(livestock.get("deworming_status"), "record_on_file"),
            "defects_observed": _safe_display_text(livestock.get("defects_observed"), "none_observed"),
            "vet_statement": _safe_display_text(
                livestock.get("vet_statement"),
                "This certificate is a farm authenticity record, not a veterinary certificate.",
            ),
        },
        "sale": {
            "sale_status": _safe_display_text(livestock.get("status"), "available"),
            "price": livestock.get("price"),
            "price_type": "quote_required" if livestock.get("price") in (None, "") else "fixed",
            "deposit_required": True,
            "deposit_amount": livestock.get("deposit_amount"),
            "buyer_id": livestock.get("buyer_id"),
            "transfer_date": _safe_display_text(livestock.get("transfer_date"), ""),
        },
        "media": {
            "primary_image_url": primary_image,
            "gallery": gallery,
            "certificate_image_url": image_uri,
            "certificate_pdf_url": "",
        },
        "certificate": {
            "certificate_id": certificate_id,
            "certificate_type": "Livestock Authenticity Certificate",
            "certificate_version": "1.0",
            "issued_at": now_iso,
            "issued_by": "Shiloh Ridge Farm",
            "record_hash": "",
            "qr_code_url": "",
        },
        "nft": {
            "mint_enabled": True,
            "mint_status": "minted",
            "chain": "polygon",
            "contract_address": _safe_display_text(livestock.get("contract_address"), ""),
            "token_id": token_id,
            "metadata_uri": metadata_uri,
            "transaction_hash": _safe_display_text(livestock.get("transaction_hash"), ""),
            "minted_at": now_iso,
        },
        "audit": {
            "created_at": _safe_display_text(livestock.get("created_at"), now_iso),
            "updated_at": now_iso,
            "created_by": _safe_display_text(livestock.get("created_by"), minted_by),
            "last_verified_at": now_iso,
            "verification_status": "minted",
        },
    }
    metadata_payload["certificate"]["record_hash"] = hashlib.sha256(
        json.dumps(metadata_payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()
    metadata_path.write_text(json.dumps(metadata_payload, indent=2), encoding="utf-8")
    return image_uri, metadata_uri

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if ADMIN_AUTH_BYPASS:
        return ADMIN_BYPASS_USER
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        return username
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def verify_customer_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("role") != "customer":
            raise HTTPException(status_code=401, detail="Invalid customer token")

        customer_id = payload.get("sub")
        email = payload.get("email")
        if not customer_id or not email:
            raise HTTPException(status_code=401, detail="Invalid customer token")

        account = await db.customer_accounts.find_one({"id": customer_id}, {"_id": 0})
        if not account:
            raise HTTPException(status_code=401, detail="Customer account not found")

        profile = await db.customer_profiles.find_one({"customer_id": customer_id}, {"_id": 0})
        if not profile:
            raise HTTPException(status_code=401, detail="Customer profile not found")

        return {
            "account": account,
            "profile": profile,
        }
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

# Certificate and transfer paperwork endpoints
@api_router.get("/livestock/{livestock_id}/certificate")
async def get_livestock_certificate(livestock_id: str, username: str = Depends(verify_token)):
    livestock = await db.livestock.find_one({"id": livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")
    # Ensure livestock is a dict before iterating
    if not isinstance(livestock, dict):
        raise HTTPException(status_code=500, detail="Livestock data is invalid")
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, "KHSI Registration Certificate", ln=True, align="C")
    for key, value in livestock.items():
        pdf.cell(200, 10, f"{key}: {value}", ln=True)
    temp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    pdf.output(temp.name)
    return FileResponse(temp.name, media_type="application/pdf", filename=f"certificate_{livestock_id}.pdf")

@api_router.get("/livestock/{livestock_id}/transfer-paperwork")
async def get_transfer_paperwork(livestock_id: str, username: str = Depends(verify_token)):
    livestock = await db.livestock.find_one({"id": livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")
    transfer_info = livestock.get("transfer_info", {})
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    pdf.cell(200, 10, "KHSI Transfer Paperwork", ln=True, align="C")
    pdf.cell(200, 10, f"Animal ID: {livestock_id}", ln=True)
    pdf.cell(200, 10, f"Buyer Name: {transfer_info.get('name', '')}", ln=True)
    pdf.cell(200, 10, f"Buyer Address: {transfer_info.get('address', '')}", ln=True)
    temp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    pdf.output(temp.name)
    return FileResponse(temp.name, media_type="application/pdf", filename=f"transfer_{livestock_id}.pdf")

# Registry compliance check endpoint
@api_router.get("/livestock/{livestock_id}/compliance")
async def get_registry_compliance(livestock_id: str, username: str = Depends(verify_token)):
    livestock = await db.livestock.find_one({"id": livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")
    livestock_obj = Livestock(**livestock)
    return livestock_obj.registry_compliance()

# Initialize admin user and default data
@app.on_event("startup")
async def startup_event():
    # Keep critical collections persistent and queryable with stable indexes.
    await db.admin_users.create_index("username", unique=True)
    await db.admin_users.create_index("email", unique=True, sparse=True)
    await db.customer_accounts.create_index("id", unique=True)
    await db.customer_accounts.create_index("email", unique=True)
    await db.customer_profiles.create_index("customer_id", unique=True)
    await db.customer_profiles.create_index("email")
    await db.accounting.create_index("id", unique=True)
    await db.accounting.create_index("date")
    await db.farm_expenses.create_index("id", unique=True)
    await db.farm_expenses.create_index("date")
    await db.farm_revenue.create_index("id", unique=True)
    await db.farm_revenue.create_index("date")

    # Create the first admin only when explicit bootstrap credentials are provided.
    admin = await db.admin_users.find_one({}, {"_id": 0})
    if not admin:
        initial_admin_username = os.environ.get("INITIAL_ADMIN_USERNAME")
        initial_admin_password = os.environ.get("INITIAL_ADMIN_PASSWORD")

        if initial_admin_username and initial_admin_password:
            admin_user = AdminUser(
                username=initial_admin_username,
                password_hash=pwd_context.hash(initial_admin_password)
            )
            doc = admin_user.model_dump()
            doc['created_at'] = doc['created_at'].isoformat()
            await db.admin_users.insert_one(doc)
            logger.info("Initial admin user created from environment bootstrap credentials")
        else:
            logger.warning(
                "No admin users found. Set INITIAL_ADMIN_USERNAME and INITIAL_ADMIN_PASSWORD once to bootstrap access."
            )

    warmup_result = await warmup_gpu_stack()
    logger.info("GPU warmup result: %s", warmup_result)
    asyncio.create_task(warmup_shep_stack())
    logger.info("Shep ORB warmup scheduled")
    
    # Create default about page if not exists
    about = await db.about_content.find_one({"id": "about_page"})
    if not about:
        default_about = AboutContent(
            content="Shiloh Ridge Farm is a family-owned ranch specializing in quality Katahdin sheep, live hogs, and select cattle.",
            mission="To provide high-quality, ethically-raised livestock with complete registration and bloodline documentation.",
            history="Established in 2010, Shiloh Ridge Farm has been committed to integrity and honesty in livestock breeding and sales."
        )
        doc = default_about.model_dump()
        doc['updated_at'] = doc['updated_at'].isoformat()
        await db.about_content.insert_one(doc)
    
    # Create default blog page if not exists
    blog = await db.blog_content.find_one({"id": "blog_page"})
    if not blog:
        default_blog = BlogContent(
            title="Farm Blog",
            posts=[
                {
                    "id": "katahdin-love",
                    "title": "Why we love Katahdin sheep at Shiloh Ridge Farm",
                    "content": """At Shiloh Ridge Farm we've been raising sheep, hogs and cattle for a long time—but when we switched attention to the Katahdin sheep hair sheep, things really started to click. Here's why these folks are becoming our favourite kind of sheep—and why you might want to consider them too.

1. Easy care = more time for what matters
Katahdins shed their coats naturally—they don't require the yearly shear, tail-dock or heavy crutching that many wool breeds do. That means fewer headaches, less labour, more time on pasture and enjoying life—which is important to us (and to you if you're doing this not just as a job, but as a way of life).

2. Strong mothering, good reproduction
These sheep excel in fertility, prolificacy (twins, triplets), mothering ability and milk production. At Shiloh Ridge, that means fewer issues lambing out, more lambs weaning, less veterinary stress and a healthier, more resilient flock.

3. Resistant to parasites—especially valuable in our region
In the Midwest (where we are: Iowa/Missouri/Kansas/Nebraska region), internal parasite load is a persistent challenge. Katahdins carry documented resistance to gastrointestinal nematodes and benefit operations where high animal health standards are essential.

4. The community & registry support keeps getting stronger
The breed is managed by KHSI with an online registry, searchable databases and more. If you're doing this seriously (breeding, full-blood lines, or high-quality commercial lambs) that infrastructure matters.

5. Where we at Shiloh Ridge go from here
We're committed to raising Katahdin stock with excellence: registering full-bloods, participating in performance records, aligning with breed associations, and focusing on genetics that will carry us forward. Our vision: build a solid base that allows us to not only produce great lambs, but also pass that heritage to our daughter's future—something stable, dependable, rooted in honest work.

If you've been thinking about raising hair sheep, or want to shift your flock to a lower-input, high-function breed, we'd love to talk with you. Drop us a line at the farm, check out our inventory and let's explore what Katahdins might do for you.""",
                    "author": "Shiloh Ridge Farm",
                    "published_date": "2025-10-27",
                    "tags": ["Katahdin", "sheep", "breeding", "farm life"],
                    "featured": True
                }
            ]
        )
        doc = default_blog.model_dump()
        doc['updated_at'] = doc['updated_at'].isoformat()
        await db.blog_content.insert_one(doc)
    
    # Create default settings if not exists
    settings = await db.settings.find_one({"id": "site_settings"})
    if not settings:
        default_settings = Settings(
            usda_api_key="N/KUHW09nFC2hAWvW1Vb1gvVL1k7BqUd",
            polygon_wallet_address="0x22831611004eD557E9ddB43e262Df64909Dd8b6E",
            polygon_api_key="e12adc74792a4c30b4e2965d1ecceac9"
        )
        doc = default_settings.model_dump()
        doc['updated_at'] = doc['updated_at'].isoformat()
        await db.settings.insert_one(doc)
    
    # Create default products if not exists
    products_count = await db.products.count_documents({})
    if products_count == 0:
        default_products = [
            Product(
                name="Farm Fresh Eggs",
                category="eggs",
                type="eggs",
                description="Farm fresh eggs from our pasture-raised heritage breed chickens. Available in dozens.",
                price_per_unit=8.00,
                unit="dozen",
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="1 week",
                photos=[]
            ),
            Product(
                name="Rhode Island Red Eggs",
                category="eggs",
                type="eggs",
                description="Rich brown eggs from our heritage Rhode Island Red hens. Known for excellent flavor and nutrition.",
                price_per_unit=9.00,
                unit="dozen",
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="1 week",
                photos=[]
            ),
            Product(
                name="Ameraucana Blue Eggs",
                category="eggs",
                type="eggs",
                description="Beautiful blue eggs from our Ameraucana hens. Unique color and excellent taste.",
                price_per_unit=10.00,
                unit="dozen",
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="1 week",
                photos=[]
            ),
            Product(
                name="Heritage Chickens",
                category="chicken",
                type="chicken",
                description="Pasture-raised heritage breed chickens. Perfect for your homestead flock.",
                price_per_unit=25.00,
                unit="each",
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="2 weeks",
                photos=[]
            ),
            Product(
                name="Half Hog - Custom Cuts",
                category="hog",
                type="half_hog",
                description="Half of a pasture-raised hog with your choice of cuts. Approximately 80-100 lbs of meat.",
                cuts={
                    "loin": {"normalized": 3.50, "premium": 4.50},
                    "belly": {"normalized": 2.75, "premium": 3.75},
                    "shoulder": {"normalized": 3.00, "premium": 4.00},
                    "ham": {"normalized": 3.25, "premium": 4.25},
                    "ribs": {"normalized": 4.00, "premium": 5.00},
                    "ground_pork": {"normalized": 2.50, "premium": 3.50}
                },
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="2 weeks",
                photos=[]
            ),
            Product(
                name="Whole Hog - Custom Cuts",
                category="hog",
                type="whole_hog",
                description="Whole pasture-raised hog with your choice of cuts. Approximately 160-200 lbs of meat.",
                cuts={
                    "loin": {"normalized": 3.25, "premium": 4.25},
                    "belly": {"normalized": 2.50, "premium": 3.50},
                    "shoulder": {"normalized": 2.75, "premium": 3.75},
                    "ham": {"normalized": 3.00, "premium": 4.00},
                    "ribs": {"normalized": 3.75, "premium": 4.75},
                    "ground_pork": {"normalized": 2.25, "premium": 3.25}
                },
                min_order_quantity=1,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="3 weeks",
                photos=[]
            ),
            Product(
                name="Sheep Meat - Custom Cuts",
                category="sheep",
                type="sheep_meat",
                description="Pasture-raised sheep meat with your choice of cuts. Available by the pound.",
                cuts={
                    "leg": {"normalized": 12.00, "premium": 14.00},
                    "shoulder": {"normalized": 10.00, "premium": 12.00},
                    "loin": {"normalized": 15.00, "premium": 17.00},
                    "rib": {"normalized": 13.00, "premium": 15.00},
                    "ground_lamb": {"normalized": 11.00, "premium": 13.00}
                },
                unit="lb",
                min_order_quantity=10,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="2 weeks",
                photos=[]
            ),
            Product(
                name="Lamb Meat - Custom Cuts",
                category="sheep",
                type="lamb_meat",
                description="Tender pasture-raised lamb meat with your choice of cuts. Available by the pound.",
                cuts={
                    "leg": {"normalized": 15.00, "premium": 17.00},
                    "shoulder": {"normalized": 13.00, "premium": 15.00},
                    "loin": {"normalized": 18.00, "premium": 20.00},
                    "rib": {"normalized": 16.00, "premium": 18.00},
                    "ground_lamb": {"normalized": 14.00, "premium": 16.00}
                },
                unit="lb",
                min_order_quantity=10,
                available_quantity=0,
                is_available=True,
                estimated_lead_time="2 weeks",
                photos=[]
            )
        ]
        
        for product in default_products:
            doc = product.model_dump()
            doc['created_at'] = doc['created_at'].isoformat()
            doc['updated_at'] = doc['updated_at'].isoformat()
            await db.products.insert_one(doc)

    # Create default livestock if not exists
    livestock_count = await db.livestock.count_documents({})
    if livestock_count == 0:
        default_livestock = [
            Livestock(
                animal_type="sheep",
                tag_number="KHSI-2025-001",
                birth_type="Sg",
                breeding_type="Nat",
                genotype="RR",
                date_of_birth="2023-03-15",
                sex="R",
                sire_name="Champion Ram",
                sire_tag="KHSI-2022-045",
                dam_name="Foundation Ewe",
                dam_tag="KHSI-2022-012",
                registration_number="KHSI-001-2025",
                flock_id="SHILOH-001",
                coat_type="A",
                blood_percentage=100.0,
                inspected=True,
                weight=180.0,
                color="White",
                bloodline="Pure Katahdin",
                price=450.0,
                status="available",
                photos=["katahdin-ram.jpg"],
                description="Purebred Katahdin ram, excellent conformation and temperament. Ready for breeding season.",
                health_records="Vaccinated and dewormed. No health issues."
            ),
            Livestock(
                animal_type="sheep",
                tag_number="KHSI-2025-002",
                birth_type="Tw",
                breeding_type="Nat",
                genotype="RR",
                date_of_birth="2023-04-22",
                sex="E",
                sire_name="Elite Ram",
                sire_tag="KHSI-2022-078",
                dam_name="Production Ewe",
                dam_tag="KHSI-2022-034",
                registration_number="KHSI-002-2025",
                flock_id="SHILOH-001",
                coat_type="A",
                blood_percentage=100.0,
                inspected=True,
                weight=145.0,
                color="White with black spots",
                bloodline="Pure Katahdin",
                price=380.0,
                status="available",
                photos=["katahdin_ewe_2.jpg"],
                description="Registered Katahdin ewe with proven production record. Excellent mothering ability.",
                health_records="Complete vaccination history. Bred to our champion ram."
            ),
            Livestock(
                animal_type="sheep",
                tag_number="KHSI-2025-003",
                birth_type="Sg",
                breeding_type="Nat",
                genotype="RR",
                date_of_birth="2023-02-10",
                sex="R",
                sire_name="Foundation Ram",
                sire_tag="KHSI-2021-056",
                dam_name="Elite Ewe",
                dam_tag="KHSI-2021-023",
                registration_number="KHSI-003-2025",
                flock_id="SHILOH-001",
                coat_type="A",
                blood_percentage=100.0,
                inspected=True,
                weight=195.0,
                color="Solid white",
                bloodline="Pure Katahdin",
                price=520.0,
                status="available",
                photos=["katahdin-ram-2.jpg"],
                description="Large-framed Katahdin ram with superior genetics. Perfect for flock improvement.",
                health_records="Premium health program. Ready for immediate service."
            ),
            Livestock(
                animal_type="chicken",
                tag_number="CHICK-2025-001",
                birth_type="Nat",
                breeding_type="Nat",
                genotype="N/A",
                date_of_birth="2024-01-15",
                sex="F",
                sire_name="N/A",
                sire_tag="N/A",
                dam_name="N/A",
                dam_tag="N/A",
                registration_number="CHICK-001-2025",
                flock_id="SHILOH-CHICK",
                coat_type="N/A",
                blood_percentage=100.0,
                inspected=True,
                weight=6.0,
                color="Rhode Island Red",
                bloodline="Heritage Rhode Island Red",
                price=25.0,
                status="available",
                photos=["rhode-island-red.jpg"],
                description="Heritage Rhode Island Red hen, excellent layer with rich brown eggs. Great for homestead flocks.",
                health_records="Vaccinated and healthy. Excellent egg production."
            ),
            Livestock(
                animal_type="chicken",
                tag_number="CHICK-2025-002",
                birth_type="Nat",
                breeding_type="Nat",
                genotype="N/A",
                date_of_birth="2024-02-20",
                sex="F",
                sire_name="N/A",
                sire_tag="N/A",
                dam_name="N/A",
                dam_tag="N/A",
                registration_number="CHICK-002-2025",
                flock_id="SHILOH-CHICK",
                coat_type="N/A",
                blood_percentage=100.0,
                inspected=True,
                weight=5.5,
                color="Ameraucana",
                bloodline="Heritage Ameraucana",
                price=30.0,
                status="available",
                photos=["amerauca.jpg"],
                description="Ameraucana hen, known for beautiful blue eggs and friendly temperament. Perfect for backyard flocks.",
                health_records="Complete health check. Blue egg layer."
            ),
            Livestock(
                animal_type="dog",
                tag_number="PYRE-2025-001",
                birth_type="Nat",
                breeding_type="Nat",
                genotype="N/A",
                date_of_birth="2022-06-10",
                sex="M",
                sire_name="Guardian Male",
                sire_tag="PYRE-2020-045",
                dam_name="Foundation Female",
                dam_tag="PYRE-2020-012",
                registration_number="PYRE-001-2025",
                flock_id="SHILOH-GUARD",
                coat_type="N/A",
                blood_percentage=100.0,
                inspected=True,
                weight=120.0,
                color="White with gray patches",
                bloodline="Pure Great Pyrenees",
                price=800.0,
                status="available",
                photos=["great-pyrenees-male.jpg"],
                description="Purebred Great Pyrenees male, excellent guardian temperament. Trained for livestock protection.",
                health_records="AKC registered. Health tested. Excellent guardian instincts."
            ),
            Livestock(
                animal_type="dog",
                tag_number="PYRE-2025-002",
                birth_type="Nat",
                breeding_type="Nat",
                genotype="N/A",
                date_of_birth="2022-08-15",
                sex="F",
                sire_name="Elite Guardian",
                sire_tag="PYRE-2020-078",
                dam_name="Working Female",
                dam_tag="PYRE-2020-034",
                registration_number="PYRE-002-2025",
                flock_id="SHILOH-GUARD",
                coat_type="N/A",
                blood_percentage=100.0,
                inspected=True,
                weight=110.0,
                color="Solid white",
                bloodline="Pure Great Pyrenees",
                price=750.0,
                status="available",
                photos=["great-pyrenees-female.jpg"],
                description="Purebred Great Pyrenees female, proven guardian with gentle temperament around children.",
                health_records="AKC registered. Excellent working lineage. Ready for breeding."
            ),
            Livestock(
                animal_type="dog",
                tag_number="PYRE-2025-003",
                birth_type="Nat",
                breeding_type="Nat",
                genotype="N/A",
                date_of_birth="2024-04-01",
                sex="M",
                sire_name="PYRE-2025-001",
                sire_tag="PYRE-2025-001",
                dam_name="PYRE-2025-002",
                dam_tag="PYRE-2025-002",
                registration_number="PYRE-PUP-001-2025",
                flock_id="SHILOH-GUARD",
                coat_type="N/A",
                blood_percentage=100.0,
                inspected=True,
                weight=35.0,
                color="White with gray markings",
                bloodline="Pure Great Pyrenees",
                price=400.0,
                status="available",
                photos=["pyrenees-pup.jpg"],
                description="Great Pyrenees pup from our working guardian line. 12 weeks old, started on socialization and basic training.",
                health_records="Vaccinated, dewormed, and health checked. Ready for new home."
            )
        ]
        
        for livestock in default_livestock:
            doc = livestock.model_dump()
            doc['created_at'] = doc['created_at'].isoformat()
            doc['updated_at'] = doc['updated_at'].isoformat()
            await db.livestock.insert_one(doc)

# Auth routes
@api_router.post("/auth/login", response_model=Token)
async def login(credentials: AdminLogin, request: Request):
    now = datetime.now(timezone.utc)
    _prune_login_attempts(now)
    client_host = request.client.host if request.client else None
    attempt_key = _login_attempt_key(credentials.username, client_host)
    _ensure_login_allowed(attempt_key, now)

    login_id = credentials.username.strip()
    admin = await db.admin_users.find_one({
        "$or": [
            {"username": login_id},
            {"email": login_id.lower()},
        ]
    })
    if not admin or not pwd_context.verify(credentials.password, admin["password_hash"]):
        _record_failed_login(attempt_key, now)
        raise HTTPException(status_code=401, detail="Invalid credentials")

    _clear_failed_login(attempt_key)
    access_token = create_access_token(data={"sub": admin["username"]})
    return {"access_token": access_token, "token_type": "bearer"}

@api_router.get("/auth/verify")
async def verify(username: str = Depends(verify_token)):
    return {"username": username}


@api_router.put("/auth/password")
async def change_admin_password(payload: AdminPasswordChange, username: str = Depends(verify_token)):
    admin = await db.admin_users.find_one({"username": username})
    if not admin or not pwd_context.verify(payload.current_password, admin["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")

    await db.admin_users.update_one(
        {"username": username},
        {"$set": {
            "password_hash": pwd_context.hash(payload.new_password),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }},
    )
    for attempt_key in list(login_attempt_tracker):
        if attempt_key.startswith(f"{username.strip().lower()}|"):
            login_attempt_tracker.pop(attempt_key, None)
    return {"status": "success", "message": "Password updated"}


@api_router.post("/customer/auth/register", response_model=CustomerAuthResponse)
async def customer_register(payload: CustomerRegister):
    existing = await db.customer_accounts.find_one({"email": payload.email.lower()}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="A customer account with that email already exists")

    customer_account = CustomerAccount(
        email=payload.email.lower(),
        password_hash=pwd_context.hash(payload.password),
    )
    customer_profile = CustomerProfile(
        customer_id=customer_account.id,
        email=payload.email.lower(),
        full_name=payload.full_name,
        phone=payload.phone,
        address=payload.address,
    )

    account_doc = customer_account.model_dump()
    account_doc["created_at"] = account_doc["created_at"].isoformat()
    account_doc["updated_at"] = account_doc["updated_at"].isoformat()
    profile_doc = customer_profile.model_dump()
    profile_doc["created_at"] = profile_doc["created_at"].isoformat()
    profile_doc["updated_at"] = profile_doc["updated_at"].isoformat()

    await db.customer_accounts.insert_one(account_doc)
    await db.customer_profiles.insert_one(profile_doc)

    asyncio.get_event_loop().run_in_executor(
        None, _notify_farm_new_registration, payload.full_name, payload.email, payload.phone
    )

    token = create_customer_access_token(customer_account.id, customer_account.email)
    return CustomerAuthResponse(access_token=token, token_type="bearer", profile=customer_profile)


@api_router.post("/customer/auth/login", response_model=CustomerAuthResponse)
async def customer_login(payload: CustomerLogin):
    account = await db.customer_accounts.find_one({"email": payload.email.lower()}, {"_id": 0})
    if not account or not pwd_context.verify(payload.password, account["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    profile = await db.customer_profiles.find_one({"customer_id": account["id"]}, {"_id": 0})
    if not profile:
        raise HTTPException(status_code=404, detail="Customer profile not found")

    token = create_customer_access_token(account["id"], account["email"])
    return CustomerAuthResponse(
        access_token=token,
        token_type="bearer",
        profile=CustomerProfile(**profile),
    )


@api_router.get("/customer/profile", response_model=CustomerProfile)
async def get_customer_profile(customer=Depends(verify_customer_token)):
    profile = customer["profile"]
    return CustomerProfile(**profile)


@api_router.put("/customer/profile", response_model=CustomerProfile)
async def update_customer_profile(payload: CustomerProfileUpdate, customer=Depends(verify_customer_token)):
    update_data = {key: value for key, value in payload.model_dump().items() if value is not None}
    update_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.customer_profiles.update_one(
        {"customer_id": customer["account"]["id"]},
        {"$set": update_data},
    )
    updated = await db.customer_profiles.find_one({"customer_id": customer["account"]["id"]}, {"_id": 0})
    return CustomerProfile(**updated)


@api_router.post("/customer/profile/photo")
async def upload_customer_profile_photo(file: UploadFile = File(...), customer=Depends(verify_customer_token)):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Profile image is required")

    data_url = f"data:{file.content_type or 'image/jpeg'};base64,{base64.b64encode(content).decode('utf-8')}"
    await db.customer_profiles.update_one(
        {"customer_id": customer["account"]["id"]},
        {
            "$set": {
                "profile_image_url": data_url,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        },
    )
    return {"profile_image_url": data_url}


@api_router.get("/customer/orders", response_model=List[Order])
async def get_customer_orders(customer=Depends(verify_customer_token)):
    orders = await db.orders.find(
        {"customer_email": customer["account"]["email"]},
        {"_id": 0},
    ).sort("created_at", -1).to_list(1000)
    for order in orders:
        if isinstance(order.get("created_at"), str):
            order["created_at"] = datetime.fromisoformat(order["created_at"])
        if isinstance(order.get("updated_at"), str):
            order["updated_at"] = datetime.fromisoformat(order["updated_at"])
    return orders


@api_router.get("/customer/orders/{order_id}", response_model=Order)
async def get_customer_order(order_id: str, customer=Depends(verify_customer_token)):
    order = await db.orders.find_one(
        {"id": order_id, "customer_email": customer["account"]["email"]},
        {"_id": 0},
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if isinstance(order.get("created_at"), str):
        order["created_at"] = datetime.fromisoformat(order["created_at"])
    if isinstance(order.get("updated_at"), str):
        order["updated_at"] = datetime.fromisoformat(order["updated_at"])
    return order


@api_router.get("/customer/orders/{order_id}/invoice")
async def get_customer_order_invoice(order_id: str, customer=Depends(verify_customer_token)):
    order = await db.orders.find_one(
        {"id": order_id, "customer_email": customer["account"]["email"]},
        {"_id": 0},
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    invoice_path = generate_order_invoice_pdf(order)
    full_path = ROOT_DIR / invoice_path
    return FileResponse(full_path, media_type="application/pdf", filename=f"invoice_{order_id[-8:]}.pdf")

# Livestock routes
@api_router.post("/livestock", response_model=Livestock)
async def create_livestock(livestock: LivestockCreate, username: str = Depends(verify_token)):
    data = livestock.model_dump()

    # Map frontend fields to backend fields
    if 'gender' in data and data['gender']:
        data['sex'] = data['gender']
        del data['gender']
    if 'sire' in data and data['sire']:
        data['sire_name'] = data['sire']
        del data['sire']
    if 'dam' in data and data['dam']:
        data['dam_name'] = data['dam']
        del data['dam']

    livestock_obj = Livestock(**data)
    doc = livestock_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.livestock.insert_one(doc)
    return livestock_obj

@api_router.get("/livestock", response_model=List[Livestock])
async def get_all_livestock():
    livestock = await db.livestock.find({}, {"_id": 0}).to_list(1000)
    for item in livestock:
        if isinstance(item.get('created_at'), str):
            item['created_at'] = datetime.fromisoformat(item['created_at'])
        if isinstance(item.get('updated_at'), str):
            item['updated_at'] = datetime.fromisoformat(item['updated_at'])
    return livestock

@api_router.get("/livestock/{livestock_id}", response_model=Livestock)
async def get_livestock(livestock_id: str):
    livestock = await db.livestock.find_one({"id": livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")
    if isinstance(livestock.get('created_at'), str):
        livestock['created_at'] = datetime.fromisoformat(livestock['created_at'])
    if isinstance(livestock.get('updated_at'), str):
        livestock['updated_at'] = datetime.fromisoformat(livestock['updated_at'])
    return livestock

@api_router.put("/livestock/{livestock_id}", response_model=Livestock)
async def update_livestock(livestock_id: str, livestock: LivestockCreate, username: str = Depends(verify_token)):
    existing = await db.livestock.find_one({"id": livestock_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Livestock not found")
    update_data = livestock.model_dump()

    # Map frontend fields to backend fields
    if 'gender' in update_data and update_data['gender']:
        update_data['sex'] = update_data['gender']
        del update_data['gender']
    if 'sire' in update_data and update_data['sire']:
        update_data['sire_name'] = update_data['sire']
        del update_data['sire']
    if 'dam' in update_data and update_data['dam']:
        update_data['dam_name'] = update_data['dam']
        del update_data['dam']

    # Remove None values to avoid overwriting existing data with None
    update_data = {k: v for k, v in update_data.items() if v is not None}

    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    await db.livestock.update_one({"id": livestock_id}, {"$set": update_data})
    updated = await db.livestock.find_one({"id": livestock_id}, {"_id": 0})
    if updated:
        if isinstance(updated.get('created_at'), str):
            updated['created_at'] = datetime.fromisoformat(updated['created_at'])
        if isinstance(updated.get('updated_at'), str):
            updated['updated_at'] = datetime.fromisoformat(updated['updated_at'])
        return updated
    else:
        raise HTTPException(status_code=404, detail="Livestock not found after update")

@api_router.delete("/livestock/{livestock_id}")
async def delete_livestock(livestock_id: str, username: str = Depends(verify_token)):
    result = await db.livestock.delete_one({"id": livestock_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Livestock not found")
    return {"message": "Livestock deleted successfully"}

# Sales and Accounting routes
@api_router.post("/sales", response_model=LivestockSale)
async def create_sale(sale: LivestockSaleCreate, username: str = Depends(verify_token)):
    # Get livestock details for the sale record
    livestock = await db.livestock.find_one({"id": sale.livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")

    sale_obj = LivestockSale(
        livestock_id=sale.livestock_id,
        animal_type=livestock.get('animal_type', ''),
        tag_number=livestock.get('tag_number', ''),
        buyer_name=sale.buyer_name,
        buyer_address=sale.buyer_address,
        buyer_phone=sale.buyer_phone,
        buyer_email=sale.buyer_email,
        sale_price=sale.sale_price,
        sale_date=sale.sale_date,
        payment_method=sale.payment_method,
        payment_status=sale.payment_status,
        notes=sale.notes
    )

    doc = sale_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.sales.insert_one(doc)

    # Update livestock status to sold
    await db.livestock.update_one(
        {"id": sale.livestock_id},
        {"$set": {"status": "sold", "updated_at": datetime.now(timezone.utc).isoformat()}}
    )

    # Create accounting record for the sale
    accounting_record = AccountingRecord(
        type="income",
        category="livestock_sales",
        description=f"Sale of {livestock.get('animal_type', 'animal')} - Tag: {livestock.get('tag_number', '')}",
        amount=sale.sale_price,
        date=sale.sale_date,
        reference_id=sale_obj.id,
        payment_method=sale.payment_method,
        vendor_customer=sale.buyer_name,
        notes=f"Sale transaction - {sale.notes}" if sale.notes else "Sale transaction"
    )
    accounting_doc = accounting_record.model_dump()
    accounting_doc['created_at'] = accounting_doc['created_at'].isoformat()
    accounting_doc['updated_at'] = accounting_doc['updated_at'].isoformat()
    await db.accounting.insert_one(accounting_doc)

    return sale_obj

@api_router.get("/sales", response_model=List[LivestockSale])
async def get_all_sales(username: str = Depends(verify_token)):
    sales = await db.sales.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    for sale in sales:
        if isinstance(sale.get('created_at'), str):
            sale['created_at'] = datetime.fromisoformat(sale['created_at'])
        if isinstance(sale.get('updated_at'), str):
            sale['updated_at'] = datetime.fromisoformat(sale['updated_at'])
    return sales

@api_router.get("/sales/customers")
async def sales_list_customers(username: str = Depends(verify_token)):
    customers = await db.customers.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    return customers

@api_router.post("/sales/customers")
async def sales_create_customer(customer: SalesCustomerCreate, username: str = Depends(verify_token)):
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": str(uuid.uuid4()),
        "name": customer.name,
        "address": customer.address,
        "email": str(customer.email) if customer.email else None,
        "phone": customer.phone,
        "customer_type": customer.customer_type,
        "notes": customer.notes,
        "created_at": now,
        "updated_at": now,
    }
    await db.customers.insert_one(doc)
    return {key: value for key, value in doc.items() if key != "_id"}

@api_router.get("/sales/{sale_id}", response_model=LivestockSale)
async def get_sale(sale_id: str, username: str = Depends(verify_token)):
    sale = await db.sales.find_one({"id": sale_id}, {"_id": 0})
    if not sale:
        raise HTTPException(status_code=404, detail="Sale record not found")
    if isinstance(sale.get('created_at'), str):
        sale['created_at'] = datetime.fromisoformat(sale['created_at'])
    if isinstance(sale.get('updated_at'), str):
        sale['updated_at'] = datetime.fromisoformat(sale['updated_at'])
    return sale

@api_router.post("/accounting", response_model=AccountingRecord)
async def create_accounting_record(record: AccountingRecordCreate, username: str = Depends(verify_token)):
    accounting_obj = AccountingRecord(**record.model_dump())
    doc = accounting_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.accounting.insert_one(doc)
    return accounting_obj

@api_router.get("/accounting", response_model=List[AccountingRecord])
async def get_all_accounting_records(username: str = Depends(verify_token)):
    records = await db.accounting.find({}, {"_id": 0}).sort("date", -1).to_list(1000)
    for record in records:
        if isinstance(record.get('created_at'), str):
            record['created_at'] = datetime.fromisoformat(record['created_at'])
        if isinstance(record.get('updated_at'), str):
            record['updated_at'] = datetime.fromisoformat(record['updated_at'])
    return records

@api_router.get("/accounting/summary")
async def get_accounting_summary(username: str = Depends(verify_token)):
    pipeline = [
        {
            "$group": {
                "_id": "$type",
                "total": {"$sum": "$amount"},
                "count": {"$sum": 1}
            }
        }
    ]
    summary = await db.accounting.aggregate(pipeline).to_list(100)
    return {"summary": summary}

# Contact routes
# Dedicated transfer contact form endpoint
@api_router.post("/contact/transfer", response_model=TransferContactForm)
async def create_transfer_contact(form: TransferContactForm):
    # Optionally, store in a separate collection or reuse contact_forms with a type
    doc = form.model_dump()
    doc['created_at'] = datetime.now(timezone.utc).isoformat()
    doc['inquiry_type'] = "transfer"
    await db.contact_forms.insert_one(doc)
    return form
@api_router.post("/contact", response_model=ContactSubmissionResponse)
async def create_contact(contact: ContactFormCreate):
    contact_obj = ContactForm(**contact.model_dump())
    doc = contact_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    await db.contact_forms.insert_one(doc)
    notification_sent, notification_error = send_contact_notification(contact_obj)
    return ContactSubmissionResponse(
        contact=contact_obj,
        notification_sent=notification_sent,
        notification_error=notification_error,
    )

@api_router.get("/contact", response_model=List[ContactForm])
async def get_all_contacts(username: str = Depends(verify_token)):
    contacts = await db.contact_forms.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    for contact in contacts:
        if isinstance(contact.get('created_at'), str):
            contact['created_at'] = datetime.fromisoformat(contact['created_at'])
    return contacts

@api_router.patch("/contact/{contact_id}/status")
async def update_contact_status(contact_id: str, status: str, username: str = Depends(verify_token)):
    await db.contact_forms.update_one({"id": contact_id}, {"$set": {"status": status}})
    return {"message": "Status updated"}

# Admin customer account management
@api_router.get("/admin/customers")
async def admin_list_customers(username: str = Depends(verify_token)):
    profiles = await db.customer_profiles.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    accounts = await db.customer_accounts.find({}, {"_id": 0, "password_hash": 0}).to_list(1000)
    account_map = {a["id"]: a for a in accounts}
    result = []
    for profile in profiles:
        account = account_map.get(profile.get("customer_id"), {})
        result.append({
            "id": profile.get("customer_id"),
            "email": profile.get("email"),
            "full_name": profile.get("full_name"),
            "phone": profile.get("phone"),
            "address": profile.get("address"),
            "notes": profile.get("notes"),
            "created_at": account.get("created_at") or profile.get("created_at"),
        })
    return result

@api_router.delete("/admin/customers/{customer_id}")
async def admin_delete_customer(customer_id: str, username: str = Depends(verify_token)):
    await db.customer_accounts.delete_one({"id": customer_id})
    await db.customer_profiles.delete_one({"customer_id": customer_id})
    return {"message": "Customer deleted"}

def _farm_pricing_response(doc: Dict[str, Any]) -> Dict[str, Any]:
    record = {key: value for key, value in doc.items() if key != "_id"}
    market_price = float(record.get("market_price") or 0)
    market_unit = record.get("market_unit") or "per_live_lb"
    farm_cost = float(record.get("farm_cost_per_head") or 0)
    processing_cost = float(record.get("processing_cost_per_head") or 0)
    target_sale_price = float(record.get("target_sale_price") or 0)
    estimated_weight = float(record.get("estimated_weight") or 0)
    total_cost = farm_cost + processing_cost
    sale_total = target_sale_price * estimated_weight
    profit = sale_total - total_cost
    record["market_price_per_lb"] = market_price / 100 if market_unit == "per_cwt" else market_price
    record["total_cost_per_head"] = total_cost
    record["estimated_sale_total"] = sale_total
    record["estimated_profit"] = profit
    record["markup_percent"] = (profit / total_cost * 100) if total_cost else None
    record["margin_percent"] = (profit / sale_total * 100) if sale_total else None
    return record

@api_router.get("/admin/farm-pricing")
async def list_farm_pricing(username: str = Depends(verify_token)):
    records = await db.farm_pricing.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000)
    return [_farm_pricing_response(record) for record in records]

@api_router.post("/admin/farm-pricing")
async def create_farm_pricing(record: FarmPricingRecord, username: str = Depends(verify_token)):
    doc = record.model_dump()
    doc["created_at"] = doc["created_at"].isoformat()
    doc["updated_at"] = doc["updated_at"].isoformat()
    await db.farm_pricing.insert_one(doc)
    return _farm_pricing_response(doc)

@api_router.put("/admin/farm-pricing/{pricing_id}")
async def update_farm_pricing(pricing_id: str, record: FarmPricingRecord, username: str = Depends(verify_token)):
    existing = await db.farm_pricing.find_one({"id": pricing_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Farm pricing record not found")
    doc = record.model_dump()
    doc["id"] = pricing_id
    doc["created_at"] = existing.get("created_at") or doc["created_at"].isoformat()
    doc["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.farm_pricing.replace_one({"id": pricing_id}, doc)
    return _farm_pricing_response(doc)

@api_router.delete("/admin/farm-pricing/{pricing_id}")
async def delete_farm_pricing(pricing_id: str, username: str = Depends(verify_token)):
    result = await db.farm_pricing.delete_one({"id": pricing_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Farm pricing record not found")
    return {"message": "Farm pricing record deleted"}

# About routes
@api_router.get("/about", response_model=AboutContent)
async def get_about():
    about = await db.about_content.find_one({"id": "about_page"}, {"_id": 0})
    if not about:
        raise HTTPException(status_code=404, detail="About page not found")
    if isinstance(about.get('updated_at'), str):
        about['updated_at'] = datetime.fromisoformat(about['updated_at'])
    return about

@api_router.put("/about", response_model=AboutContent)
async def update_about(content: AboutContentUpdate, username: str = Depends(verify_token)):
    update_data = {k: v for k, v in content.model_dump().items() if v is not None}
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    await db.about_content.update_one({"id": "about_page"}, {"$set": update_data})
    updated = await db.about_content.find_one({"id": "about_page"}, {"_id": 0})
    if updated:
        if isinstance(updated.get('updated_at'), str):
            updated['updated_at'] = datetime.fromisoformat(updated['updated_at'])
        return updated
    else:
        raise HTTPException(status_code=404, detail="About page not found after update")

# Blog routes
@api_router.get("/blog", response_model=BlogContent)
async def get_blog():
    blog = await db.blog_content.find_one({"id": "blog_page"}, {"_id": 0})
    if not blog:
        raise HTTPException(status_code=404, detail="Blog page not found")
    if isinstance(blog.get('updated_at'), str):
        blog['updated_at'] = datetime.fromisoformat(blog['updated_at'])
    return blog

@api_router.put("/blog", response_model=BlogContent)
async def update_blog(content: BlogContentUpdate, username: str = Depends(verify_token)):
    update_data = {k: v for k, v in content.model_dump().items() if v is not None}
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    await db.blog_content.update_one({"id": "blog_page"}, {"$set": update_data})
    updated = await db.blog_content.find_one({"id": "blog_page"}, {"_id": 0})
    if updated:
        if isinstance(updated.get('updated_at'), str):
            updated['updated_at'] = datetime.fromisoformat(updated['updated_at'])
        return updated
    else:
        raise HTTPException(status_code=404, detail="Blog page not found after update")

# Settings routes
@api_router.get("/settings", response_model=Settings)
async def get_settings(username: str = Depends(verify_token)):
    settings = await db.settings.find_one({"id": "site_settings"}, {"_id": 0})
    if not settings:
        raise HTTPException(status_code=404, detail="Settings not found")
    if isinstance(settings.get('updated_at'), str):
        settings['updated_at'] = datetime.fromisoformat(settings['updated_at'])
    return settings

@api_router.put("/settings", response_model=Settings)
async def update_settings(settings: SettingsUpdate, username: str = Depends(verify_token)):
    update_data = {k: v for k, v in settings.model_dump().items() if v is not None}
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    await db.settings.update_one({"id": "site_settings"}, {"$set": update_data})
    updated = await db.settings.find_one({"id": "site_settings"}, {"_id": 0})
    if updated:
        if isinstance(updated.get('updated_at'), str):
            updated['updated_at'] = datetime.fromisoformat(updated['updated_at'])
        return updated
    else:
        raise HTTPException(status_code=404, detail="Settings not found after update")

# Farm-issued lineage certificates. Independent of NFT records and wallet settings.
class LineageCertificateRequest(BaseModel):
    livestock_id: str
    design: str = "heritage"
    confirmed: bool = False

LINEAGE_DESIGNS = {"heritage", "registry", "ranch", "pasture", "prestige"}

def _lineage_snapshot(animal):
    # Do not infer breed, registration, parentage or health from absent records.
    def value(key):
        return _safe_display_text(animal.get(key), "")
    def parent(role):
        return " / ".join(filter(None, [value(role + "_name"), value(role + "_tag")]))
    return {
        "name": value("name") or value("tag_number"),
        "tag": value("tag_number"),
        "breed": value("breed"),
        "sex": value("sex"),
        "dob": value("date_of_birth"),
        "color": value("color"),
        "sire": parent("sire"),
        "dam": parent("dam"),
        "registration": value("registration_number"),
        "owner": "Not stated",
    }

def _lineage_digest(record):
    payload = {key: record[key] for key in ("certificate", "issued", "design", "snapshot")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()

@api_router.post("/lineage-certificates", status_code=201)
async def issue_lineage_certificate(request: LineageCertificateRequest, username: str = Depends(verify_token)):
    if not request.confirmed or request.design not in LINEAGE_DESIGNS:
        raise HTTPException(status_code=400, detail="Review the record and confirm a valid certificate design.")
    animal = await db.livestock.find_one({"id": request.livestock_id}, {"_id": 0})
    if not animal:
        raise HTTPException(status_code=404, detail="Livestock not found")
    snapshot = _lineage_snapshot(animal)
    if not snapshot["tag"] or not snapshot["sire"] or not snapshot["dam"] or animal.get("requires_review"):
        raise HTTPException(status_code=409, detail="A reviewed record with an animal tag and both recorded parents is required.")
    record = {
        "certificate": "SRF-LIN-" + uuid.uuid4().hex.upper(),
        "issued": datetime.now(timezone.utc).isoformat(),
        "design": request.design,
        "snapshot": snapshot,
        "livestock_id": request.livestock_id,
        "issued_by": username,
    }
    record["hash"] = _lineage_digest(record)
    # Mongo's unique _id also prevents accidental serial collisions.
    await db.lineage_certificates.insert_one({**record, "_id": record["certificate"]})
    return {key: record[key] for key in ("certificate", "issued", "design", "snapshot", "hash")}

@api_router.get("/lineage-certificates")
async def list_lineage_certificates(username: str = Depends(verify_token)):
    return await db.lineage_certificates.find({}, {"_id": 0, "issued_by": 0}).sort("issued", -1).to_list(1000)

@api_router.get("/lineage-certificates/{certificate}")
async def verify_lineage_certificate(certificate: str):
    # Only deliberately published animal identity and lineage fields, never buyer or admin data.
    record = await db.lineage_certificates.find_one({"_id": certificate.strip().upper()}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Certificate not found")
    if _lineage_digest(record) != record.get("hash"):
        raise HTTPException(status_code=409, detail="Certificate record integrity check failed")
    return {key: record[key] for key in ("certificate", "issued", "design", "snapshot", "hash")}

# NFT routes
@api_router.post("/nft/mint", response_model=NFTRecord)
async def mint_nft(request: NFTMintRequest, username: str = Depends(verify_token)):
    # Verify livestock exists
    livestock = await db.livestock.find_one({"id": request.livestock_id}, {"_id": 0})
    if not livestock:
        raise HTTPException(status_code=404, detail="Livestock not found")

    token_id = f"SRF-{uuid.uuid4().hex[:12].upper()}"
    nft_record_id = str(uuid.uuid4())

    try:
        image_uri, metadata_uri = _build_nft_certificate_assets(
            livestock,
            nft_record_id,
            token_id,
            minted_by=username,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to generate NFT image certificate: {exc}") from exc

    # Create NFT record with generated image/metadata assets.
    nft_record = NFTRecord(
        id=nft_record_id,
        livestock_id=request.livestock_id,
        token_id=token_id,
        metadata_uri=metadata_uri,
        image_uri=image_uri,
        status="minted",
    )
    doc = nft_record.model_dump()
    doc["created_at"] = doc["created_at"].isoformat()
    doc["updated_at"] = doc["updated_at"].isoformat()
    await db.nft_records.insert_one(doc)

    # Update livestock NFT status and token identifier.
    await db.livestock.update_one(
        {"id": request.livestock_id},
        {
            "$set": {
                "nft_minted": True,
                "nft_token_id": token_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        }
    )

    return nft_record

@api_router.get("/nft", response_model=List[NFTRecord])
async def get_nft_records(username: str = Depends(verify_token)):
    records = await db.nft_records.find({}, {"_id": 0}).to_list(1000)
    for record in records:
        if isinstance(record.get('created_at'), str):
            record['created_at'] = datetime.fromisoformat(record['created_at'])
        if isinstance(record.get('updated_at'), str):
            record['updated_at'] = datetime.fromisoformat(record['updated_at'])
    return records

@api_router.get("/nft/{nft_id}", response_model=NFTRecord)
async def get_nft_record(nft_id: str, username: str = Depends(verify_token)):
    record = await db.nft_records.find_one({"id": nft_id}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="NFT record not found")
    if isinstance(record.get('created_at'), str):
        record['created_at'] = datetime.fromisoformat(record['created_at'])
    if isinstance(record.get('updated_at'), str):
        record['updated_at'] = datetime.fromisoformat(record['updated_at'])
    return record

# Product routes
@api_router.post("/products", response_model=Product)
async def create_product(product: ProductCreate, username: str = Depends(verify_token)):
    product_obj = Product(**product.model_dump())
    doc = product_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.products.insert_one(doc)
    return product_obj

@api_router.get("/products", response_model=List[Product])
async def get_all_products():
    products = await db.products.find({"is_available": True}, {"_id": 0}).to_list(1000)
    for product in products:
        if isinstance(product.get('created_at'), str):
            product['created_at'] = datetime.fromisoformat(product['created_at'])
        if isinstance(product.get('updated_at'), str):
            product['updated_at'] = datetime.fromisoformat(product['updated_at'])
    return products

@api_router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str):
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if isinstance(product.get('created_at'), str):
        product['created_at'] = datetime.fromisoformat(product['created_at'])
    if isinstance(product.get('updated_at'), str):
        product['updated_at'] = datetime.fromisoformat(product['updated_at'])
    return product

@api_router.put("/products/{product_id}", response_model=Product)
async def update_product(product_id: str, product: ProductCreate, username: str = Depends(verify_token)):
    existing = await db.products.find_one({"id": product_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    update_data = product.model_dump()
    update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    await db.products.update_one({"id": product_id}, {"$set": update_data})
    updated = await db.products.find_one({"id": product_id}, {"_id": 0})
    if updated:
        if isinstance(updated.get('created_at'), str):
            updated['created_at'] = datetime.fromisoformat(updated['created_at'])
        if isinstance(updated.get('updated_at'), str):
            updated['updated_at'] = datetime.fromisoformat(updated['updated_at'])
        return updated
    else:
        raise HTTPException(status_code=404, detail="Product not found after update")

@api_router.delete("/products/{product_id}")
async def delete_product(product_id: str, username: str = Depends(verify_token)):
    result = await db.products.delete_one({"id": product_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"message": "Product deleted successfully"}

# Order routes
@api_router.post("/orders", response_model=Order)
async def create_order(order: OrderCreate, customer=Depends(verify_customer_token)):
    # Calculate total amount and resolve cut/pricing selections
    total_amount = 0.0
    stored_items: List[Dict[str, Any]] = []

    for item in order.order_items:
        # item is an OrderItem (Pydantic)
        product = await db.products.find_one({"id": item.product_id})
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        if not product.get("is_available", True):
            raise HTTPException(status_code=400, detail=f"Product {product.get('name')} is not available")
        min_order_quantity = product.get("min_order_quantity") or 1
        if item.quantity < min_order_quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Product {product.get('name')} requires a minimum order of {min_order_quantity}",
            )
        max_order_quantity = product.get("max_order_quantity")
        if max_order_quantity is not None and item.quantity > max_order_quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Product {product.get('name')} allows a maximum order of {max_order_quantity}",
            )
        available_quantity = product.get("available_quantity")
        if available_quantity is not None and item.quantity > available_quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Only {available_quantity} units are currently available for {product.get('name')}",
            )

        price_per_unit: Optional[float] = None
        requested_price = float(item.price_per_unit) if item.price_per_unit is not None else None
        if requested_price is not None and requested_price <= 0:
            requested_price = None

        # If product defines cuts, require a cut selection and pick tiered pricing
        if product.get("cuts"):
            if item.cut:
                cuts = product.get("cuts", {})
                cut_info = cuts.get(item.cut)
                if not cut_info:
                    raise HTTPException(status_code=400, detail=f"Cut '{item.cut}' not available for product {product.get('name')}")
                pricing_tier = item.pricing_tier if item.pricing_tier in ["normalized", "premium"] else "normalized"
                price_per_unit = cut_info.get(pricing_tier) or cut_info.get("normalized")
            elif requested_price is not None:
                # Calculator-driven cart items may not include a specific cut yet.
                # Accept the pre-order estimate price and let owner confirm final cut sheet.
                price_per_unit = requested_price
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Product {product.get('name')} requires a cut selection or an estimated price",
                )
        else:
            # Fallback to product-level price
            price_per_unit = requested_price if requested_price is not None else product.get("price_per_unit")
            if price_per_unit is None:
                raise HTTPException(status_code=400, detail=f"Product {product.get('name')} has no price set")

        subtotal = price_per_unit * item.quantity
        total_amount += subtotal

        # store resolved item data
        item_dict = item.model_dump() if hasattr(item, "model_dump") else item.dict()
        item_dict["price_per_unit"] = price_per_unit
        item_dict["product_name"] = product.get("name")
        stored_items.append(item_dict)

    # Build order object for storage/response
    order_data = order.model_dump()
    order_data["order_items"] = stored_items
    order_data["total_amount"] = total_amount
    order_data["checkout_provider"] = "farm_preorder"

    customer_account = await db.customer_accounts.find_one({"email": order.customer_email.strip().lower()}, {"_id": 0})
    if customer_account:
        order_data["customer_id"] = customer_account["id"]

    order_obj = Order(**order_data)
    doc = order_obj.model_dump()
    doc['created_at'] = doc['created_at'].isoformat()
    doc['updated_at'] = doc['updated_at'].isoformat()
    await db.orders.insert_one(doc)

    asyncio.get_event_loop().run_in_executor(None, _notify_farm_new_order, order_obj.model_dump())

    butch_skg.record_order(
        customer_id=f"email:{order.customer_email.strip().lower()}",
        order_details={
            "customer_name": order.customer_name,
            "customer_email": order.customer_email,
            "customer_phone": order.customer_phone,
            "customer_address": order.customer_address,
            "items": stored_items,
            "total": total_amount,
            "status": "pending",
            "pickup_date": order.preferred_pickup_date,
            "notes": order.notes,
            "date": datetime.now(timezone.utc).isoformat(),
        },
    )
    return order_obj

@api_router.get("/orders", response_model=List[Order])
async def get_all_orders(username: str = Depends(verify_token)):
    orders = await db.orders.find({}, {"_id": 0}).to_list(1000)
    for order in orders:
        if isinstance(order.get('created_at'), str):
            order['created_at'] = datetime.fromisoformat(order['created_at'])
        if isinstance(order.get('updated_at'), str):
            order['updated_at'] = datetime.fromisoformat(order['updated_at'])
    return orders

@api_router.get("/orders/{order_id}", response_model=Order)
async def get_order(order_id: str, username: str = Depends(verify_token)):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if isinstance(order.get('created_at'), str):
        order['created_at'] = datetime.fromisoformat(order['created_at'])
    if isinstance(order.get('updated_at'), str):
        order['updated_at'] = datetime.fromisoformat(order['updated_at'])
    return order

@api_router.get("/orders/{order_id}/invoice")
async def get_order_invoice(order_id: str, username: str = Depends(verify_token)):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    invoice_path = generate_order_invoice_pdf(order)
    full_path = ROOT_DIR / invoice_path
    return FileResponse(full_path, media_type="application/pdf", filename=f"invoice_{order_id[-8:]}.pdf")

@api_router.put("/orders/{order_id}/status")
async def update_order_status(order_id: str, status: str, username: str = Depends(verify_token)):
    valid_statuses = ["pending", "confirmed", "processing", "ready", "completed", "cancelled"]
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail="Invalid status")
    
    result = await db.orders.update_one(
        {"id": order_id}, 
        {"$set": {"status": status, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Order not found")
    updated_order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if updated_order:
        send_order_status_notification(updated_order)
    return {"message": f"Order status updated to {status}"}

# Documents endpoints
@api_router.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    title: str = None,
    description: str = None,
    category: str = "other",
    is_public: bool = True,
    username: str = Depends(verify_token)
):
    # Validate category
    valid_categories = ["certificates", "reports", "applications", "other"]
    if category not in valid_categories:
        raise HTTPException(status_code=400, detail="Invalid category")
    
    # Read file content
    content = await file.read()
    
    # Create documents directory if it doesn't exist
    docs_dir = ROOT_DIR / "documents"
    docs_dir.mkdir(exist_ok=True)
    
    # Generate unique filename
    file_extension = file.filename.split('.')[-1] if '.' in file.filename else 'pdf'
    unique_filename = f"{uuid.uuid4()}.{file_extension}"
    file_path = docs_dir / unique_filename
    
    # Save file
    with open(file_path, "wb") as f:
        f.write(content)
    
    # Create document record
    doc_data = {
        "title": title or file.filename,
        "filename": file.filename,
        "description": description,
        "category": category,
        "file_path": f"documents/{unique_filename}",
        "file_size": len(content),
        "mime_type": file.content_type,
        "is_public": is_public,
        "uploaded_by": username,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc)
    }
    
    doc = Document(**doc_data)
    doc_dict = doc.model_dump()
    doc_dict['created_at'] = doc_dict['created_at'].isoformat()
    doc_dict['updated_at'] = doc_dict['updated_at'].isoformat()
    
    result = await db.documents.insert_one(doc_dict)
    doc_dict['id'] = str(result.inserted_id)
    
    return doc

@api_router.get("/documents", response_model=List[Document])
async def get_all_documents(username: str = Depends(verify_token)):
    documents = await db.documents.find({}, {"_id": 0}).to_list(1000)
    for doc in documents:
        if isinstance(doc.get('created_at'), str):
            doc['created_at'] = datetime.fromisoformat(doc['created_at'])
        if isinstance(doc.get('updated_at'), str):
            doc['updated_at'] = datetime.fromisoformat(doc['updated_at'])
    return documents

@api_router.get("/documents/public", response_model=List[Document])
async def get_public_documents():
    documents = await db.documents.find({"is_public": True}, {"_id": 0}).to_list(1000)
    for doc in documents:
        if isinstance(doc.get('created_at'), str):
            doc['created_at'] = datetime.fromisoformat(doc['created_at'])
        if isinstance(doc.get('updated_at'), str):
            doc['updated_at'] = datetime.fromisoformat(doc['updated_at'])
    return documents

@api_router.get("/documents/{document_id}", response_model=Document)
async def get_document(document_id: str, username: str = Depends(verify_token)):
    document = await db.documents.find_one({"id": document_id}, {"_id": 0})
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    if isinstance(document.get('created_at'), str):
        document['created_at'] = datetime.fromisoformat(document['created_at'])
    if isinstance(document.get('updated_at'), str):
        document['updated_at'] = datetime.fromisoformat(document['updated_at'])
    return document

@api_router.put("/documents/{document_id}")
async def update_document(document_id: str, doc_update: dict, username: str = Depends(verify_token)):
    # Validate category if provided
    if 'category' in doc_update:
        valid_categories = ["certificates", "reports", "applications", "other"]
        if doc_update['category'] not in valid_categories:
            raise HTTPException(status_code=400, detail="Invalid category")
    
    doc_update['updated_at'] = datetime.now(timezone.utc).isoformat()
    
    result = await db.documents.update_one(
        {"id": document_id}, 
        {"$set": doc_update}
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"message": "Document updated successfully"}

@api_router.delete("/documents/{document_id}")
async def delete_document(document_id: str, username: str = Depends(verify_token)):
    # Get document info first
    document = await db.documents.find_one({"id": document_id}, {"_id": 0})
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    # Delete file from filesystem
    file_path = ROOT_DIR / document['file_path']
    if file_path.exists():
        file_path.unlink()
    
    # Delete from database
    await db.documents.delete_one({"id": document_id})
    return {"message": "Document deleted successfully"}

@api_router.get("/documents/{document_id}/download")
async def download_document(document_id: str):
    document = await db.documents.find_one({"id": document_id}, {"_id": 0})
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    # Check if document is public
    if not document.get('is_public', False):
        raise HTTPException(status_code=403, detail="Document is not publicly available")
    
    file_path = ROOT_DIR / document['file_path']
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    
    return FileResponse(
        path=file_path,
        filename=document['filename'],
        media_type=document['mime_type']
    )

# Ticker data from USDA API
@api_router.get("/ticker")
async def get_ticker_data():
    base_url = "https://quickstats.nass.usda.gov/api/api_GET/"

    async def latest_farm_price(species_names: List[str]) -> Optional[Dict[str, Any]]:
        query = {"species": {"$in": species_names}}
        records = await db.farm_pricing.find(query, {"_id": 0}).sort("updated_at", -1).to_list(20)
        if not records:
            return None
        record = _farm_pricing_response(records[0])
        price = record.get("market_price")
        unit = record.get("market_unit") or "per_live_lb"
        if unit == "per_cwt":
            display_unit = "cwt"
        elif unit == "per_hanging_lb":
            display_unit = "hanging lb"
        elif unit == "per_packaged_lb":
            display_unit = "packaged lb"
        else:
            display_unit = "lb"
        return {
            "price": float(price or 0),
            "change": 0,
            "unit": display_unit,
            "source": record.get("source_name") or "Farm pricing",
            "updated": record.get("updated_at") or datetime.now(timezone.utc).isoformat(),
        }
    
    def fetch_price(commodity, unit):
        if not USDA_API_KEY:
            return None
        params = {
            "key": USDA_API_KEY,
            "commodity_desc": commodity,
            "statisticcat_desc": "PRICE RECEIVED",
            "unit_desc": unit,
            "year": "2024",  # or current year
            "freq_desc": "ANNUAL"
        }
        try:
            response = requests.get(base_url, params=params, timeout=10)
            data = response.json()
            if data and 'data' in data and data['data']:
                # Get the latest value
                latest = max(data['data'], key=lambda x: x.get('year', 0))
                price = float(latest.get('Value', 0))
                return price
        except:
            pass
        return None
    
    now = datetime.now(timezone.utc).isoformat()
    sheep_farm = await latest_farm_price(["sheep", "lamb"])
    hog_farm = await latest_farm_price(["hog", "pork"])
    cattle_farm = await latest_farm_price(["cattle", "beef"])

    sheep_price = fetch_price("SHEEP", "$ / LB") or 2.85
    hog_price = fetch_price("HOGS", "$ / CWT") or 95.50
    cattle_price = fetch_price("CATTLE", "$ / CWT") or 185.75
    
    return {
        "sheep": sheep_farm or {"price": sheep_price, "change": 0.05, "unit": "lb", "source": "USDA fallback", "updated": now},
        "hog": hog_farm or {"price": hog_price, "change": -1.25, "unit": "cwt", "source": "USDA fallback", "updated": now},
        "cattle": cattle_farm or {"price": cattle_price, "change": 2.30, "unit": "cwt", "source": "USDA fallback", "updated": now}
    }

# Image upload
@api_router.post("/upload")
async def upload_image(file: UploadFile = File(...), username: str = Depends(verify_token)):
    # Read file content
    content = await file.read()
    # Convert to base64
    base64_image = base64.b64encode(content).decode('utf-8')
    # Return data URL
    return {"url": f"data:{file.content_type};base64,{base64_image}"}

# Include routers
api_router.include_router(inventory_router)
api_router.include_router(sales_router)
api_router.include_router(accounting_router)
if worker_chat_router is not None:
    api_router.include_router(worker_chat_router)
api_router.include_router(butcher_compat_router)
api_router.include_router(butch_router)
api_router.include_router(admin_orb_router)
api_router.include_router(substrate_router)
if mobile_capture_router is not None:
    api_router.include_router(mobile_capture_router)
if gpu_router is not None:
    api_router.include_router(gpu_router)
@api_router.get("/health")
async def health_check():
    return {"status": "ok"}

app.include_router(api_router)
app.include_router(create_farm_goal_router(db))
app.include_router(create_farm_pricing_router(db))

# Mount static files
from fastapi.staticfiles import StaticFiles
app.mount("/images", StaticFiles(directory=ROOT_DIR.parent / "assets" / "images"), name="images")
app.mount("/audio", StaticFiles(directory=ROOT_DIR.parent / "assets" / "audio"), name="audio")
app.mount("/butch_audio", StaticFiles(directory=butch_voice.audio_cache), name="butch_audio")

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
