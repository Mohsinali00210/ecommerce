"""Recording visits, page views, product events, activity (login, cart, orders...) and order audits.

The middleware puts a small "who is this request" record in a context variable, so model
signals (cart item saved, order created, user signed up) can log the IP / device / location
of the request that caused them without any view changing.
"""
import contextvars
import logging
import re
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import ip as iputil
from . import ua as uaparse
from .models import (ActivityLog, AnalyticsSettings, OrderAudit, PageView, ProductEvent, VisitorLocation,
                     VisitorSession)

log = logging.getLogger("analytics")

current = contextvars.ContextVar("analytics_request", default=None)

VISITOR_COOKIE, SESSION_COOKIE = "sz_vid", "sz_sid"
UUID_RE = re.compile(r"^[0-9a-f]{32}$")
SEARCH = ("google.", "bing.", "yahoo.", "duckduckgo.", "yandex.", "baidu.", "ecosia.", "search.brave")
SOCIAL = ("facebook.", "fb.", "instagram.", "tiktok.", "twitter.", "x.com", "t.co", "linkedin.", "pinterest.",
          "youtube.", "whatsapp.", "wa.me", "reddit.", "snapchat.", "threads.")
EXCLUDED_PREFIXES = ("/Adminpanel/", "/admin/", "/api/", "/static/", "/media/", "/payments/", "/couriers/",
                     "/chat/", "/a/", "/feeds/", "/sitemap", "/robots.txt", "/favicon", "/__")
MAX_PAGE_SECONDS = 1800


def safe(fn):
    """Run an analytics write in its own savepoint: if it fails, the shop's own transaction
    (order placement, login...) carries on untouched."""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            with transaction.atomic():
                return fn(*a, **kw)
        except Exception:
            log.exception("analytics: %s failed", fn.__name__)
            return None
    return wrapper


# ---------------------------------------------------------------------------
# Request info
# ---------------------------------------------------------------------------
def _cookie_id(request, name):
    v = (request.COOKIES.get(name) or "").strip().lower()
    return v if UUID_RE.match(v) else ""


def build_info(request):
    s = AnalyticsSettings.get()
    raw_ip, forwarded = iputil.client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")[:400]
    parsed = uaparse.parse(ua)
    stored_ip = raw_ip if s.store_full_ip else iputil.mask(raw_ip)
    vid = _cookie_id(request, VISITOR_COOKIE)
    return {
        "ip": stored_ip, "raw_ip": raw_ip, "ip_masked": bool(raw_ip and stored_ip != raw_ip),
        "forwarded": forwarded, "ua": ua, **parsed,
        "visitor_id": vid or uuid.uuid4().hex, "new_visitor_cookie": not vid,
        "session_id": _cookie_id(request, SESSION_COOKIE),
        "accept_language": request.META.get("HTTP_ACCEPT_LANGUAGE", "")[:100],
        "dnt": request.META.get("HTTP_DNT") == "1" or request.META.get("HTTP_SEC_GPC") == "1",
        "path": (getattr(request, "path", "") or "")[:255], "method": (request.method or "")[:8],
        "request": request,
    }


def info_or_none():
    return current.get()


def location_for(ip):
    """Cached location (or None). Unknown IPs are looked up in the background."""
    if not ip:
        return None
    loc = VisitorLocation.objects.filter(ip_address=ip).first()
    from .geo import needs_lookup
    if needs_lookup(loc):
        try:
            from .tasks import lookup_ip
            transaction.on_commit(lambda: lookup_ip.delay(ip))
        except Exception:  # broker down: the nightly task catches up
            pass
    return loc if loc and not loc.lookup_failed else None


def _device_kwargs(info):
    return {"device": info.get("device", ""), "browser": info.get("browser", ""),
            "operating_system": info.get("os", ""), "user_agent": info.get("ua", "")}


def _geo_kwargs(loc):
    if not loc:
        return {}
    return {f: getattr(loc, f) for f in ("country", "country_code", "region", "city", "latitude", "longitude",
                                         "timezone")}


# ---------------------------------------------------------------------------
# Visitor sessions and page views
# ---------------------------------------------------------------------------
def traffic_source(referrer, own_host, query, ua="", share=None):
    """direct / search / social / referral / campaign / email."""
    from . import shares
    q = parse_qs(query or "")
    medium = (q.get("utm_medium") or [""])[0].lower()
    network = shares.social_network(referrer, (q.get("utm_source") or [""])[0], ua, share)
    if share is not None:
        if share.network == "email":
            return "email"
        return "social" if network or share.network in ("native", "copy") else "referral"
    if q.get("utm_source") or q.get("gclid") or q.get("fbclid"):
        if medium == "email":
            return "email"
        if network and not shares.is_paid(medium):
            return "social"
        if q.get("fbclid") and not q.get("utm_source"):
            return "social"
        return "campaign"
    host = urlsplit(referrer or "").netloc.lower().split(":")[0]
    if host and host != own_host.split(":")[0]:
        if any(s in host for s in SEARCH):
            return "search"
        return "social" if network else "referral"
    return "social" if network else "direct"     # in-app browsers often send no referrer


def should_track(request, response, info, s):
    if not s.enabled or info.get("is_bot") or (s.respect_dnt and info.get("dnt")):
        return False
    if request.method != "GET" or response.status_code != 200:
        return False
    if "text/html" not in response.get("Content-Type", ""):
        return False
    if request.path.startswith(EXCLUDED_PREFIXES):
        return False
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return False
    dest = request.headers.get("Sec-Fetch-Dest")
    if dest and dest != "document":          # fetch()ed partials (quick view) aren't page views
        return False
    user = getattr(request, "user", None)
    if s.exclude_staff and getattr(user, "is_staff", False):
        return False
    return True


def get_or_start_session(request, info, s, now):
    sid = info.get("session_id")
    timeout = timedelta(minutes=max(5, s.session_timeout_minutes))
    sess = VisitorSession.objects.filter(session_id=sid).first() if sid else None
    if sess and sess.last_activity_at >= now - timeout and sess.visitor_id == info["visitor_id"]:
        return sess, False
    if sess and not sess.ended_at:
        VisitorSession.objects.filter(pk=sess.pk).update(ended_at=sess.last_activity_at)
    user = getattr(request, "user", None)
    loc = location_for(info["ip"])
    ref = request.META.get("HTTP_REFERER", "")[:500]
    q = parse_qs(request.META.get("QUERY_STRING", ""))
    from . import shares
    share = info.get("share_obj")                       # opened a shared link just now
    utm_source = (q.get("utm_source") or [""])[0]
    sess = VisitorSession.objects.create(
        session_id=uuid.uuid4().hex, visitor_id=info["visitor_id"],
        user=user if getattr(user, "is_authenticated", False) else None,
        ip_address=info["ip"], ip_masked=info["ip_masked"], accept_language=info["accept_language"],
        referrer_url=ref, traffic_source=traffic_source(ref, request.get_host().lower(),
                                                        request.META.get("QUERY_STRING", ""), info.get("ua", ""),
                                                        share),
        social_network=shares.social_network(ref, utm_source, info.get("ua", ""), share)[:20],
        share_link=share,
        utm_source=(q.get("utm_source") or [""])[0][:100], utm_medium=(q.get("utm_medium") or [""])[0][:100],
        utm_campaign=(q.get("utm_campaign") or [""])[0][:100],
        landing_page=request.get_full_path()[:500],
        is_returning=VisitorSession.objects.filter(visitor_id=info["visitor_id"]).exists(),
        started_at=now, last_activity_at=now, **_device_kwargs(info), **_geo_kwargs(loc),
    )
    return sess, True


@safe
def track_page(request, response, info):
    """Called by the middleware after a storefront page was rendered."""
    s = AnalyticsSettings.get()
    if not should_track(request, response, info, s):
        return None
    now = timezone.now()
    sess, new = get_or_start_session(request, info, s, now)
    info["session_id"] = sess.session_id
    info["session_obj"] = sess
    path = request.get_full_path()[:500]
    match = getattr(request, "resolver_match", None)
    prev = None if new else PageView.objects.filter(session=sess, is_exit=True).order_by("-entered_at").first()
    if prev:
        spent = prev.time_spent or min(int((now - prev.entered_at).total_seconds()), MAX_PAGE_SECONDS)
        PageView.objects.filter(pk=prev.pk).update(is_exit=False, exited_at=prev.exited_at or now, time_spent=spent)
    pv = PageView.objects.create(
        session=sess, visitor_id=sess.visitor_id, page_url=path, url_name=(match.url_name or "")[:80] if match else "",
        referrer_url=request.META.get("HTTP_REFERER", "")[:500], previous_page=prev.page_url if prev else "",
        entered_at=now, is_entry=new, is_exit=True, token=info.get("pv_token", ""),
    )
    user = getattr(request, "user", None)
    updates = {"page_views": F("page_views") + 1, "exit_page": path, "last_activity_at": now,
               "duration": max(0, int((now - sess.started_at).total_seconds()))}
    if getattr(user, "is_authenticated", False) and not sess.user_id:
        updates["user"] = user
    VisitorSession.objects.filter(pk=sess.pk).update(**updates)
    request._analytics_pageview = pv
    _server_product_events(request, info, sess, match, now)
    return pv


def _variant_attrs(variant):
    """'Color: Red, Size: XL' -> size / color for the variant report."""
    out = {"sku": "", "size": "", "color": "", "price": None}
    if not variant:
        return out
    out["sku"], out["price"] = (variant.sku or "")[:100], variant.price
    for part in (variant.name or "").split(","):
        k, _, v = part.partition(":")
        k, v = k.strip().lower(), v.strip()[:60]
        if not v:
            continue
        if k in ("size", "sizes"):
            out["size"] = v
        elif k in ("color", "colour", "colors"):
            out["color"] = v
    return out


@safe
def product_event(event_type, product, variant=None, info=None, quantity=1, seconds=0, user=None, session=None):
    """Record one ProductEvent. `info` defaults to the current request."""
    info = info or info_or_none() or {}
    s = AnalyticsSettings.get()
    if not s.enabled or info.get("is_bot") or (s.respect_dnt and info.get("dnt") and event_type in
                                                ("view", "click", "variant_view", "time")):
        return None
    req = info.get("request")
    if user is None and req is not None and getattr(getattr(req, "user", None), "is_authenticated", False):
        user = req.user
    if s.exclude_staff and getattr(user, "is_staff", False) and event_type in ("view", "click", "variant_view", "time"):
        return None
    if session is None:
        session = info.get("session_obj")
        if session is None and info.get("session_id"):
            session = VisitorSession.objects.filter(session_id=info["session_id"]).first()
    return ProductEvent.objects.create(
        product=product, variant=variant, visitor_id=info.get("visitor_id", ""), session=session,
        user=user if getattr(user, "pk", None) else None, event_type=event_type, ip_address=info.get("ip"),
        quantity=max(1, int(quantity or 1)), seconds=max(0, min(int(seconds or 0), MAX_PAGE_SECONDS)),
        event_timestamp=timezone.now(), **_variant_attrs(variant),
    )


def _server_product_events(request, info, sess, match, now):
    if not match:
        return
    try:
        from products.models import Product, ProductVariant
        if match.url_name == "Product_Details":
            p = Product.objects.filter(slug=match.kwargs.get("slug")).first()
            if p:
                v = None
                if match.kwargs.get("sku"):
                    v = ProductVariant.objects.filter(product=p, sku=match.kwargs["sku"]).first()
                product_event(ProductEvent.VIEW, p, v, info=info, session=sess)
        elif match.url_name == "MyCheckoutPage":
            from . import shares
            shares.bump(info, "checkouts", once_key="ck")
            items = request.session.get("checkout_items") or []
            ids = {int(i.get("product_id")) for i in items if str(i.get("product_id", "")).isdigit()}
            for p in Product.objects.filter(pk__in=ids):
                product_event(ProductEvent.CHECKOUT, p, info=info, session=sess)
    except Exception:
        log.exception("product analytics failed")


# ---------------------------------------------------------------------------
# Activity log (security) and order audit
# ---------------------------------------------------------------------------
CUSTOMER_EVENTS = {"login", "logout", "login_failed", "signup", "password_changed", "password_reset",
                   "password_reset_done", "account_blocked", "otp_failed", "email_changed"}


def _risk_flags(action, info, user):
    flags = []
    ip = info.get("ip")
    since = timezone.now() - timedelta(minutes=15)
    if ip and action in ("login_failed", "login") and \
            ActivityLog.objects.filter(action="login_failed", ip_address=ip, created_at__gte=since).count() >= 4:
        # this attempt makes 5+ failures from one IP within 15 minutes
        flags.append("many_failed_logins_from_ip")
    if user is not None and getattr(user, "pk", None) and action == "login":
        past = ActivityLog.objects.filter(user=user, action="login")
        if past.exists():
            if info.get("ua") and not past.filter(user_agent=info["ua"][:400]).exists():
                flags.append("new_device")
            loc = VisitorLocation.objects.filter(ip_address=ip).first() if ip else None
            if loc and loc.country_code and not past.filter(country_code=loc.country_code).exists() and \
                    past.exclude(country_code="").exists():
                flags.append("new_country")
    if info.get("forwarded") and info.get("raw_ip") and not iputil.is_public(info["raw_ip"]):
        flags.append("private_ip_behind_proxy")
    return flags


@safe
def record_activity(action, request=None, user=None, username="", details=None, info=None):
    """Write an ActivityLog row. Never raises (logging must not break the shop)."""
    try:
        info = info or info_or_none() or (build_info(request) if request is not None else None) or {}
        req = info.get("request") or request
        if user is None and req is not None and getattr(getattr(req, "user", None), "is_authenticated", False):
            user = req.user
        loc = location_for(info.get("ip"))
        return ActivityLog.objects.create(
            action=action[:40], user=user if getattr(user, "pk", None) else None,
            username=(username or getattr(user, "email", "") or "")[:254],
            ip_address=info.get("ip"), ip_masked=info.get("ip_masked", False),
            forwarded_for=info.get("forwarded", ""), visitor_id=info.get("visitor_id", ""),
            session_id=info.get("session_id", ""), accept_language=info.get("accept_language", ""),
            path=info.get("path") or "", method=info.get("method") or "",
            risk_flags=_risk_flags(action, info, user), details=details or {},
            **_device_kwargs(info), **_geo_kwargs(loc),
        )
    except Exception:
        log.exception("could not record activity %s", action)
        return None


def _order_flags(order, info, loc):
    flags = []
    s = AnalyticsSettings.get()
    ip = info.get("ip")
    if ip and OrderAudit.objects.filter(ip_address=ip, created_at__gte=timezone.now() - timedelta(hours=24)).count() >= 3:
        flags.append("several_orders_same_ip_24h")
    if loc and loc.country_code and s.home_country and loc.country_code != s.home_country:
        flags.append("ordered_from_abroad")
    user = order.user
    if user is not None and getattr(user, "date_joined", None) and \
            user.date_joined >= timezone.now() - timedelta(hours=1):
        flags.append("new_account")
    if info.get("is_bot"):
        flags.append("automated_client")
    return flags


def _order_source(info):
    """traffic_source / social_network of the visit the order was placed in (or the latest one)."""
    sess = info.get("session_obj")
    if sess is None and info.get("session_id"):
        sess = VisitorSession.objects.filter(session_id=info["session_id"]).first()
    if sess is None and info.get("visitor_id"):
        sess = VisitorSession.objects.filter(visitor_id=info["visitor_id"]).order_by("-started_at").first()
    if sess is None:
        return {}
    if sess.traffic_source == "direct" and sess.visitor_id:
        # A direct return visit: credit the latest non-direct visit of the last 30 days (last non-direct click)
        earlier = (VisitorSession.objects.filter(visitor_id=sess.visitor_id,
                                                 started_at__gte=timezone.now() - timedelta(days=30))
                   .exclude(traffic_source__in=["", "direct"]).order_by("-started_at").first())
        sess = earlier or sess
    return {"traffic_source": sess.traffic_source, "social_network": sess.social_network}


@safe
def record_order(order):
    """Called when an order is created (signal). Captures the evidence of who placed it."""
    try:
        info = info_or_none() or {}
        loc = location_for(info.get("ip"))
        addr = getattr(order, "shipping_address", None)
        from django.conf import settings

        from . import shares
        source = _order_source(info)
        share = shares.bump(info, "orders") if info else None
        if share is not None:
            type(share).objects.filter(pk=share.pk).update(revenue=F("revenue") + (order.total_amount or 0))
        OrderAudit.objects.update_or_create(order=order, defaults=dict(
            ip_address=info.get("ip"), ip_masked=info.get("ip_masked", False),
            forwarded_for=info.get("forwarded", ""), visitor_id=info.get("visitor_id", ""),
            session_id=info.get("session_id", ""), accept_language=info.get("accept_language", ""),
            payment_method=(order.payment_method or "")[:40], order_total=order.total_amount,
            shipping_city=(getattr(addr, "city", "") or "")[:100],
            terms_version=getattr(settings, "TERMS_VERSION", "")[:40],
            traffic_source=source.get("traffic_source", ""), social_network=source.get("social_network", ""),
            share_link=share,
            risk_flags=_order_flags(order, info, loc),
            details={"order_number": order.order_number, "has_request": bool(info)},
            **_device_kwargs(info), **_geo_kwargs(loc),
        ))
        record_activity("order_placed", user=order.user, info=info or None,
                        details={"order": order.order_number, "total": str(order.total_amount),
                                 "payment_method": order.payment_method})
    except Exception:
        log.exception("could not record order audit")
