"""Meta (Facebook / Instagram) Pixel + Conversions API, and GA4 ecommerce events.

The same five events also go to GA4 in the browser (view_item, add_to_cart, begin_checkout,
purchase with transaction_id) when a GA4 measurement id is set in SEO settings.

Every event is sent twice with the SAME event_id, and Meta keeps one:
  browser  fbq('track', name, data, {eventID})          (storefront/meta_pixel.html)
  server   POST https://graph.facebook.com/<ver>/<pixel>/events   (Conversions API, Celery)

    PageView          every storefront page                       browser + server
    ViewContent       product page                                browser + server
    AddToCart         cart item created (AJAX)                    server now, browser right after
    InitiateCheckout  checkout page                               browser + server
    Purchase          order placed                                server now, browser on the next page

Customer details sent to Meta (e-mail, phone, name, city, country, id) are SHA-256 hashed as
Meta requires; IP, user agent and the _fbp/_fbc cookies are sent as-is for matching.
content_ids are product SKUs, the same ids as the Google / Meta product feed.
"""
import hashlib
import logging
import re
import time
import uuid

import requests
from django.db import transaction

from .models import MetaEventLog, SeoSettings

log = logging.getLogger("storefront.meta")
GRAPH = "https://graph.facebook.com"
SESSION_KEY = "meta_pending_events"
TIMEOUT = 10


def settings_obj():
    return SeoSettings.get()


def pixel_on(s=None):
    s = s or settings_obj()
    return bool(s.meta_pixel_enabled and s.meta_pixel_id)


def ga4_on(s=None):
    s = s or settings_obj()
    return bool(getattr(s, "google_analytics_id", ""))


def browser_on(s=None):
    """Some browser tag (Meta Pixel or GA4) shows these events."""
    s = s or settings_obj()
    return pixel_on(s) or ga4_on(s)


def capi_on(s=None):
    s = s or settings_obj()
    return bool(s.meta_capi_enabled and s.meta_pixel_id and s.meta_capi_token)


def _tracking_allowed(request):
    """Same rules as the shop's own analytics: no bots, respect Do Not Track / GPC if set."""
    info = getattr(request, "analytics", None) or {}
    if info.get("is_bot"):
        return False
    try:
        from analytics.models import AnalyticsSettings
        if AnalyticsSettings.get().respect_dnt and info.get("dnt"):
            return False
    except Exception:
        pass
    return True


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _h(value):
    value = (value or "").strip().lower()
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def normalize_phone(phone, country="92"):
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = country + digits[1:]       # 0300 1234567 -> 923001234567
    return digits


def user_data(request, user=None, address=None):
    meta = request.META if request is not None else {}
    info = getattr(request, "analytics", None) or {}
    user = user or (getattr(request, "user", None) if request is not None else None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    if user is not None and address is None:
        try:
            from accounts.models import Address
            address = (Address.objects.filter(user=user, is_default=True).first()
                       or Address.objects.filter(user=user).first())
        except Exception:
            address = None
    ud = {}
    ip = info.get("raw_ip") or info.get("ip")
    if not ip and request is not None:
        from analytics.ip import client_ip
        ip = client_ip(request)[0]
    if ip:
        ud["client_ip_address"] = ip
    ua = meta.get("HTTP_USER_AGENT", "")
    if ua:
        ud["client_user_agent"] = ua[:500]
    cookies = getattr(request, "COOKIES", {}) if request is not None else {}
    if cookies.get("_fbp"):
        ud["fbp"] = cookies["_fbp"][:120]
    if cookies.get("_fbc"):
        ud["fbc"] = cookies["_fbc"][:250]
    elif request is not None and request.GET.get("fbclid"):
        ud["fbc"] = f"fb.1.{int(time.time() * 1000)}.{request.GET['fbclid'][:200]}"
    if user is not None:
        for key, val in (("em", user.email), ("external_id", str(user.pk))):
            hv = _h(val)
            if hv:
                ud[key] = [hv]
        names = (getattr(user, "full_name", "") or "").split()
        if names:
            ud["fn"] = [_h(names[0])]
            if len(names) > 1:
                ud["ln"] = [_h(names[-1])]
    if address is not None:
        ph = _h(normalize_phone(getattr(address, "phone", "")))
        if ph:
            ud["ph"] = [ph]
        ct = _h(re.sub(r"[^a-z]", "", (getattr(address, "city", "") or "").lower()))
        if ct:
            ud["ct"] = [ct]
        zp = _h(re.sub(r"\s", "", getattr(address, "postal_code", "") or ""))
        if zp:
            ud["zp"] = [zp]
        country = (getattr(address, "country", "") or "Pakistan").lower()
        ud["country"] = [_h("pk" if country in ("pakistan", "pk") else country[:2])]
    elif "country" not in ud:
        ud["country"] = [_h("pk")]
    return ud


def product_data(product, variant=None, price=None, quantity=1):
    from decimal import Decimal
    if price is None:
        try:
            from storefront.seo import product_price
            price = product_price(product)[0]
        except Exception:
            price = getattr(variant, "price", None) or product.price
    price = Decimal(price or 0)
    sku = (getattr(variant, "sku", "") or product.sku or str(product.pk))
    return {"content_ids": [str(product.sku or product.pk)], "content_type": "product",
            "content_name": (product.name or "")[:200], "currency": "PKR",
            "value": float(price * int(quantity or 1)),
            "contents": [{"id": str(product.sku or product.pk), "quantity": int(quantity or 1),
                          "item_price": float(price), "variant_sku": sku}]}


def order_data(order):
    items = list(order.items.select_related("product", "variant"))
    contents = [{"id": str(i.product.sku or i.product_id) if i.product else str(i.pk), "quantity": i.quantity,
                 "item_price": float(i.price)} for i in items]
    return {"currency": "PKR", "value": float(order.total_amount or 0), "order_id": str(order.order_number),
            "content_type": "product", "content_ids": [c["id"] for c in contents], "contents": contents,
            "num_items": sum(i.quantity for i in items)}


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------
def build_event(name, request, custom_data=None, user=None, address=None, event_id=None, source_url=None):
    url = source_url or (request.build_absolute_uri() if request is not None else "")
    return {"event_name": name, "event_time": int(time.time()), "event_id": event_id or uuid.uuid4().hex,
            "action_source": "website", "event_source_url": url[:1000],
            "user_data": user_data(request, user=user, address=address), "custom_data": custom_data or {}}


def send_capi(events, test_code=None):
    """POST events to the Conversions API. Returns (ok, status, message). Logged in MetaEventLog."""
    s = settings_obj()
    if not capi_on(s):
        return False, None, "Conversions API is off"
    body = {"data": events}
    code = test_code if test_code is not None else s.meta_test_event_code
    if code:
        body["test_event_code"] = code
    ver = (s.meta_api_version or "v22.0").strip()
    try:
        r = requests.post(f"{GRAPH}/{ver}/{s.meta_pixel_id}/events", json=body, timeout=TIMEOUT,
                          params={"access_token": s.meta_capi_token})
        data = r.json() if r.content else {}
        ok = r.status_code == 200 and data.get("events_received", 0) >= 1
        msg = (f"Received {data.get('events_received')} event(s)" if ok
               else data.get("error", {}).get("message", f"HTTP {r.status_code}"))
        status = r.status_code
    except (requests.RequestException, ValueError) as exc:
        ok, status, msg = False, None, f"Could not reach Meta: {exc.__class__.__name__}"
    for e in events:
        MetaEventLog.objects.create(event_name=e.get("event_name", "")[:40], event_id=e.get("event_id", "")[:64],
                                    ok=ok, status_code=status, message=msg[:1000], test=bool(code))
    if not ok:
        log.warning("Meta CAPI %s: %s", [e.get("event_name") for e in events], msg)
    return ok, status, msg


def _send_later(event):
    if not capi_on():
        return

    def go():
        try:
            from .tasks import meta_send_event
            meta_send_event.delay(event)
        except Exception:           # broker down: send now, it only takes a moment
            send_capi([event])
    transaction.on_commit(go)


def track(name, request, custom_data=None, user=None, address=None, browser="queue"):
    """Record one event: Conversions API now (background) and the Pixel in the browser with the same id.
    browser="queue": shown by the next Pixel render (AJAX actions);  "now": returned for this page;
    None: server only."""
    if request is None or not _tracking_allowed(request):
        return None
    s = settings_obj()
    if not (browser_on(s) or capi_on(s)):
        return None
    event = build_event(name, request, custom_data, user=user, address=address)
    from .consent import allowed
    if allowed(request, "marketing"):   # cookie banner: no server copy without marketing consent
        _send_later(event)
    browser_event = {"name": name, "id": event["event_id"], "data": dict(custom_data or {})}
    if browser_on(s) and browser == "queue" and hasattr(request, "session"):
        pending = request.session.get(SESSION_KEY, [])[-9:]
        pending.append(browser_event)
        request.session[SESSION_KEY] = pending
    return browser_event


def pop_pending(request):
    if not hasattr(request, "session"):
        return []
    events = request.session.pop(SESSION_KEY, None) or []
    if events:
        request.session.modified = True
    return events
