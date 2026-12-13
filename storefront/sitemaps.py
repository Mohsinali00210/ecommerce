"""XML sitemaps: /sitemap.xml (index) -> pages, products, categories, blog."""
from urllib.parse import urlsplit

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from . import seo


class _Base(Sitemap):
    limit = 5000

    @property
    def protocol(self):
        return urlsplit(seo.site_url()).scheme or "https"

    def get_domain(self, site=None):
        # Always the public domain from SITE_URL, never the host the request came in on.
        return urlsplit(seo.site_url()).netloc or super().get_domain(site)

    def image_urls(self, items):
        """{item pk: [absolute image URLs]} for <image:image> entries (Google Images). Override per section."""
        return {}

    def _urls(self, page, protocol, domain):
        urls = super()._urls(page, protocol, domain)
        try:
            images = self.image_urls([u["item"] for u in urls])
        except Exception:  # never break the sitemap because of an image
            images = {}
        for u in urls:
            u["images"] = images.get(getattr(u["item"], "pk", None), [])
        return urls


# Built-in public pages: key -> (URL name, label, priority, changefreq)
BUILTIN_PAGES = {
    "home": ("home:home", "Home page", 1.0, "daily"),
    "shop": ("home:search-products", "Shop / all products", 0.8, "daily"),
    "blog": ("home:blog", "Blog", 0.6, "weekly"),
    "contact": ("home:Contact", "Contact us", 0.5, "monthly"),
    "track": ("home:track-order", "Track your order", 0.4, "monthly"),
    "privacy": ("storefront_privacy", "Privacy policy", 0.2, "yearly"),
}
CHANGEFREQS = ("always", "hourly", "daily", "weekly", "monthly", "yearly", "never")


def parse_extra_pages(text):
    """'/path/ | 0.8 | weekly' lines -> [(path, priority, changefreq)]. Raises ValueError on a bad line."""
    from urllib.parse import urlsplit
    out, host = [], urlsplit(seo.site_url()).netloc
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        url = parts[0]
        if url.startswith(("http://", "https://")):
            u = urlsplit(url)
            if u.netloc != host:
                raise ValueError(f"Line {n}: only pages of {seo.site_url()} can be listed.")
            url = (u.path or "/") + (f"?{u.query}" if u.query else "")
        if not url.startswith("/") or any(c in url for c in ' <>"\''):
            raise ValueError(f"Line {n}: start with / (e.g. /about-us/) or a full https:// link.")
        if url.startswith(seo.PRIVATE_PREFIXES):
            raise ValueError(f"Line {n}: {url} is a private page and can't be in the sitemap.")
        priority, freq = 0.5, "weekly"
        if len(parts) > 1 and parts[1]:
            try:
                priority = float(parts[1])
            except ValueError:
                raise ValueError(f"Line {n}: priority must be a number from 0.0 to 1.0.")
            if not 0 <= priority <= 1:
                raise ValueError(f"Line {n}: priority must be from 0.0 to 1.0.")
        if len(parts) > 2 and parts[2]:
            freq = parts[2].lower()
            if freq not in CHANGEFREQS:
                raise ValueError(f"Line {n}: how often must be one of {', '.join(CHANGEFREQS)}.")
        out.append((url, priority, freq))
    return out


def page_entries():
    """Everything sitemap-pages.xml lists: [(path, priority, changefreq, label)]."""
    from .models import SeoSettings
    s = SeoSettings.get()
    chosen = s.sitemap_builtin_pages or list(BUILTIN_PAGES)
    entries, seen = [], set()
    for key in BUILTIN_PAGES:
        if key in chosen:
            name, label, prio, freq = BUILTIN_PAGES[key]
            path = reverse(name)
            entries.append((path, prio, freq, label))
            seen.add(path)
    try:
        extra = parse_extra_pages(s.sitemap_extra_pages)
    except ValueError:
        extra = []
    custom = {path: (prio, freq) for path, prio, freq in extra if path not in seen}
    # Store pages (About, Terms, Shipping, Returns...): every published page that may be indexed.
    # A priority / frequency typed for the same address under "extra pages" wins over the default.
    from .models import StorePage
    for page in StorePage.objects.filter(is_published=True, noindex=False):
        path = page.get_absolute_url()
        if path not in seen:
            prio, freq = custom.pop(path, (0.3, "monthly"))
            entries.append((path, prio, freq, page.title))
            seen.add(path)
    for path, prio, freq in extra:
        if path in custom and path not in seen:
            entries.append((path, prio, freq, "Custom page"))
            seen.add(path)
    return entries


class StaticSitemap(_Base):
    def items(self):
        return page_entries()

    def location(self, item):
        return item[0]

    def priority(self, item):
        return item[1]

    def changefreq(self, item):
        return item[2]


def indexable(qs):
    """Leave out items marked 'hide from search engines' or whose canonical points somewhere else."""
    return qs.filter(noindex=False, canonical_url="")


class ProductSitemap(_Base):
    changefreq = "weekly"
    priority = 0.9

    def items(self):
        return indexable(seo.public_products()).order_by("-modified_at")

    def location(self, obj):
        return reverse("home:Product_Details", args=[obj.slug])

    def lastmod(self, obj):
        return obj.modified_at

    def image_urls(self, items):
        """Up to 10 photos per product (main photo first), one query per sitemap page."""
        from collections import defaultdict

        from products.models import ProductImage
        out = defaultdict(list)
        rows = (ProductImage.objects.filter(product_id__in=[p.pk for p in items], is_deleted=False)
                .exclude(image="").order_by("product_id", "-is_primary", "id").only("product_id", "image"))
        for im in rows:
            if len(out[im.product_id]) < 10:
                url = seo.media_url(im.image)
                if url:
                    out[im.product_id].append(url)
        return out


class CategorySitemap(_Base):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        """Categories with at least one public product; lastmod moves when a product in it changes,
        so new products get their category re-crawled too."""
        from django.db.models import Max, Q
        live = seo.public_products().values("pk")
        return (indexable(seo.public_categories())
                .annotate(latest=Max("products__modified_at", filter=Q(products__in=live)))
                .filter(latest__isnull=False).order_by("pk"))

    def location(self, obj):
        return obj.get_absolute_url()          # /category/<slug>/

    def image_urls(self, items):
        return {c.pk: [u] for c in items if (u := seo.media_url(getattr(c, "image", None)))}

    def lastmod(self, obj):
        return max(x for x in (obj.latest, getattr(obj, "modified_at", None)) if x)


class BrandSitemap(_Base):
    changefreq = "weekly"
    priority = 0.6

    def items(self):
        from django.db.models import Max, Q

        from products.models import Brand
        live = seo.public_products().values("pk")
        return (indexable(Brand.objects.filter(is_active=True, is_deleted=False))
                .annotate(latest=Max("product__modified_at", filter=Q(product__in=live)))
                .filter(latest__isnull=False).order_by("pk"))

    def location(self, obj):
        return obj.get_absolute_url()          # /brand/<slug>/

    def lastmod(self, obj):
        return max(x for x in (obj.latest, getattr(obj, "modified_at", None)) if x)


class BlogSitemap(_Base):
    changefreq = "monthly"
    priority = 0.5

    def items(self):
        return indexable(seo.public_posts()).order_by("-published_at")

    def location(self, obj):
        return reverse("home:blog-detail", args=[obj.slug])

    def lastmod(self, obj):
        return obj.modified_at


# ---------------------------------------------------------------------------
# Cache: sitemaps are built once and kept until something public changes (signals bump the version)
# ---------------------------------------------------------------------------
VERSION_KEY = "sitemap_version_v1"
CACHE_SECONDS = 6 * 3600       # also refreshes after bulk updates that send no signal


def version():
    from django.core.cache import cache
    v = cache.get(VERSION_KEY)
    if v is None:
        v = 1
        cache.add(VERSION_KEY, v, None)
    return v


def bust():
    """Call when a product, category, brand, post, store page or the SEO settings change."""
    from django.core.cache import cache
    try:
        cache.incr(VERSION_KEY)
    except ValueError:
        cache.set(VERSION_KEY, 2, None)


SITEMAPS = {"pages": StaticSitemap, "products": ProductSitemap, "categories": CategorySitemap,
            "brands": BrandSitemap, "blog": BlogSitemap}
