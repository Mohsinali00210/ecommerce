"""Public SEO endpoints: robots.txt, IndexNow key file, Google Merchant Center feed."""
from decimal import Decimal
from xml.sax.saxutils import escape

from django.http import Http404, HttpResponse
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_GET

from . import seo
from .models import SeoSettings

ROBOTS_DISALLOW = [
    # admin, accounts, APIs and back-office
    "/Adminpanel/", "/admin/", "/accounts/", "/api/", "/chat/", "/couriers/", "/payments/", "/a/", "/meta/",
    # customer-only pages
    "/order/view/", "/MyCart/", "/CheckoutPage/", "/Orders/", "/orderdetail/", "/Wishlist/", "/wish-to-buy/",
    "/user-profile/", "/edit-profile/", "/change-password/", "/user-wallet/", "/user-address/", "/address-",
    "/notifications/", "/all-notifications/", "/mark-", "/contact/history/", "/contact/ticket/", "/wallet/",
    "/transactions/", "/header-counts/", "/review/submit/", "/question/submit/",
    # old duplicate shop pages (/web, /webProduct/1/) and pop-up fragments
    "/web", "/product/*/quick-view/",
    # internal search results and sort / price / option filter combinations (endless duplicates)
    "/*?q=", "/*&q=", "/*?*sort=", "/*?*min_price=", "/*?*max_price=", "/*?*opt_",
]
# Data the pages load with JavaScript: Google must fetch it to see the header menu as visitors do.
ROBOTS_ALLOW = ["/webget_cat/", "/api/topbar/"]
# Never blocked: /static/ and /media/ (Google needs CSS, JS and images to render the pages).


@require_GET
def robots_txt(request):
    s = SeoSettings.get()
    lines = ["User-agent: *"]
    if s.hide_from_search_engines:
        lines.append("Disallow: /")
    else:
        lines += [f"Allow: {p}" for p in ROBOTS_ALLOW]
        lines += [f"Disallow: {p}" for p in ROBOTS_DISALLOW]
        lines.append("Allow: /")
    if s.robots_extra.strip():
        lines += ["", s.robots_extra.strip()]
    lines += ["", f"Sitemap: {seo.site_url()}/sitemap.xml", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def _cached_xml(key, build):
    """XML built once per sitemap version (storefront.sitemaps.bust() makes the next request rebuild it)."""
    from django.core.cache import cache

    from . import sitemaps
    full_key = f"sitemap:{sitemaps.version()}:{key}"
    xml = cache.get(full_key)
    if xml is None:
        xml = build()
        if xml is not None:
            cache.set(full_key, xml, sitemaps.CACHE_SECONDS)
    return xml


@require_GET
def sitemap_index(request):
    """Sitemap index that always lists SITE_URL links (Django's own uses the request host).
    Every section is split into files of 5,000 addresses (?p=2, ?p=3...) as the catalogue grows."""
    from django.urls import reverse

    from .sitemaps import SITEMAPS

    def build():
        parts = []
        for section, cls in SITEMAPS.items():
            sm = cls()
            loc = seo.site_url() + reverse("storefront_sitemap_section", kwargs={"section": section})
            pages = max(sm.paginator.num_pages, 1)
            for page in range(1, pages + 1):
                url = loc if page == 1 else f"{loc}?p={page}"
                parts.append(f"<sitemap><loc>{escape(url)}</loc></sitemap>")
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(parts)
                + "</sitemapindex>")
    resp = HttpResponse(_cached_xml("index", build), content_type="application/xml; charset=utf-8")
    resp["X-Robots-Tag"] = "noindex, noodp, noarchive"    # the file itself is not a search result
    return resp


@require_GET
def sitemap_section(request, section):
    """One sitemap file (pages, products with their photos, categories, brands, blog)."""
    from django.contrib.sitemaps import views as sitemap_views

    from .sitemaps import SITEMAPS
    if section not in SITEMAPS:
        raise Http404
    page = request.GET.get("p", "1")
    if not page.isdigit():
        raise Http404

    def build():
        resp = sitemap_views.sitemap(request, sitemaps=SITEMAPS, section=section,
                                     template_name="storefront/sitemap.xml")
        resp.render()
        return resp.content.decode("utf-8") if resp.status_code == 200 else None
    xml = _cached_xml(f"{section}:{page}", build)
    if xml is None:
        raise Http404
    resp = HttpResponse(xml, content_type="application/xml; charset=utf-8")
    resp["X-Robots-Tag"] = "noindex, noodp, noarchive"
    return resp


@require_GET
def indexnow_key(request, key):
    s = SeoSettings.get()
    if not s.indexnow_key or key != s.indexnow_key:
        raise Http404
    return HttpResponse(s.indexnow_key, content_type="text/plain; charset=utf-8")


def _money(v):
    return f"{Decimal(v):.2f} PKR"


def _tag(name, value):
    return f"<{name}>{escape(str(value))}</{name}>" if value not in (None, "") else ""


@require_GET
@cache_page(60 * 30)
def google_merchant_feed(request):
    """RSS 2.0 product feed for Google Merchant Center (free listings + Shopping ads)."""
    s = SeoSettings.get()
    if not s.merchant_feed_enabled:
        raise Http404
    from adminpanel import shipping
    items = []
    qs = seo.public_products().select_related("brand").prefetch_related("images", "category")
    for p in qs.iterator(chunk_size=200):
        images = seo.product_images(p, limit=11)
        if not images:
            continue  # Google rejects items without an image
        final, was = seo.product_price(p)
        link = seo.product_url(p)
        cats = [c for c in p.category.all() if not c.is_deleted]
        ship = shipping.product_shipping_price(p, final)  # weight tariff (highest zone) or flat, capped
        availability = "preorder" if getattr(p, "available_for_preorder", False) else (
            "in_stock" if seo.in_stock(p) else "out_of_stock")
        brand = getattr(p.brand, "name", "") or s.merchant_default_brand or s.site_name
        parts = [
            _tag("g:id", p.sku or p.pk), _tag("g:title", (p.name or "")[:150]),
            _tag("g:description", seo.clean_text(p.description or p.brief_description or p.name, 5000)),
            _tag("g:link", link), _tag("g:image_link", images[0]),
            *[_tag("g:additional_image_link", u) for u in images[1:11]],
            _tag("g:availability", availability), _tag("g:condition", "new"),
            _tag("g:price", _money(was if was else final)),
            _tag("g:sale_price", _money(final) if was else ""),
            _tag("g:brand", brand), _tag("g:identifier_exists", "no"), _tag("g:mpn", p.sku),
            _tag("g:product_type", " > ".join(c.name for c in cats[:3])),
            _tag("g:google_product_category", s.merchant_google_category),
            f"<g:shipping>{_tag('g:country', s.country or 'PK')}{_tag('g:price', _money(ship))}</g:shipping>",
        ]
        if p.weight and p.weight > 0:
            parts.append(_tag("g:shipping_weight", f"{p.weight} kg"))
        items.append("<item>" + "".join(x for x in parts if x) + "</item>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>'
           f"{_tag('title', s.site_name)}{_tag('link', seo.site_url() + '/')}"
           f"{_tag('description', s.default_description)}" + "".join(items) + "</channel></rss>")
    resp = HttpResponse(xml, content_type="application/xml; charset=utf-8")
    resp["X-Robots-Tag"] = "noindex, noodp, noarchive"
    return resp


def meta_pending_events(request):
    """Browser Pixel events queued by the server (AJAX add to cart), same ids as the Conversions API."""
    from django.http import JsonResponse

    from . import meta
    resp = JsonResponse({"events": meta.pop_pending(request) if meta.browser_on() else []})
    resp["Cache-Control"] = "no-store"
    return resp


def privacy_policy(request):
    """Privacy policy built from the live settings, so it always matches what the shop really does."""
    from django.conf import settings as dj
    from django.shortcuts import render

    from analytics.models import AnalyticsSettings
    from payments.models import PaymentGateway

    from . import meta
    s = SeoSettings.get()
    a = AnalyticsSettings.get()
    gateways = [g.name for g in PaymentGateway.objects.filter(is_active=True) if g.configured and g.code != "test"]
    return render(request, "storefront/privacy.html", {
        "s": s, "a": a, "gateways": gateways,
        "meta_on": meta.pixel_on(s) or meta.capi_on(s), "meta_capi": meta.capi_on(s),
        "google_on": bool(s.merchant_feed_enabled or s.merchant_api_enabled or s.google_analytics_id),
        "analytics_ga": bool(s.google_analytics_id),
        "version": getattr(dj, "TERMS_VERSION", ""),
        "consent_on": s.cookie_banner_enabled, "consent_mode": s.cookie_consent_mode,
    })


def store_page(request, slug):
    """About, Terms & Conditions, Shipping policy, Return policy and other pages from Admin > Store pages."""
    from django.shortcuts import get_object_or_404, render

    from . import pages
    from .models import StorePage
    page = get_object_or_404(StorePage, slug=slug, is_published=True)
    # One address per page: /pages/about-us/ -> /about-us/
    if page.get_absolute_url() != request.path:
        from django.shortcuts import redirect
        return redirect(page.get_absolute_url(), permanent=True)
    others = [(t, u) for t, u in StorePage.footer_pages() if u != request.path]
    return render(request, "storefront/page.html", {
        "page": page, "page_html": pages.render(pages.fill(page.body)),
        "page_description": pages.fill(page.meta_description), "other_pages": others,
    })


NOT_FOUND_CATEGORIES_KEY = "seo_404_categories_v1"


def not_found_page(request):
    """Shop-styled 404 (search box + main categories) for storefront visitors. Returns None when the plain
    error page should be used instead (bot probes for .php / wp-admin, or anything going wrong here)."""
    from django.core.cache import cache
    from django.template.loader import render_to_string

    from .redirects import JUNK
    if JUNK.search(request.path):
        return None
    try:
        cats = cache.get(NOT_FOUND_CATEGORIES_KEY)
        if cats is None:
            cats = [(c.name, c.get_absolute_url())
                    for c in seo.public_categories().filter(parent__isnull=True).exclude(slug="").order_by("name")[:12]]
            cache.set(NOT_FOUND_CATEGORIES_KEY, cats, 600)
        html = render_to_string("storefront/404.html", {
            "seo_noindex": True, "title": "Page not found", "nf_categories": cats,
            "reference": getattr(request, "request_id", "")}, request=request)
    except Exception:
        import logging
        logging.getLogger("storefront").exception("404 page failed for %s", request.path)
        return None
    return HttpResponse(html, status=404)
