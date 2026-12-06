from decimal import Decimal

from django import template

from adminpanel import shipping

from storefront.models import HomeFeature
from storefront.seo import page_meta

register = template.Library()


@register.inclusion_tag("storefront/seo_head.html", takes_context=True)
def seo_head(context):
    """All SEO tags for the page: title, description, canonical, robots, OG, Twitter, JSON-LD."""
    try:
        meta = page_meta(context)
    except Exception:  # SEO must never break a page
        from accounts.error_logging import log_error
        log_error(context.get("request"), message="SEO tags could not be built")
        meta = {"title": "Shan Zee", "description": "", "canonical": "", "robots": "index, follow", "ld": ""}
    return {"meta": meta}


@register.inclusion_tag("storefront/home_features.html")
def home_features():
    rules = shipping.rules()
    threshold = rules["free_threshold"]
    label = f"{threshold:,.0f}" if threshold else ""
    items = []
    for f in HomeFeature.active():
        items.append({"icon": f.icon if f.icon.startswith("bi-") else f"bi-{f.icon}", "title": f.title,
                      "subtitle": f.subtitle.replace("{threshold}", label), "link": f.link_url})
    return {"features": items}


@register.inclusion_tag("storefront/shipping_note.html", takes_context=True)
def shipping_note(context, product, price, price_element_id=""):
    """Shipping line for the product page and quick view (free item, free-shipping threshold,
    weight-based charge by zone, or the flat charge).
    `price_element_id`: element whose text changes when a variant is picked."""
    try:
        price = Decimal(str(price or 0))
    except Exception:
        price = Decimal("0")
    destination = None
    request = context.get("request")
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        try:
            from accounts.models import Address
            destination = (Address.objects.filter(user=user, is_default=True).first()
                           or Address.objects.filter(user=user).first())
        except Exception:
            destination = None
    try:
        note = shipping.product_note(product, price, destination)
    except Exception:  # shipping info must never break the product page
        note = {"kind": "paid"}
    item_charge = note.get("flat")
    if item_charge is None:
        item_charge = (product.shipping_charges or Decimal("0")) + (product.additional_shipping_charges or Decimal("0"))
    return {"note": note, "product": product, "item_charge": item_charge, "price_el": price_element_id,
            "threshold": note.get("threshold"), "weight": note.get("weight"),
            "uid": f"shipz{product.pk}{price_element_id}"}


@register.inclusion_tag("storefront/meta_pixel.html", takes_context=True)
def meta_pixel(context):
    """Meta Pixel base code + this page's events (with the same event ids sent by the Conversions API)."""
    request = context.get("request")
    out = {"on": False}
    if request is None:
        return out
    try:
        from storefront import meta
        s = meta.settings_obj()
        pixel, capi, ga4 = meta.pixel_on(s), meta.capi_on(s), meta.ga4_on(s)
        if not (pixel or capi or ga4) or not meta._tracking_allowed(request):
            return out
        if (getattr(request, "path", "") or "").startswith(("/Adminpanel/", "/admin/")):
            return out
        match = getattr(request, "resolver_match", None)
        name = getattr(match, "url_name", "") or ""
        events = []
        show = pixel or ga4
        mode = "now" if show else None
        page_id = "pv-" + ((getattr(request, "analytics", None) or {}).get("pv_token") or meta.uuid.uuid4().hex)
        if capi:  # PageView from the server too, same id as the browser's -> deduplicated
            meta._send_later(meta.build_event("PageView", request, {}, event_id=page_id))
        product = context.get("product")
        if name == "Product_Details" and product is not None:
            pricing = context.get("pricing") or {}
            ev = meta.track("ViewContent", request, meta.product_data(product, context.get("selected_variant"),
                                                                       pricing.get("final")), browser=mode)
            if ev and show:
                events.append(ev)
        elif name == "MyCheckoutPage":
            items = context.get("items") or {}
            cart_items = items.get("cart_items") or []
            if cart_items:
                contents = [{"id": str(i.product.sku or i.product_id), "quantity": i.quantity,
                             "item_price": float(getattr(i, "unit_final", 0) or 0)} for i in cart_items]
                ev = meta.track("InitiateCheckout", request, {
                    "currency": "PKR", "value": float(items.get("final_total") or 0), "content_type": "product",
                    "content_ids": [c["id"] for c in contents], "contents": contents,
                    "num_items": sum(c["quantity"] for c in contents)}, browser=mode)
                if ev and show:
                    events.append(ev)
        if not show:
            return out
        events = meta.pop_pending(request) + events
        adv = {}
        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False):
            adv = {"em": meta._h(user.email), "external_id": meta._h(str(user.pk))}
        return {"on": True, "pixel": pixel, "ga4": ga4, "pixel_id": s.meta_pixel_id, "events": events,
                "advanced": {k: v for k, v in adv.items() if v}, "page_event_id": page_id}
    except Exception:
        from accounts.error_logging import log_error
        log_error(request, message="Meta Pixel tag failed", severity="WARNING")
        return out
