"""Beacon endpoint used by static/analytics/sz-analytics.js (navigator.sendBeacon).

Only updates rows that belong to the sender's own visitor cookie, so one visitor can't change
another's data. Everything here is best-effort and always answers 204.
"""
import json

from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from . import tracking
from .models import PageView, ProductEvent

MAX_EVENTS = 20


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


@csrf_exempt          # sendBeacon can't send the CSRF token; nothing here is sensitive
@require_POST
@ratelimit(key="ip", rate="120/m", block=False)
def collect(request):
    if getattr(request, "limited", False) or len(request.body) > 8192:
        return HttpResponse(status=204)
    info = getattr(request, "analytics", None)
    if not info or info.get("new_visitor_cookie") or info.get("is_bot"):
        return HttpResponse(status=204)
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=204)
    events = payload.get("e") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        return HttpResponse(status=204)
    from products.models import Product, ProductVariant
    for ev in events[:MAX_EVENTS]:
        if not isinstance(ev, dict):
            continue
        kind = ev.get("t")
        if kind == "leave":
            pv = PageView.objects.filter(token=str(ev.get("pv", ""))[:32], visitor_id=info["visitor_id"]).first()
            if pv:
                secs = max(0, min(_int(ev.get("s")), tracking.MAX_PAGE_SECONDS))
                PageView.objects.filter(pk=pv.pk).update(
                    time_spent=max(pv.time_spent, secs), exited_at=timezone.now(),
                    page_title=(str(ev.get("title", "")) or pv.page_title)[:200])
            continue
        product = None
        if ev.get("p"):
            product = Product.objects.filter(pk=_int(ev.get("p"))).first()
        elif ev.get("slug"):
            product = Product.objects.filter(slug=str(ev["slug"])[:255]).first()
        if not product:
            continue
        variant = ProductVariant.objects.filter(pk=_int(ev.get("v")), product=product).first() if ev.get("v") else None
        if kind == "time":
            tracking.product_event(ProductEvent.TIME, product, variant, info=info, seconds=_int(ev.get("s")))
        elif kind == "variant" and variant:
            tracking.product_event(ProductEvent.VARIANT, product, variant, info=info)
        elif kind == "click":
            tracking.product_event(ProductEvent.CLICK, product, info=info)
    return HttpResponse(status=204)


@csrf_exempt          # sent with fetch(keepalive) while the share window opens; nothing sensitive
@require_POST
@ratelimit(key="ip", rate="30/m", block=False)
def share(request):
    """The share menu was used: {"t": token, "n": network, "p": product id, "u": page path}."""
    if getattr(request, "limited", False) or len(request.body) > 2048:
        return HttpResponse(status=204)
    from . import shares
    from .models import ShareLink
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=204)
    if not isinstance(data, dict) or not shares.valid_token(str(data.get("t", ""))):
        return HttpResponse(status=204)
    info = getattr(request, "analytics", None) or {}
    if info.get("is_bot"):
        return HttpResponse(status=204)
    network = str(data.get("n", "other"))[:12]
    if network not in shares.SHARE_NETWORKS:
        network = "other"
    product = None
    if str(data.get("p", "")).isdigit():
        from products.models import Product
        product = Product.objects.filter(pk=int(data["p"]), is_deleted=False).first()
    user = request.user if getattr(request.user, "is_authenticated", False) else None
    page = str(data.get("u", ""))[:500]
    if not page.startswith("/"):
        page = ""
    ShareLink.objects.get_or_create(token=data["t"], defaults={
        "network": network, "product": product, "page_url": page, "visitor_id": info.get("visitor_id", ""),
        "user": user})
    return HttpResponse(status=204)
