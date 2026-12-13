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


@register.filter
def rich_text(value):
    """Admin-written plain text -> safe HTML (## headings, - lists, **bold**, [links](/category/...)).
    Plain text without any of that shows exactly like |linebreaks did."""
    from django.utils.safestring import mark_safe

    from storefront import pages
    return mark_safe(pages.render(value or ""))


def whatsapp_number(phone):
    """'+92 300 1234567' / '0300-1234567' -> '923001234567' (wa.me format); '' when not a usable number."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("03") and len(digits) == 11:
        digits = "92" + digits[1:]
    return digits if 10 <= len(digits) <= 15 else ""


@register.simple_tag
def whatsapp_url():
    """wa.me link for the shop phone in Marketing > SEO > Business details ('' when none is set)."""
    from storefront.models import SeoSettings
    n = whatsapp_number(SeoSettings.get().phone)
    return f"https://wa.me/{n}" if n else ""


@register.inclusion_tag("storefront/breadcrumbs.html", takes_context=True)
def breadcrumbs(context, css=""):
    """Visible breadcrumb trail; the same list as the BreadcrumbList schema in the page head."""
    from storefront.seo import breadcrumb_items
    try:
        items = breadcrumb_items(context)
    except Exception:
        items = []
    return {"items": items, "css": css}


@register.inclusion_tag("storefront/turnstile.html", takes_context=True)
def turnstile(context, form_key, endpoint=""):
    """Spam protection inside a form: hidden trap field + Cloudflare Turnstile widget when switched on.
    `endpoint`: URL the form sends with fetch()/AJAX - its token goes in the X-Turnstile-Token header."""
    from adminpanel import spam
    from adminpanel.models import StoreSettings
    s = StoreSettings.get()
    on = s.turnstile_on_for(form_key)
    first = False
    if on:
        request = context.get("request")
        holder = request if request is not None else context
        first = not getattr(holder, "_sz_turnstile_loaded", False)
        try:
            setattr(holder, "_sz_turnstile_loaded", True)
        except Exception:
            first = True
    return {"on": on, "first": first, "site_key": s.turnstile_site_key, "form_key": form_key,
            "endpoint": endpoint, "form_time": spam.form_time_token()}


def _short_count(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 10_000:
        return f"{n // 1000}k"
    if n >= 1000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    return str(n)


@register.simple_tag
def sold_text(product):
    """'1.2k sold' when Store settings allow it, else ''. Product.sold is recalculated from
    confirmed orders (products/sold.py)."""
    from adminpanel.models import StoreSettings
    try:
        s = StoreSettings.get()
        n = int(getattr(product, "sold", 0) or 0)
    except Exception:
        return ""
    if not s.show_sold_count or n <= 0 or n < max(1, s.sold_count_min):
        return ""
    return f"{_short_count(n)} sold"


@register.inclusion_tag("storefront/cookie_banner.html", takes_context=True)
def cookie_banner(context):
    from storefront import consent
    request = context.get("request")
    s = consent.banner_settings()
    return {"on": s["enabled"], "mode": s["mode"], "text": s["text"], "choice": consent.choice(request),
            "cookie": consent.COOKIE, "max_age": consent.MAX_AGE}


@register.inclusion_tag("storefront/share_buttons.html", takes_context=True)
def share_buttons(context, product=None, title=""):
    """Share menu (WhatsApp, Facebook, Instagram/TikTok via the phone's share sheet, copy link...).
    Every shared link carries ?sh=<id> so visits, carts and orders from it are counted."""
    from storefront import seo
    request = context.get("request")
    url = ""
    if product is not None:
        try:
            url = seo.product_url(product)
        except Exception:
            url = ""
    if not url and request is not None:
        url = seo.absolute(request.path)
    image = ""
    if product is not None:
        try:
            imgs = seo.product_images(product, limit=1)
            image = imgs[0] if imgs else ""
        except Exception:
            image = ""
    return {"url": url, "title": title or (getattr(product, "name", "") if product is not None else ""),
            "product_id": getattr(product, "pk", "") if product is not None else "", "image": image}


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
        from storefront import consent as _consent
        if capi and _consent.allowed(request, "marketing"):  # server PageView, same id as the browser's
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
        from storefront import consent
        return {"on": True, "pixel": pixel, "ga4": ga4, "pixel_id": s.meta_pixel_id, "events": events,
                "advanced": {k: v for k, v in adv.items() if v}, "page_event_id": page_id,
                "marketing_ok": consent.allowed(request, "marketing")}
    except Exception:
        from accounts.error_logging import log_error
        log_error(request, message="Meta Pixel tag failed", severity="WARNING")
        return out


@register.simple_tag
def store_pages_links():
    """[(title, url)] of published store pages for the footer (cached)."""
    try:
        from storefront.models import StorePage
        return StorePage.footer_pages()
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Optimised images (products.images): WebP copies, srcset, width/height, lazy loading
# ---------------------------------------------------------------------------
def _image_name(field):
    return getattr(field, "name", "") or ""


@register.simple_tag
def img_src(field, width=800):
    """URL of the WebP copy for this width (the original until the copies exist). Empty for no image."""
    if not _image_name(field):
        return ""
    from products import images
    return images.url_for(field, int(width))


@register.simple_tag
def img_attrs(field, sizes="100vw", loading="lazy", priority=False, srcset=True):
    """srcset / sizes / width / height / loading / decoding attributes for an <img>.
    Use with img_src:  <img src="{% img_src f 800 %}" {% img_attrs f sizes="(max-width:576px) 50vw, 25vw" %} alt="...">
    priority=True for the main (LCP) image: fetchpriority="high" and no lazy loading."""
    from django.utils.html import format_html, format_html_join

    from products import images
    name = _image_name(field)
    attrs = []
    data = images.info(name) if name else {}
    if srcset and data.get("widths"):
        attrs += [("srcset", images.srcset(field)), ("sizes", sizes)]
    if data.get("w") and data.get("h"):
        attrs += [("width", data["w"]), ("height", data["h"])]      # reserves the space: no layout shift
    if priority:
        attrs.append(("fetchpriority", "high"))
    elif loading:
        attrs.append(("loading", loading))
    attrs.append(("decoding", "async"))
    return format_html_join(" ", '{}="{}"', attrs) if attrs else format_html("")
