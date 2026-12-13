"""Builds the <head> SEO data for every storefront page.

`page_meta(context)` looks at the page being rendered (URL name + the objects the
view put in the template context) and returns title, description, canonical URL,
robots, Open Graph / Twitter values and JSON-LD structured data.
No view has to change: products, blog posts, categories and the home page are
recognised automatically, everything else gets sensible defaults.
"""
import json
from decimal import Decimal

from django.conf import settings
from django.urls import NoReverseMatch, reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator

from .models import SeoSettings

# Pages that must never appear in search results.
PRIVATE_URL_NAMES = {
    "MyCheckoutPage", "MyCart", "Orders", "order-detail", "Wishlist", "user-profile", "edit-profile",
    "change-password", "user-wallet", "user-address", "ContactHistory", "TicketDetail", "notifications",
    "all-notifications", "user-withdraw", "wish-to-buy", "user-transactions", "checkout-shipping-quote",
}
# Query parameters that only track a visit (shared links, ads) - they don't change the page.
TRACKING_PARAMS = {"sh", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid",
                   "gbraid", "wbraid", "ttclid", "msclkid", "igshid", "ref"}


def content_params(query):
    """The query keys that change what the page shows (filters, search, sort...)."""
    return [k for k in query.keys() if k not in TRACKING_PARAMS]


def page_number(context, request):
    """Current listing page (2, 3...) - 1 for the first page or a page that isn't a listing."""
    n = None
    for key in ("page_obj", "products", "posts"):      # the Page object the listing views pass
        obj = context.get(key)
        if hasattr(obj, "paginator") and hasattr(obj, "number"):
            n = obj.number                               # a ?page=999 shows the last page: use its number
            break
    if n is None:
        try:
            n = int((getattr(request, "GET", {}) or {}).get("page", 1))
        except (TypeError, ValueError):
            n = 1
    return n if isinstance(n, int) and n > 1 else 1


def with_page(url, page):
    """Paginated listings point their canonical at themselves (/category/lawn/?page=2), never at page 1."""
    return f"{url}?page={page}" if page > 1 else url


PRIVATE_PREFIXES = ("/meta/", "/Adminpanel/", "/admin/", "/accounts/", "/order/view/", "/payments/", "/couriers/",
                    "/api/", "/chat/")


def site_url():
    """Public address of the shop: SEO settings > Public site address, else SITE_URL."""
    try:
        addr = SeoSettings.get().site_address
    except Exception:  # table not migrated yet
        addr = ""
    return (addr or getattr(settings, "SITE_URL", "") or "").rstrip("/")


def absolute(url):
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("//"):
        return "https:" + url
    return site_url() + (url if url.startswith("/") else "/" + url)


def media_url(field):
    try:
        return absolute(field.url) if field else ""
    except ValueError:
        return ""


def clean_text(value, length=160):
    text = " ".join(strip_tags(value or "").split())
    return Truncator(text).chars(length, truncate="…")


# ---------------------------------------------------------------------------
# Public catalogue queries (also used by the sitemap, feed and IndexNow)
# ---------------------------------------------------------------------------
def plain_text(text):
    """Admin text with ## / - / **bold** / [label](url) marks -> plain words (for descriptions)."""
    import re
    text = re.sub(r"\[([^\]]{1,120})\]\([^)\s]{0,300}\)", r"\1", text or "")
    text = re.sub(r"^\s*(#{2,3}|[-*]|\d{1,2}[.)])\s+", "", text, flags=re.M)
    return text.replace("**", "")


def public_products():
    from products.models import Product
    return (Product.objects.filter(is_deleted=False, is_active=True, status__in=["active", "featured"],
                                   visible_individually=True)
            .exclude(slug=""))


def public_categories():
    from products.models import Category
    return Category.objects.filter(is_deleted=False, is_active=True)


def public_posts():
    from UserPanel.models import BlogPost
    return BlogPost.objects.filter(status="published", is_deleted=False).exclude(slug="")


def product_url(product):
    return absolute(reverse("home:Product_Details", args=[product.slug]))


def category_url(category):
    return absolute(category.get_absolute_url())          # /category/<slug>/


def brand_url(brand):
    return absolute(brand.get_absolute_url())             # /brand/<slug>/


def post_url(post):
    return absolute(reverse("home:blog-detail", args=[post.slug]))


def product_price(product):
    """Price after any running promotion (same rules as the product page)."""
    try:
        from django.utils import timezone

        from UserPanel.views import build_pricing, get_active_promotion
        promo = get_active_promotion(product, timezone.now())
        p = build_pricing(product.price, promo)
        return Decimal(p["final"]), (Decimal(p["was"]) if p.get("was") else None)
    except Exception:  # pricing helpers changed: fall back to the list price
        return Decimal(product.price or 0), None


def product_images(product, limit=10):
    imgs = []
    try:
        for im in product.images.all():
            if getattr(im, "is_deleted", False):
                continue
            u = media_url(im.image)
            if u:
                imgs.append(u)
            if len(imgs) >= limit:
                break
    except Exception:
        pass
    return imgs


def in_stock(product):
    if getattr(product, "available_for_preorder", False):
        return True
    return product.stock_status != "out_of_stock" and (product.stock_quantity or 0) > 0


# ---------------------------------------------------------------------------
# JSON-LD builders
# ---------------------------------------------------------------------------
def organization_ld(seo):
    org = {"@type": "OnlineStore", "@id": site_url() + "/#organization", "name": seo.site_name,
           "url": site_url() + "/"}
    if seo.logo:
        org["logo"] = media_url(seo.logo)
    if seo.phone or seo.email:
        cp = {"@type": "ContactPoint", "contactType": "customer support"}
        if seo.phone:
            cp["telephone"] = seo.phone
        if seo.email:
            cp["email"] = seo.email
        org["contactPoint"] = cp
    if seo.street_address or seo.city:
        org["address"] = {k: v for k, v in {
            "@type": "PostalAddress", "streetAddress": seo.street_address, "addressLocality": seo.city,
            "addressRegion": seo.region, "postalCode": seo.postal_code, "addressCountry": seo.country,
        }.items() if v}
    if seo.social_list():
        org["sameAs"] = seo.social_list()
    return org


def website_ld(seo):
    return {
        "@type": "WebSite", "@id": site_url() + "/#website", "name": seo.site_name, "url": site_url() + "/",
        "publisher": {"@id": site_url() + "/#organization"},
        "potentialAction": {
            "@type": "SearchAction",
            "target": {"@type": "EntryPoint",
                       "urlTemplate": absolute(reverse("home:search-products")) + "?q={search_term_string}"},
            "query-input": "required name=search_term_string",
        },
    }


def breadcrumb_ld(items):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": url}
        for i, (name, url) in enumerate(items, 1)]}


# ---------------------------------------------------------------------------
# Breadcrumbs: ONE list feeds both the visible trail ({% breadcrumbs %}) and the BreadcrumbList schema,
# so Google always sees the same path the visitor sees.
# ---------------------------------------------------------------------------
STATIC_CRUMBS = {"best-deals": "Best Deals", "blog": "Blog", "Contact": "Contact Us",
                 "track-order": "Track Your Order", "storefront_privacy": "Privacy Policy"}


def category_trail(cat, limit=5):
    """[(name, path)] from the top parent down to `cat` (hidden / deleted parents are skipped)."""
    chain, seen = [], set()
    while cat is not None and cat.pk not in seen and len(chain) < limit:
        seen.add(cat.pk)
        if cat.is_active and not cat.is_deleted:
            chain.append((cat.name, cat.get_absolute_url()))
        cat = cat.parent if cat.parent_id else None
    return list(reversed(chain))


def primary_category(product):
    """The category used for the product's breadcrumb and "More from ..." link: the deepest visible one."""
    cats = [c for c in product.category.all() if c.is_active and not c.is_deleted]
    if not cats:
        return None
    return max(cats, key=lambda c: (len(category_trail(c)), -c.pk))


def breadcrumb_items(context):
    """[(name, path)] for the page being rendered; the last item is the page itself. [] on the home page
    and private pages. Cached on the request, because the head and the body both ask."""
    request = context.get("request")
    cached = getattr(request, "_sz_crumbs", None)
    if cached is not None:
        return cached
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    path = getattr(request, "path", "/") or "/"
    home = ("Home", reverse("home:home"))
    items = []
    product, post = context.get("product"), context.get("post")
    if name == "Product_Details" and product is not None:
        cat = primary_category(product)
        items = [home] + (category_trail(cat) if cat else []) + [(product.name, reverse("home:Product_Details", args=[product.slug]))]
    elif name == "blog-detail" and post is not None:
        items = [home, ("Blog", reverse("home:blog")), (post.title, reverse("home:blog-detail", args=[post.slug]))]
    elif name in ("category-products", "brand-products", "search-products"):
        obj = context.get("page_category") or context.get("page_brand")
        if obj is not None and name == "brand-products":
            items = [home, (obj.name, obj.get_absolute_url())]
        elif obj is not None and hasattr(obj, "parent_id"):
            items = [home] + category_trail(obj)
        elif name == "search-products":
            items = [home, ("Shop", reverse("home:search-products"))]
    elif name.startswith("storefront_page") and context.get("page") is not None:
        page = context["page"]
        items = [home, (page.title, page.get_absolute_url())]
    elif name in STATIC_CRUMBS:
        items = [home, (STATIC_CRUMBS[name], path)]
    if request is not None:
        request._sz_crumbs = items
    return items


def _offer(product, seo, price, url, available, list_price=None):
    """One schema.org Offer: the same price, stock, shipping and returns the page shows."""
    from datetime import timedelta

    from django.utils import timezone

    from adminpanel import shipping
    offer = {
        "@type": "Offer", "url": url, "priceCurrency": "PKR", "price": f"{price:.2f}",
        "availability": "https://schema.org/" + ("InStock" if available else "OutOfStock"),
        "itemCondition": "https://schema.org/NewCondition",
        "seller": {"@id": site_url() + "/#organization"},
    }
    if getattr(product, "available_for_preorder", False):
        offer["availability"] = "https://schema.org/PreOrder"
    ship_cost = shipping.product_shipping_price(product, price)  # same price as the Merchant feed
    offer["shippingDetails"] = {
        "@type": "OfferShippingDetails",
        "shippingRate": {"@type": "MonetaryAmount", "value": f"{ship_cost:.2f}", "currency": "PKR"},
        "shippingDestination": {"@type": "DefinedRegion", "addressCountry": seo.country or "PK"},
        "deliveryTime": {
            "@type": "ShippingDeliveryTime",
            "handlingTime": {"@type": "QuantitativeValue", "minValue": 0,
                             "maxValue": max(int(product.handling_time or 1), 0), "unitCode": "DAY"},
            "transitTime": {"@type": "QuantitativeValue", "minValue": 1, "maxValue": 5, "unitCode": "DAY"},
        },
    }
    if seo.return_days:
        offer["hasMerchantReturnPolicy"] = {
            "@type": "MerchantReturnPolicy", "applicableCountry": seo.country or "PK",
            "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow",
            "merchantReturnDays": seo.return_days, "returnMethod": "https://schema.org/ReturnByMail",
            "returnFees": "https://schema.org/FreeReturn",
        }
    offer["priceValidUntil"] = (timezone.localdate() + timedelta(days=365)).isoformat()
    if list_price and Decimal(list_price) > Decimal(price):
        # sale: show the original price as the strikethrough price in Google
        offer["priceSpecification"] = [
            {"@type": "UnitPriceSpecification", "price": f"{price:.2f}", "priceCurrency": "PKR"},
            {"@type": "UnitPriceSpecification", "price": f"{Decimal(list_price):.2f}", "priceCurrency": "PKR",
             "priceType": "https://schema.org/StrikethroughPrice"}]
    return offer


# Variant option name -> schema.org property Google understands for product variants.
VARIANT_PROPERTIES = (("colo", "color"), ("size", "size"), ("material", "material"), ("fabric", "material"),
                      ("pattern", "pattern"), ("print", "pattern"))


def _variant_property(option_name):
    low = (option_name or "").lower()
    for needle, prop in VARIANT_PROPERTIES:
        if needle in low:
            return prop
    return ""


def variant_offers(product):
    """[(variant, final price, list price or None, {option name: value})] for the variants a customer can pick
    (the same prices as the product page: build_pricing + the running promotion)."""
    from django.utils import timezone

    from UserPanel.views import build_pricing, get_active_promotion
    variants = [v for v in product.variants.all() if v.is_active and not v.is_deleted]
    if len(variants) < 2:
        return []
    options = [o for o in product.variant_options.all() if o.is_active and not o.is_deleted]
    promo = get_active_promotion(product, timezone.now())
    out = []
    for v in sorted(variants, key=lambda x: x.pk):
        p = build_pricing(v.price, promo)
        attrs = {}
        for part in [x.strip() for x in (v.name or "").split("/") if x.strip()]:
            for o in options:
                if part in o.get_options_list() and o.option_name not in attrs:
                    attrs[o.option_name] = part
                    break
        out.append((v, Decimal(p["final"]), Decimal(p["was"]) if p.get("was") else None, attrs))
    return out


def _variant_image(variant, fallback):
    img = variant.image or next(iter(variant.images.all()), None)
    url = media_url(img.image) if img is not None and getattr(img, "image", None) else ""
    return url or fallback


def product_ld(product, seo, price, url, images, reviews=None):
    """Product (simple product) or ProductGroup with one Product per variant (colour / size...).
    Prices and stock are the ones on the page; ratings only come from the shop's own published reviews."""
    brand = getattr(getattr(product, "brand", None), "name", "") or seo.merchant_default_brand or seo.site_name
    try:
        list_price = product_price(product)[1]
    except Exception:
        list_price = None
    data = {
        "@id": url + "#product", "name": product.name, "url": url,
        "description": clean_text(product.description or product.brief_description, 500),
        "brand": {"@type": "Brand", "name": brand},
    }
    if images:
        data["image"] = images
    category = primary_category(product) if hasattr(product, "category") else None   # same as the breadcrumb
    if category:
        data["category"] = category.name
    if reviews is not None:
        rated = [r.rating for r in reviews if getattr(r, "rating", None)]
        if rated:
            data["aggregateRating"] = {"@type": "AggregateRating",
                                       "ratingValue": round(sum(rated) / len(rated), 1),
                                       "reviewCount": len(rated)}

    try:
        variants = variant_offers(product) if getattr(product, "is_grouped", False) else []
    except Exception:  # pricing helpers changed: describe it as one product
        variants = []
    if not variants:
        data.update({"@type": "Product", "sku": product.sku, "mpn": product.sku,
                     "offers": _offer(product, seo, price, url, in_stock(product), list_price)})
        return data

    varies, has_variant = [], []
    preorder = getattr(product, "available_for_preorder", False)
    for v, final, was, attrs in variants:
        v_url = absolute(reverse("home:Product_Details", args=[product.slug, v.sku]))
        item = {"@type": "Product", "sku": v.sku, "name": f"{product.name} - {v.name}" if v.name else product.name,
                "url": v_url, "image": _variant_image(v, images[0] if images else "")}
        if not item["image"]:
            del item["image"]
        extra = []
        for option_name, value in attrs.items():
            prop = _variant_property(option_name)
            if prop and prop not in item:
                item[prop] = value
                if f"https://schema.org/{prop}" not in varies:
                    varies.append(f"https://schema.org/{prop}")
            else:
                extra.append({"@type": "PropertyValue", "name": option_name, "value": value})
        if extra:
            item["additionalProperty"] = extra
        item["offers"] = _offer(product, seo, final, v_url, preorder or (v.stock_quantity or 0) > 0, was)
        has_variant.append(item)
    data.update({"@type": "ProductGroup", "productGroupID": product.sku or str(product.pk),
                 "hasVariant": has_variant})
    if varies:
        data["variesBy"] = varies
    return data


def blog_ld(post, seo, url, image):
    data = {
        "@type": "BlogPosting", "headline": post.title[:110], "url": url, "mainEntityOfPage": url,
        "description": clean_text(post.meta_description or post.excerpt or plain_text(post.content)),
        "publisher": {"@id": site_url() + "/#organization"},
    }
    if image:
        data["image"] = [image]
    published = post.published_at or getattr(post, "created_at", None)
    if published:
        data["datePublished"] = published.isoformat()
    if getattr(post, "modified_at", None):
        data["dateModified"] = post.modified_at.isoformat()
    if post.author:
        data["author"] = {"@type": "Person", "name": post.author.get_full_name() or seo.site_name}
    return data


# ---------------------------------------------------------------------------
# Page meta
# ---------------------------------------------------------------------------
def _title(seo, text):
    return f"{text}{seo.title_suffix}" if text else seo.home_title


def apply_item_seo(meta, obj, url, image=""):
    """Title, description, social texts, canonical and robots for a product / category / brand / post.
    Hand-typed values win; empty ones fall back to the automatic templates (seo_defaults)."""
    from . import seo_defaults
    seo = SeoSettings.get()
    meta.update(title=seo_defaults.title(obj, seo), description=seo_defaults.description(obj, seo),
                canonical=url, image=image or meta["image"], image_alt=seo_defaults.image_alt(obj))
    if getattr(obj, "og_title", ""):
        meta["og_title"] = obj.og_title
    if getattr(obj, "og_description", ""):
        meta["og_description"] = clean_text(obj.og_description, 300)
    og_image = media_url(getattr(obj, "og_image", None))
    if og_image:
        meta["image"], meta["image_size"] = og_image, None
    if getattr(obj, "canonical_url", ""):
        meta["canonical"] = absolute(obj.canonical_url)
    if getattr(obj, "noindex", False):
        meta["robots"] = "noindex, follow"
    return meta


def page_meta(context):
    request = context.get("request")
    seo = SeoSettings.get()
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    path = getattr(request, "path", "/") or "/"
    home_url = absolute(reverse("home:home"))
    page_no = page_number(context, request)

    meta = {
        "title": seo.home_title, "description": seo.default_description,
        "canonical": absolute(path), "robots": "index, follow, max-image-preview:large",
        "og_type": "website", "image": media_url(seo.default_share_image), "site_name": seo.site_name,
        "twitter": seo.twitter_handle, "ld": [], "price": None,
    }
    graph = [organization_ld(seo), website_ld(seo)] if name == "home" else []

    product = context.get("product")
    post = context.get("post")

    if name == "Product_Details" and product is not None:
        url = product_url(product)
        price, _ = product_price(product)
        images = product_images(product)
        apply_item_seo(meta, product, url, images[0] if images else "")
        meta.update(og_type="product", price=price,
                    availability="in stock" if in_stock(product) else "out of stock")
        reviews = context.get("Reviews")
        try:
            reviews = list(reviews) if reviews is not None else None
        except TypeError:
            reviews = None
        graph.append(product_ld(product, seo, price, url, images, reviews))
        if not public_products().filter(pk=product.pk).exists():
            # draft / inactive / hidden product still opened by its link: keep it out of Google
            meta["robots"] = "noindex, follow"

    elif name == "blog-detail" and post is not None:
        url = post_url(post)
        image = media_url(post.featured_image)
        apply_item_seo(meta, post, url, image)
        meta["og_type"] = "article"
        graph.append(blog_ld(post, seo, url, image))

    elif name in ("category-products", "brand-products"):
        kw = getattr(match, "kwargs", {}) or {}
        from products.models import Brand
        obj = (public_categories().filter(slug=kw.get("category_slug")).first() if name == "category-products"
               else Brand.objects.filter(slug=kw.get("brand_slug"), is_active=True, is_deleted=False).first())
        if obj:
            url = category_url(obj) if name == "category-products" else brand_url(obj)
            image = media_url(getattr(obj, "image", None) or getattr(obj, "logo", None))
            filtered = any(k for k in content_params(request.GET) if k != "page")
            apply_item_seo(meta, obj, url, image)
            if filtered:
                # sort / price / colour combinations: crawlable, but never a separate result in Google
                meta["robots"] = "noindex, follow"
            elif page_no > 1 and not getattr(obj, "canonical_url", ""):
                meta["canonical"] = with_page(url, page_no)

    elif name == "search-products":
        q = request.GET
        cats = [c for c in q.getlist("category") if c]
        other_filters = any(k for k in content_params(q) if k not in ("category", "page"))
        if len(cats) == 1 and not other_filters:
            cat = public_categories().filter(**({"pk": int(cats[0])} if cats[0].isdigit() else {"slug": cats[0]})).first()
            if cat:
                apply_item_seo(meta, cat, category_url(cat), media_url(cat.image))
            else:
                meta["robots"] = "noindex, follow"
        elif not [k for k in content_params(q) if k != "page"]:
            meta.update(title=_title(seo, "Shop All Products"), canonical=with_page(absolute(path), page_no))
        else:
            # filtered / keyword searches: let crawlers follow links but keep them out of results
            meta.update(title=_title(seo, f"Search: {q.get('q')}" if q.get("q") else "Search"),
                        robots="noindex, follow", canonical=absolute(path))

    elif name == "home":
        meta["canonical"] = home_url
    elif name.startswith("storefront_page") and context.get("page") is not None:
        page = context["page"]
        url = absolute(page.get_absolute_url())
        meta.update(title=page.meta_title or _title(seo, page.title),
                    description=clean_text(context.get("page_description") or "") or seo.default_description,
                    canonical=url)
        if page.noindex:
            meta["robots"] = "noindex, follow"
    else:
        if name in STATIC_CRUMBS:
            meta["title"] = _title(seo, STATIC_CRUMBS[name])
        elif context.get("title"):
            meta["title"] = _title(seo, str(context.get("title")))
        if page_no > 1 and not [k for k in content_params(request.GET) if k != "page"]:
            meta["canonical"] = with_page(absolute(path), page_no)      # /blog/?page=2

    if page_no > 1 and meta["title"] and f"Page {page_no}" not in meta["title"]:
        meta["title"] = f"{meta['title']} - Page {page_no}"   # no duplicate titles across a paginated list

    if context.get("seo_noindex"):          # e.g. the 410 "no longer available" page
        meta["robots"] = "noindex, follow"
    if name in PRIVATE_URL_NAMES or path.startswith(PRIVATE_PREFIXES):
        meta["robots"] = "noindex, nofollow"
    if seo.hide_from_search_engines:
        meta["robots"] = "noindex, nofollow"
    if not meta["image"]:
        # Built-in 1200x630 card (static/images/og-default.jpg): better than a square logo in link previews
        from django.templatetags.static import static
        meta["image"] = absolute(static("images/og-default.jpg"))
        meta["image_size"] = (1200, 630)

    crumbs = breadcrumb_items(context) if "nofollow" not in meta["robots"] else []
    if len(crumbs) > 1:
        graph.append(breadcrumb_ld([(n, absolute(u)) for n, u in crumbs]))
    meta["breadcrumbs"] = crumbs
    if graph:
        meta["ld"] = json.dumps({"@context": "https://schema.org", "@graph": graph},
                                ensure_ascii=False, default=str).replace("</", "<\\/")
    from . import consent
    meta["consent"] = {c: consent.allowed(request, c) for c in consent.CATEGORIES}
    meta["google_verification"] = seo.google_site_verification
    meta["bing_verification"] = seo.bing_site_verification
    meta["ga4"] = seo.google_analytics_id
    return meta


def safe_reverse(name, *args):
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return ""
