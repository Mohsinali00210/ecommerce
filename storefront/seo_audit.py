"""SEO dashboard (Marketing > SEO > Dashboard): one audit of the whole shop + a list of suggested fixes.

build() is heavy (it looks at every product), so the result is cached for CACHE_SECONDS; the dashboard has a
"Re-check now" button. Everything here only reads data.
"""
from collections import Counter
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from . import seo, seo_defaults
from .models import IndexingLog, LinkCheckRun, NotFoundLog, SearchConsoleReport, SeoSettings, StorePage

CACHE_KEY = "seo_audit:v1"
CACHE_SECONDS = 600
MAX_ITEMS = 20000           # per kind: enough for this shop, protects the server on a huge catalogue

# checks() messages that are worth fixing, grouped under one label each
WARN_LABELS = [
    ("Title is short", "Short titles"),
    ("characters; Google shows", "Titles too long for Google"),
    ("Description is short", "Short descriptions"),
    ("No focus keyword", "No focus keyword"),
    ("Focus keyword is not in the title", "Focus keyword missing from the title"),
]


def _queryset(kind):
    model = seo_defaults.model_for(kind)
    qs = model._default_manager.filter(is_deleted=False)
    if kind == "product":
        qs = seo.public_products().select_related("brand").prefetch_related("category")
    elif kind == "category":
        qs = seo.public_categories().select_related("parent")
    elif kind == "brand":
        qs = qs.filter(is_active=True)
    elif kind == "post":
        qs = seo.public_posts()
    return qs


def content_audit(s):
    """Per kind: how many pages Google may index, and which warnings they have."""
    kinds = {}
    for kind in seo_defaults.KINDS:
        qs = _queryset(kind)
        total = indexable = 0
        hidden = canonical_elsewhere = manual_title = manual_desc = 0
        warns = Counter()
        examples = {}
        for obj in qs[:MAX_ITEMS]:
            total += 1
            if obj.noindex:
                hidden += 1
                continue
            if obj.canonical_url:
                canonical_elsewhere += 1
                continue
            indexable += 1
            manual_title += bool((obj.meta_title or "").strip())
            manual_desc += bool((obj.meta_description or "").strip())
            for level, text in seo_defaults.checks(obj, s):
                if level != "warn":
                    continue
                for needle, label in WARN_LABELS:
                    if needle in text:
                        warns[label] += 1
                        examples.setdefault(label, (obj.pk, seo_defaults.name_of(obj)))
        kinds[kind] = {
            "label": seo_defaults.KIND_LABELS[kind], "total": total, "indexable": indexable, "hidden": hidden,
            "canonical_elsewhere": canonical_elsewhere, "manual_title": manual_title, "manual_desc": manual_desc,
            "warnings": [{"label": l, "count": c, "example": examples.get(l)} for l, c in warns.most_common()],
        }
    return kinds


def image_audit():
    from products.models import Category, ProductImage
    imgs = ProductImage.objects.filter(is_deleted=False, product__in=seo.public_products())
    return {
        "product_images": imgs.count(),
        "product_images_no_alt": imgs.filter(Q(alt_text="") | Q(alt_text__isnull=True)).count(),
        "products_without_image": seo.public_products().exclude(
            images__in=ProductImage.objects.filter(is_deleted=False)).count(),
        "categories_no_alt": seo.public_categories().exclude(image="").exclude(image__isnull=True)
                                .filter(image_alt="").count(),
        "posts_no_alt": seo.public_posts().filter(image_alt="").count(),
    }


def merchant_mismatches(limit=50):
    """Products where the Google Merchant feed would disagree with what a shopper is charged / can buy:
    * a promotion with a minimum quantity: the feed shows the sale price, but one item costs the full price
    * variants: the cheapest buyable variant costs something else than the feed price
    * stock: the feed says in stock but no variant can be bought (or the other way round)
    Google suspends listings for price / availability mismatches, so these are worth fixing."""
    from decimal import Decimal

    from products.models import ProductVariant
    from UserPanel.views import build_pricing, get_active_promotion, promo_for_qty
    now = timezone.now()
    out, checked = [], 0
    qs = seo.public_products().prefetch_related("images")
    for p in qs[:MAX_ITEMS]:
        if not seo.product_images(p, limit=1):
            continue                     # not in the feed (no picture)
        checked += 1
        feed_price, _ = seo.product_price(p)
        feed_stock = seo.in_stock(p)
        promo = get_active_promotion(p, now)
        problems = []
        one = build_pricing(p.price, promo_for_qty(promo, 1))
        if Decimal(one["final"]) != feed_price:
            problems.append(f"Feed price Rs {feed_price:,.0f}, but one item costs Rs {Decimal(one['final']):,.0f} "
                            f"(the promotion needs a minimum quantity).")
        variants = list(ProductVariant.objects.filter(product=p, is_active=True, is_deleted=False)
                        .values_list("price", "stock_quantity"))
        if variants:
            buyable = [Decimal(pr or 0) for pr, st in variants if (st or 0) > 0]
            if feed_stock and not buyable and not getattr(p, "available_for_preorder", False):
                problems.append("Feed says in stock, but every variant has 0 in stock.")
            if not feed_stock and buyable:
                problems.append("Feed says out of stock, but some variants can be bought.")
            # list prices: the feed uses the product price, the cart the variant price
            prices = buyable or [Decimal(pr or 0) for pr, _ in variants]
            base = Decimal(p.price or 0)
            if prices and base not in prices and not any(x == 0 for x in prices):
                problems.append(f"Product price Rs {base:,.0f} (used in the feed), but the variants cost "
                                f"Rs {min(prices):,.0f}–{max(prices):,.0f}.")
        if problems:
            out.append({"id": p.pk, "name": p.name, "url": seo.product_url(p), "problems": problems})
            if len(out) >= limit:
                break
    return {"checked": checked, "items": out}


def sitemap_audit():
    from .sitemaps import SITEMAPS
    sections = []
    for name, cls in SITEMAPS.items():
        try:
            n = len(list(cls().items()))
            sections.append({"name": name, "count": n, "url": f"{seo.site_url()}/sitemap-{name}.xml", "error": ""})
        except Exception as e:      # shown on the dashboard instead of breaking it
            sections.append({"name": name, "count": 0, "url": "", "error": str(e)[:200]})
    return sections


def indexing_audit():
    since = timezone.now() - timedelta(days=7)
    logs = IndexingLog.objects.filter(created_at__gte=since)
    by = {r["engine"]: r for r in logs.values("engine").annotate(n=Count("id"), failed=Count("id", filter=Q(ok=False)))}
    return {"week": by, "last": list(IndexingLog.objects.all()[:10])}


def link_audit():
    run = LinkCheckRun.objects.filter(status="done").first()
    return {
        "run": run, "broken": len(run.broken) if run else None,
        "age_days": (timezone.now() - run.finished_at).days if run and run.finished_at else None,
        "not_found": NotFoundLog.objects.filter(resolved=False).count(),
        "not_found_top": list(NotFoundLog.objects.filter(resolved=False).order_by("-hits")[:5]),
    }


def search_audit():
    """Search Console numbers + 'almost on page 1' pages (position 4-15 with real impressions)."""
    report = SearchConsoleReport.latest_ok()
    last = SearchConsoleReport.objects.first()
    if not report:
        return {"report": None, "last": last, "opportunities": [], "top_pages": [], "top_queries": []}
    opps = [r for r in report.pages if 4 <= r["position"] <= 15 and r["impressions"] >= 50]
    opps.sort(key=lambda r: -r["impressions"])
    low_ctr = [r for r in report.pages if r["impressions"] >= 200 and r["position"] <= 5 and r["ctr"] < 2]
    return {"report": report, "last": last, "opportunities": opps[:15], "low_ctr": low_ctr[:10],
            "top_pages": sorted(report.pages, key=lambda r: -r["clicks"])[:15],
            "top_queries": sorted(report.queries, key=lambda r: -r["clicks"])[:15]}


def suggestions(a, s):
    """The to-do list: most important first. (priority 1 = fix now, 2 = soon, 3 = when you have time)"""
    out = []

    def add(priority, text, url="", count=None):
        out.append({"priority": priority, "text": text, "url": url, "count": count})
    site = seo.site_url()
    if s.hide_from_search_engines:
        add(1, "The whole site is hidden from search engines. Untick 'Hide from search engines'.",
            reverse("storefront_seo"))
    if not site.startswith("https://") or "localhost" in site or "127.0.0.1" in site:
        add(1, "Set the public site address to https://shanzee.com.", reverse("storefront_seo"))
    if not s.google_site_verification:
        add(1, "Verify the shop in Google Search Console and paste the verification tag.", reverse("storefront_seo"))
    bad_sections = [x["name"] for x in a["sitemaps"] if x["error"]]
    if bad_sections:
        add(1, "Sitemap error in: " + ", ".join(bad_sections) + ". Check the error log.", reverse("storefront_seo"))
    if a["merchant"]["items"]:
        add(1, "Google Merchant feed disagrees with the shop (price / stock). Google can suspend these listings.",
            "#merchant", len(a["merchant"]["items"]))
    if a["links"]["broken"]:
        add(1, "Broken links found by the last link check.", reverse("storefront_seo_links"), a["links"]["broken"])
    if a["links"]["not_found"]:
        add(2, "Visitors opened addresses that don't exist (404). Redirect them to the right page.",
            reverse("storefront_seo_redirects"), a["links"]["not_found"])
    if a["links"]["run"] is None or (a["links"]["age_days"] or 0) > 14:
        add(2, "Run the broken link check (it runs weekly when Celery beat is on).", reverse("storefront_seo_links"))
    if a["images"]["products_without_image"]:
        add(2, "Products without a photo: Google Shopping skips them and they convert badly.",
            reverse("product_list"), a["images"]["products_without_image"])
    for kind, k in a["content"].items():
        for w in k["warnings"]:
            if w["label"] in ("No focus keyword", "Short descriptions") and kind in ("category", "brand"):
                add(2, f"{k['label']}: {w['label'].lower()}.", reverse("storefront_seo_bulk", args=[kind]), w["count"])
            elif w["label"] == "Titles too long for Google":
                add(3, f"{k['label']}: titles longer than Google shows.",
                    reverse("storefront_seo_bulk", args=[kind]), w["count"])
    if a["keywords"]["conflicts"]:
        add(2, "Several pages target the same focus keyword and compete with each other.",
            reverse("storefront_seo_keywords"), a["keywords"]["conflicts"])
    if a["keywords"]["dup_titles"]:
        add(2, "Pages share the same title. Give each one its own.", reverse("storefront_seo_keywords"),
            a["keywords"]["dup_titles"])
    if a["images"]["product_images_no_alt"]:
        add(3, "Product photos use the product name as alt text. Describe the photo (colour, view) for Google "
               "Images.", reverse("storefront_seo_bulk", args=["product"]), a["images"]["product_images_no_alt"])
    if a["images"]["categories_no_alt"]:
        add(3, "Category pictures without alt text.", reverse("storefront_seo_bulk", args=["category"]),
            a["images"]["categories_no_alt"])
    if not s.indexnow_enabled:
        add(3, "Turn on IndexNow so Bing picks up changes within minutes.", reverse("storefront_seo"))
    if not s.search_console_property:
        add(3, "Connect the Search Console API to see clicks and impressions per page here.",
            reverse("storefront_seo"))
    sc = a["search"]
    if sc["opportunities"]:
        add(2, "Pages almost on Google's first page (position 4-15): improve their title, description and "
               "content.", "#search", len(sc["opportunities"]))
    fails = sum(v["failed"] for v in a["indexing"]["week"].values())
    if fails:
        add(2, "Some instant-indexing requests failed this week (see the log).", "#indexing", fails)
    if not StorePage.objects.filter(is_published=True).exists():
        add(2, "Publish the About / Terms / Shipping / Returns pages.", reverse("storefront_pages"))
    out.sort(key=lambda x: x["priority"])
    return out


def build():
    from .seo_admin import keyword_report
    s = SeoSettings.get()
    kw = keyword_report()
    a = {
        "built_at": timezone.now(),
        "content": content_audit(s),
        "images": image_audit(),
        "keywords": {"conflicts": len(kw["conflicts"]), "dup_titles": len(kw["dup_titles"]),
                     "dup_descriptions": len(kw["dup_descriptions"])},
        "merchant": merchant_mismatches() if s.merchant_feed_enabled else {"checked": 0, "items": []},
        "sitemaps": sitemap_audit(),
        "links": link_audit(),
        "indexing": indexing_audit(),
        "search": search_audit(),
        "store_pages": StorePage.objects.filter(is_published=True, noindex=False).count(),
    }
    a["indexable_total"] = sum(k["indexable"] for k in a["content"].values()) + a["store_pages"]
    a["suggestions"] = suggestions(a, s)
    score_bad = sum({1: 12, 2: 5, 3: 2}[x["priority"]] for x in a["suggestions"])
    a["score"] = max(0, 100 - score_bad)
    return a


def get(refresh=False):
    a = None if refresh else cache.get(CACHE_KEY)
    if a is None:
        a = build()
        cache.set(CACHE_KEY, a, CACHE_SECONDS)
    return a
