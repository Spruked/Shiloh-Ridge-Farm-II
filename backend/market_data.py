"""USDA AMS livestock transaction prices for the farm ticker.

The Daily Direct Hog and 5 Area Cattle reports are available from the public
USDA Data Mart API. Sheep auction reports use USDA MARS; MARS_API_KEY is an
optional My Market News API key (also accepted as USDA_API_KEY). Quotes are
published observations, not streaming prices. We keep the last real report
through closures, weekends, holidays, and temporary source outages.
"""
import json
import logging
import math
import os
import re
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import requests

logger = logging.getLogger(__name__)
REFRESH_SECONDS = 15 * 60
DATAMART = "https://mpr.datamart.ams.usda.gov/services/v1.1/reports/{}"
MARS = "https://marsapi.ams.usda.gov/services/v1.2/reports/{}"
HEADERS = {"User-Agent": "ShilohRidgeFarm/1.0 (USDA AMS market report reader)"}
REPORTS = {
    "sheep": {"id": 2014, "source": "USDA AMS San Angelo Sheep & Goat Auction (Tuesday)", "cadence": "weekly"},
    "hog": {"id": 3458, "source": "USDA AMS Daily Direct Prior Day Hog Report", "cadence": "business_daily"},
    "cattle": {"id": 2466, "source": "USDA AMS 5 Area Daily Weighted Average Direct Slaughter Cattle - Negotiated", "cadence": "business_daily"},
}
_cache: Dict[str, Dict[str, Any]] = {}
_fetched_at = 0.0
_fetch_lock = threading.Lock()
_cache_path = Path(os.environ.get("SHILOH_MARKET_CACHE", "/app/vault_system/site_data/market_data_cache.json"))
CENTRAL = ZoneInfo("America/Chicago")


def _load_cache() -> None:
    if _cache:
        return
    try:
        data = json.loads(_cache_path.read_text())
        _cache.update({k: v for k, v in data.items() if k in REPORTS and isinstance(v, dict)})
    except (OSError, ValueError):
        pass


def _save_cache() -> None:
    try:
        _cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="market-", suffix=".json", dir=_cache_path.parent)
        with os.fdopen(fd, "w") as stream:
            json.dump(_cache, stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, _cache_path)
    except OSError as exc:
        logger.warning("market quote cache could not be persisted: %s", exc)


def _num(value: Any) -> Optional[float]:
    if value is None or value == "" or value == "-":
        return None
    try:
        value = float(str(value).replace(",", ""))
        return value if math.isfinite(value) and value > 0 else None
    except (TypeError, ValueError):
        return None


def _signed_num(value: Any) -> Optional[float]:
    if value is None or value == "" or value == "-" or value == "*":
        return None
    try:
        number = float(str(value).replace(",", ""))
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None
def _date(value: str) -> date:
    value = value.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%a %b %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value[:10] if fmt in ("%m/%d/%Y", "%Y-%m-%d") else value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognized USDA report date: {value!r}")


def _holiday_dates(year: int) -> set:
    """US federal market holidays used when judging a business-daily report."""
    fixed = [(1, 1), (6, 19), (7, 4), (11, 11), (12, 25)]
    holidays = set()
    for month, day in fixed:
        d = date(year, month, day)
        holidays.add(d + timedelta(days=1) if d.weekday() == 6 else d - timedelta(days=1) if d.weekday() == 5 else d)
    # MLK, Presidents, Memorial, Labor, Columbus, Thanksgiving.
    def nth_weekday(month: int, weekday: int, n: int) -> date:
        d = date(year, month, 1)
        return d + timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))
    def last_weekday(month: int, weekday: int) -> date:
        d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        return d - timedelta(days=(d.weekday() - weekday) % 7)
    holidays.update((nth_weekday(1, 0, 3), nth_weekday(2, 0, 3), last_weekday(5, 0), nth_weekday(9, 0, 1), nth_weekday(10, 0, 2), nth_weekday(11, 3, 4)))
    return holidays


def _business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in _holiday_dates(d.year)


def _is_due(report_date: date, cadence: str, now: date) -> bool:
    if cadence == "weekly":
        # San Angelo sheep sale/report is Tuesday; a holiday week may release later.
        due = report_date + timedelta(days=7)
        while not _business_day(due):
            due += timedelta(days=1)
        local_now = datetime.now(CENTRAL)
        return now > due or (now == due and local_now.hour >= 18)
    day = report_date + timedelta(days=1)
    while not _business_day(day):
        day += timedelta(days=1)
    local_now = datetime.now(CENTRAL)
    return now > day or (now == day and local_now.hour >= 13)


def _last_good(key: str) -> Optional[Dict[str, Any]]:
    item = _cache.get(key)
    if not item:
        return None
    item = dict(item)
    item["stale"] = _is_due(_date(item.get("publication_date_iso") or item["report_date_iso"]), REPORTS[key]["cadence"], datetime.now(CENTRAL).date())
    item["open"] = False
    return item


def _report_payload(report_id: int, auth: Optional[tuple] = None, mars: bool = False) -> Any:
    url = (MARS if mars else DATAMART).format(report_id)
    params = {"q": "", "allSections": "true"} if mars else {"lastReports": "10", "allSections": "true"}
    response = requests.get(url, params=params, headers=HEADERS, auth=auth, timeout=25)
    response.raise_for_status()
    return response.json()


def _sections(payload: Any) -> Dict[str, list]:
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise ValueError("USDA report response is not a section list")
    return {str(s.get("reportSection", "Summary")).lower(): s.get("results", []) for s in payload if isinstance(s, dict)}


def _record(key: str, payload: Any) -> Dict[str, Any]:
    sections = _sections(payload)
    config = REPORTS[key]
    rows = []
    if key == "cattle":
        rows = sections.get("detail", [])
        # Select the live weight total for all beef type, excluding dressed rows,
        # class rows and prior-period comparison rows.
        rows = [r for r in rows if str(r.get("class_description", "")).upper() == "ALL BEEF TYPE"
                and str(r.get("selling_basis_desc", r.get("selling_basis_description", ""))).upper().startswith("LIVE")
                and str(r.get("grade_description", "Total all grades")).lower() == "total all grades"
                and not r.get("current_period")]
        if not rows:
            rows = [r for r in sections.get("detail", []) if str(r.get("class_description", "")).lower() == "steer"
                    and str(r.get("selling_basis_desc", r.get("selling_basis_description", ""))).lower().startswith("live")
                    and _num(r.get("weighted_avg_price")) is not None and not r.get("current_period")]
        price_fields = ("weighted_avg_price",)
    elif key == "hog":
        rows = sections.get("national volume and price data", [])
        # The same report also carries carcass-basis figures; use only the
        # published live-basis direct negotiated transaction average.
        rows = [r for r in rows if "live basis" in str(r.get("purchase_type", "")).lower() and _num(r.get("price_avg")) is not None]
        price_fields = ("price_avg",)
    else:
        rows = [r for section, found in sections.items() if section not in ("summary", "history") for r in found]
        # Auction reports have published weighted-average sale prices. Never
        # substitute a carcass/cutout report or derive a live price.
        rows = [r for r in rows if re.search(r"sheep|lamb", " ".join(str(r.get(field, "")) for field in ("class_description", "commodity", "commodity_description", "category", "grade_description", "description")), re.I)]
        rows = [r for r in rows if _num(r.get("weighted_avg_price")) is not None]
        price_fields = ("weighted_avg_price",)
    valid = []
    for row in rows:
        price = next((_num(row.get(field)) for field in price_fields if _num(row.get(field)) is not None), None)
        report_date = row.get("report_date") or row.get("report_begin_date") or row.get("report_end_date")
        if price is None or not report_date:
            continue
        basis = str(row.get("selling_basis_desc", row.get("selling_basis_description", ""))).lower()
        if key == "cattle" and not basis.startswith("live"):
            continue
        valid.append((price, _date(report_date), row))
    if not valid:
        raise ValueError(f"USDA report {config['id']} contains no valid {key} transaction price")
    # Choose current date first; among same-date eligible detail rows, the report's
    # all-beef-type aggregate is the unique cattle price, hog data is national.
    price, report_day, row = max(valid, key=lambda found: found[1])
    published = row.get("published_date") or row.get("published_date_time")
    pub_day = report_day
    if published:
        published_at = datetime.strptime(published, "%m/%d/%Y %H:%M:%S").replace(tzinfo=CENTRAL)
        pub_day = published_at.date()
        stamp = int(published_at.timestamp())
    else:
        stamp = int(datetime.combine(report_day, datetime.min.time(), CENTRAL).timestamp())
    summary = sections.get("summary", [])
    if summary:
        latest_published = summary[0].get("published_date") or summary[0].get("published_date_time")
        if latest_published:
            latest_at = datetime.strptime(latest_published, "%m/%d/%Y %H:%M:%S").replace(tzinfo=CENTRAL)
            if latest_at.timestamp() > stamp:
                pub_day = latest_at.date()
                stamp = int(latest_at.timestamp())
    return {
        "price": round(price, 2), "change": _signed_num(row.get("price_chg")), "unit": "cwt", "source": config["source"],
        "basis": row.get("purchase_type") or row.get("selling_basis_desc") or row.get("selling_basis_description") or "Live weight",
        "report_date": report_day.strftime("%B %d, %Y"), "report_date_iso": report_day.isoformat(),
        "publication_date_iso": pub_day.isoformat(), "as_of": stamp,
        "stale": _is_due(pub_day, config["cadence"], datetime.now(CENTRAL).date()), "open": False,
    }


def _fetch(key: str) -> Dict[str, Any]:
    config = REPORTS[key]
    api_key = os.getenv("MARS_API_KEY") or os.getenv("USDA_API_KEY")
    if api_key:
        try:
            return _record(key, _report_payload(config["id"], auth=(api_key, ""), mars=True))
        except Exception as exc:
            logger.warning("USDA MARS %s report unavailable; using its official public report feed: %s", key, exc)
    if key == "sheep":
        return _sheep_pdf()
    else:
        payload = _report_payload(config["id"])
    return _record(key, payload)


def _sheep_pdf() -> Dict[str, Any]:
    """Read the official live auction PDF when MARS credentials are not configured."""
    import io
    from pypdf import PdfReader

    response = requests.get("https://www.ams.usda.gov/mnreports/AMS_2014.pdf", headers=HEADERS, timeout=25)
    response.raise_for_status()
    text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(response.content)).pages)
    match = re.search(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})", text)
    if not match:
        raise ValueError("USDA sheep auction PDF has no recognizable report date")
    report_day = _date(match.group(0))
    start = text.find("HAIR BREEDS - Choice and Prime 1-3")
    if start < 0:
        raise ValueError("USDA sheep auction PDF has no hair-breed slaughter lamb transaction table")
    stops = [p for p in (text.find("HAIR EWES", start), text.find("HAIR RAMS", start), text.find("FEEDER SHEEP/LAMBS", start)) if p >= 0]
    lines = [line.strip() for line in text[start:min(stops) if stops else len(text)].splitlines()]
    total_value = total_head = 0.0
    for index, line in enumerate(lines):
        if not re.fullmatch(r"[\d,]+", line) or index + 4 >= len(lines):
            continue
        head, avg_weight, avg_price = _num(line), _num(lines[index + 2]), _num(lines[index + 4])
        if head and avg_weight and avg_price and "-" not in lines[index + 4]:
            total_value += head * avg_price
            total_head += head
    if not total_head:
        raise ValueError("USDA sheep auction PDF has no valid live sale prices")
    stamp = int(datetime.combine(report_day, datetime.min.time(), CENTRAL).timestamp())
    return {
        "price": round(total_value / total_head, 2), "change": None, "unit": "cwt",
        "source": "USDA AMS San Angelo hair-breed slaughter lamb auction (Choice/Prime 1-3)",
        "report_date": report_day.strftime("%B %d, %Y"), "report_date_iso": report_day.isoformat(),
        "publication_date_iso": report_day.isoformat(), "as_of": stamp,
        "stale": _is_due(report_day, REPORTS["sheep"]["cadence"], datetime.now(CENTRAL).date()), "open": False,
    }


def snapshot() -> Dict[str, Optional[Dict[str, Any]]]:
    global _fetched_at
    with _fetch_lock:
        _load_cache()
        if time.time() - _fetched_at >= REFRESH_SECONDS:
            changed = False
            for key in REPORTS:
                try:
                    latest = _fetch(key)
                    previous = _cache.get(key)
                    if not previous or latest["report_date_iso"] >= previous.get("report_date_iso", ""):
                        _cache[key] = latest
                        changed = True
                except Exception as exc:
                    logger.warning("USDA AMS %s report unavailable; keeping last published quote: %s", key, exc)
            _fetched_at = time.time()
            if changed:
                _save_cache()
    return {key: _last_good(key) for key in REPORTS}


def multiplier(meat_type: str) -> Dict[str, Any]:
    """Market multiplier remains neutral; USDA ticker quotes never fabricate calculator prices."""
    return {"factor": 1.0, "live": False, "note": "USDA livestock quotes are informational; farm prices remain unchanged."}
