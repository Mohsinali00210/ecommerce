"""Storefront content managed from the admin panel, and SEO / search-engine settings."""
import secrets

from django.conf import settings
from django.core.cache import cache
from django.db import models

from couriers.crypto import EncryptedTextField

SEO_CACHE_KEY = "seo_settings_v1"
FEATURES_CACHE_KEY = "home_features_v1"


class HomeFeature(models.Model):
    """One tile of the home page trust bar (Free Shipping, Cash on Delivery...)."""
    icon = models.CharField(max_length=60, default="bi-check-circle",
                            help_text="Bootstrap icon name, e.g. bi-truck (see icons.getbootstrap.com)")
    title = models.CharField(max_length=60)
    subtitle = models.CharField(max_length=120, blank=True,
                                help_text="Use {threshold} to show the free-shipping amount, e.g. "
                                          "'On orders over PKR {threshold}'")
    link_url = models.CharField(max_length=300, blank=True,
                                help_text="Optional page to open on click, e.g. /Contact/")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, verbose_name="Show")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.title

    def save(self, *a, **kw):
        super().save(*a, **kw)
        cache.delete(FEATURES_CACHE_KEY)

    def delete(self, *a, **kw):
        r = super().delete(*a, **kw)
        cache.delete(FEATURES_CACHE_KEY)
        return r

    @classmethod
    def active(cls):
        rows = cache.get(FEATURES_CACHE_KEY)
        if rows is None:
            rows = list(cls.objects.filter(is_active=True))
            cache.set(FEATURES_CACHE_KEY, rows, 300)
        return rows


def _indexnow_key():
    return secrets.token_hex(16)


class SeoSettings(models.Model):
    """Single row of SEO settings, edited in Admin > Storefront > SEO & search engines."""

    # --- Basics -------------------------------------------------------------
    site_address = models.URLField(
        default="https://shanzee.com", blank=True,
        help_text="Public address used in the sitemap, canonical links, Google feed and IndexNow, "
                  "e.g. https://shanzee.com (empty = SITE_URL from .env)")
    site_name = models.CharField(max_length=80, default="Shan Zee")
    home_title = models.CharField(max_length=70, default="Shan Zee — Considered Goods, Well Made",
                                  help_text="Home page title (aim for 50-60 characters)")
    title_suffix = models.CharField(max_length=40, default=" — Shan Zee", blank=True,
                                    help_text="Added after every other page title")
    default_description = models.CharField(
        max_length=170, blank=True,
        default="Shan Zee — considered goods, delivered across Pakistan. Free shipping, "
                "cash on delivery and easy returns.",
        help_text="Used when a page has no description of its own (aim for 120-160 characters)")
    default_share_image = models.ImageField(upload_to="seo/", blank=True,
                                            help_text="Picture shown when a link is shared (1200x630 px)")
    twitter_handle = models.CharField(max_length=40, blank=True, help_text="e.g. @shanzee")

    # --- Business details (Google rich results / knowledge panel) ------------
    logo = models.ImageField(upload_to="seo/", blank=True, help_text="Square logo, at least 112x112 px")
    phone = models.CharField(max_length=30, blank=True, help_text="e.g. +92 300 1234567")
    email = models.EmailField(blank=True)
    street_address = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=80, blank=True)
    region = models.CharField(max_length=80, blank=True, help_text="Province, e.g. Punjab")
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=2, default="PK", help_text="2-letter country code")
    social_links = models.TextField(blank=True, help_text="One profile URL per line (Facebook, Instagram, TikTok...)")
    return_days = models.PositiveSmallIntegerField(default=7, help_text="Return window shown to Google (days)")

    # --- Search engines -----------------------------------------------------
    google_site_verification = models.CharField(
        max_length=120, blank=True,
        help_text="Google Search Console 'HTML tag' code: only the content=\"...\" value")
    bing_site_verification = models.CharField(
        max_length=120, blank=True, help_text="Bing Webmaster Tools msvalidate.01 content value")
    google_analytics_id = models.CharField(max_length=30, blank=True, help_text="GA4 measurement ID, e.g. G-XXXXXXX")
    hide_from_search_engines = models.BooleanField(
        default=False, help_text="Ask search engines not to index the site (use on a test/staging copy only)")
    robots_extra = models.TextField(blank=True, help_text="Extra robots.txt lines (advanced)")

    # --- Sitemap ------------------------------------------------------------
    sitemap_builtin_pages = models.JSONField(
        default=list, blank=True,
        help_text="Built-in pages listed in sitemap-pages.xml (empty = all of them)")
    sitemap_extra_pages = models.TextField(
        blank=True,
        help_text="Extra pages for sitemap-pages.xml, one per line: /path/  or  /path/ | 0.8 | weekly")

    # --- Instant indexing ---------------------------------------------------
    indexnow_enabled = models.BooleanField(
        default=False, help_text="Tell Bing, Yandex, Seznam, Naver... instantly when products/posts change")
    indexnow_key = models.CharField(max_length=64, default=_indexnow_key,
                                    help_text="Public key served at /<key>.txt")
    google_indexing_enabled = models.BooleanField(
        default=False, help_text="Send changed URLs to the Google Indexing API (service account needed)")
    google_service_account = EncryptedTextField(
        blank=True, help_text="Service account JSON key (stored encrypted)")
    search_console_property = models.CharField(
        "Search Console property", max_length=200, blank=True,
        help_text="e.g. sc-domain:shanzee.com (domain property) or https://shanzee.com/ (URL prefix). "
                  "Add the service account's e-mail as a user of that property in Search Console.")

    # --- Google Merchant Center ----------------------------------------------
    merchant_feed_enabled = models.BooleanField(default=True,
                                                help_text="Publish the product feed for Google Merchant Center")
    merchant_default_brand = models.CharField(max_length=80, blank=True, default="Shan Zee",
                                              help_text="Brand used when a product has none")
    merchant_google_category = models.CharField(
        max_length=200, blank=True,
        help_text="Default Google product category, e.g. 'Apparel & Accessories' or its number")
    # Merchant API: push products straight to Merchant Center (instead of / as well as the feed)
    merchant_api_enabled = models.BooleanField(
        default=False, help_text="Send products to Google Merchant Center through the Merchant API")
    merchant_auto_sync = models.BooleanField(
        default=True, help_text="Send a product as soon as it is saved (and remove it when hidden)")
    merchant_account_id = models.CharField(max_length=30, blank=True,
                                           help_text="Merchant Center account ID (number at the top of Merchant Center)")
    merchant_data_source_id = models.CharField(
        max_length=30, blank=True, help_text="ID of an API data source (Merchant Center > Settings > Data sources)")
    merchant_feed_label = models.CharField(max_length=20, default="PK", blank=True,
                                           help_text="Feed label, usually the country code: PK")
    merchant_content_language = models.CharField(max_length=5, default="en", blank=True)

    # --- Meta (Facebook / Instagram) Pixel + Conversions API ------------------
    meta_pixel_enabled = models.BooleanField(default=False, help_text="Load the Meta Pixel in the shop")
    meta_pixel_id = models.CharField(max_length=20, blank=True, help_text="Dataset / Pixel ID (numbers only)")
    meta_capi_enabled = models.BooleanField(
        default=False, verbose_name="Conversions API",
        help_text="Also send events from the server (works with ad blockers and iOS; deduplicated with the Pixel)")
    meta_capi_token = EncryptedTextField(blank=True, help_text="Conversions API access token (stored encrypted)")
    meta_test_event_code = models.CharField(max_length=20, blank=True,
                                            help_text="From Events Manager > Test events, e.g. TEST12345. "
                                                      "Clear it when you go live.")
    meta_api_version = models.CharField(max_length=8, default="v22.0", blank=True)

    # --- Cookie consent banner ----------------------------------------------
    CONSENT_MODES = [("opt_in", "Ask first - analytics and ad tags wait until the visitor accepts (recommended)"),
                     ("notice", "Notice - tags run unless the visitor declines")]
    cookie_banner_enabled = models.BooleanField(default=True, help_text="Show the cookie consent banner")
    cookie_consent_mode = models.CharField(max_length=10, choices=CONSENT_MODES, default="opt_in")
    cookie_banner_text = models.CharField(max_length=300, blank=True,
                                          help_text="Banner message (empty = the default text)")

    # --- Automatic titles / descriptions (used only where the field was left empty) ----------
    # Placeholders: {name} {site_name} {suffix} {category} {brand} {price} {summary} {default_description}
    product_title_template = models.CharField(max_length=150, default="{name}{suffix}", blank=True)
    product_description_template = models.CharField(
        max_length=300, blank=True, default="{summary}",
        help_text="{summary} = the short description (or the start of the long one)")
    category_title_template = models.CharField(max_length=150, blank=True,
                                               default="{name} — Shop Online in Pakistan{suffix}")
    category_description_template = models.CharField(
        max_length=300, blank=True, default="Shop {name} at {site_name}. {default_description}")
    brand_title_template = models.CharField(max_length=150, blank=True,
                                            default="{name} — Shop Online in Pakistan{suffix}")
    brand_description_template = models.CharField(
        max_length=300, blank=True, default="Shop {name} at {site_name}. {default_description}")
    post_title_template = models.CharField(max_length=150, blank=True, default="{name}{suffix}")
    post_description_template = models.CharField(max_length=300, blank=True, default="{summary}")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "SEO settings"

    def __str__(self):
        return "SEO settings"

    def save(self, *a, **kw):
        self.pk = 1
        super().save(*a, **kw)
        cache.delete(SEO_CACHE_KEY)

    @classmethod
    def get(cls):
        obj = cache.get(SEO_CACHE_KEY)
        if obj is None:
            obj, _ = cls.objects.get_or_create(pk=1)
            cache.set(SEO_CACHE_KEY, obj, 300)
        return obj

    def social_list(self):
        return [l.strip() for l in (self.social_links or "").splitlines() if l.strip().startswith("http")]


class IndexingLog(models.Model):
    ENGINES = [("indexnow", "IndexNow (Bing & others)"), ("google", "Google Indexing API"),
               ("merchant", "Google Merchant API")]
    engine = models.CharField(max_length=10, choices=ENGINES)
    action = models.CharField(max_length=20, default="updated")
    urls = models.JSONField(default=list)
    ok = models.BooleanField(default=False)
    status_code = models.PositiveIntegerField(null=True, blank=True)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.engine} {self.action} {len(self.urls)} url(s)"


class MerchantProduct(models.Model):
    """Last Merchant API result for each product."""
    product = models.OneToOneField("products.Product", on_delete=models.CASCADE, related_name="merchant_status")
    offer_id = models.CharField(max_length=60)
    status = models.CharField(max_length=10, default="pending")  # pending / synced / removed / error
    message = models.TextField(blank=True)
    synced_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.offer_id} ({self.status})"


class MetaEventLog(models.Model):
    """Last Conversions API calls (Admin > Storefront > Meta Pixel)."""
    created_at = models.DateTimeField(auto_now_add=True)
    event_name = models.CharField(max_length=40)
    event_id = models.CharField(max_length=64)
    ok = models.BooleanField(default=False)
    status_code = models.PositiveIntegerField(null=True, blank=True)
    message = models.TextField(blank=True)
    test = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class StorePage(models.Model):
    """Information pages edited in Admin > Marketing > Store pages: About, Terms & Conditions,
    Shipping policy, Return & refund policy... (the privacy policy is built from the live settings).

    The body is plain text: a blank line starts a new paragraph, "## " a heading, "- " a bullet.
    {site_name}, {email}, {phone}, {return_days}, {free_shipping_from}, {max_shipping} and {address}
    are filled in from the settings, so the pages stay right when the settings change."""
    # Fixed pages have their own short address (/about-us/ ...); others live at /pages/<slug>/
    FIXED = {"about-us": "storefront_page_about", "terms-and-conditions": "storefront_page_terms",
             "shipping-policy": "storefront_page_shipping", "return-policy": "storefront_page_returns"}

    slug = models.SlugField(max_length=80, unique=True,
                            help_text="Address of the page: /pages/<slug>/ (built-in pages keep their own)")
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True, help_text='Plain text. "## " = heading, "- " = bullet, blank line = new paragraph')
    meta_title = models.CharField(max_length=70, blank=True, help_text="Search result title (empty = page title)")
    meta_description = models.CharField(max_length=170, blank=True,
                                        help_text="Search result description (aim for 120-160 characters)")
    is_published = models.BooleanField(default=True)
    show_in_footer = models.BooleanField(default=True)
    noindex = models.BooleanField(default=False, help_text="Keep this page out of search results")
    sort_order = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self):
        return self.title

    @property
    def is_builtin(self):
        return self.slug in self.FIXED

    def get_absolute_url(self):
        from django.urls import reverse
        if self.slug in self.FIXED:
            return reverse(self.FIXED[self.slug])
        return reverse("storefront_page", args=[self.slug])

    def save(self, *a, **kw):
        super().save(*a, **kw)
        cache.delete(PAGES_CACHE_KEY)

    def delete(self, *a, **kw):
        out = super().delete(*a, **kw)
        cache.delete(PAGES_CACHE_KEY)
        return out

    @classmethod
    def footer_pages(cls):
        pages = cache.get(PAGES_CACHE_KEY)
        if pages is None:
            pages = [(p.title, p.get_absolute_url()) for p in
                     cls.objects.filter(is_published=True, show_in_footer=True)]
            cache.set(PAGES_CACHE_KEY, pages, 600)
        return pages


PAGES_CACHE_KEY = "store_pages_footer_v1"
REDIRECTS_CACHE_KEY = "seo_redirects_v1"


def normalize_path(value):
    """A full URL on any host is cut to its path + query; a leading slash is added."""
    from urllib.parse import urlsplit
    value = (value or "").strip()
    if not value:
        return ""
    if value.startswith(("http://", "https://")):
        parts = urlsplit(value)
        value = parts.path + (f"?{parts.query}" if parts.query else "")
    if not value.startswith("/"):
        value = "/" + value
    return value[:500]


class Redirect(models.Model):
    """An old address that moved (301/302) or is gone for good (410).

    Only used when the old address would otherwise show "page not found", so a redirect can never
    hide a live page."""
    STATUS_CHOICES = [(301, "301 - moved permanently"), (302, "302 - moved for now"),
                      (410, "410 - gone for good")]
    SOURCE_CHOICES = [("manual", "Added by hand"), ("auto", "Address changed"), ("import", "CSV import")]

    old_path = models.CharField(max_length=500, unique=True,
                                help_text="e.g. /product/old-name/ (a query like ?category=2 may be included)")
    new_path = models.CharField(max_length=500, blank=True, help_text="Where to send visitors (empty for 410)")
    status_code = models.PositiveSmallIntegerField(choices=STATUS_CHOICES, default=301)
    is_active = models.BooleanField(default=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="manual")
    note = models.CharField(max_length=200, blank=True)
    hits = models.PositiveIntegerField(default=0)
    last_hit_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.old_path} -> {self.new_path or self.status_code}"

    def clean(self):
        from django.core.exceptions import ValidationError
        self.old_path = normalize_path(self.old_path)
        if self.new_path and not self.new_path.startswith(("http://", "https://")):
            self.new_path = normalize_path(self.new_path)
        if self.old_path in ("", "/"):
            raise ValidationError({"old_path": "Enter the old address, e.g. /product/old-name/."})
        if self.old_path.startswith(("/admin", "/static/", "/media/", "/api/")):
            raise ValidationError({"old_path": "Shop pages only (not /admin, /static, /media or /api)."})
        if self.status_code != 410 and not self.new_path:
            raise ValidationError({"new_path": "Enter where visitors should go (or choose 410)."})
        if self.new_path == self.old_path:
            raise ValidationError({"new_path": "The new address is the same as the old one."})

    def save(self, *a, **kw):
        self.old_path = normalize_path(self.old_path)
        if self.status_code == 410:
            self.new_path = ""
        super().save(*a, **kw)
        cache.delete(REDIRECTS_CACHE_KEY)

    def delete(self, *a, **kw):
        out = super().delete(*a, **kw)
        cache.delete(REDIRECTS_CACHE_KEY)
        return out

    @classmethod
    def table(cls):
        """{old_path: (new_path, status, pk)} for every active redirect (cached)."""
        data = cache.get(REDIRECTS_CACHE_KEY)
        if data is None:
            data = {r[0]: (r[1], r[2], r[3]) for r in
                    cls.objects.filter(is_active=True).values_list("old_path", "new_path", "status_code", "pk")}
            cache.set(REDIRECTS_CACHE_KEY, data, 600)
        return data

    @classmethod
    def add_move(cls, old, new, note=""):
        """Record that `old` moved to `new`. Earlier redirects to `old` now point at `new` (no chains),
        and a redirect *from* `new` is removed (the page lives there again)."""
        old, new = normalize_path(old), normalize_path(new)
        if not old or not new or old == new:
            return None
        cls.objects.filter(new_path=old).update(new_path=new)
        cls.objects.filter(old_path=new).delete()
        obj, _ = cls.objects.update_or_create(old_path=old, defaults={
            "new_path": new, "status_code": 301, "is_active": True, "source": "auto", "note": note[:200]})
        cache.delete(REDIRECTS_CACHE_KEY)
        return obj


class NotFoundLog(models.Model):
    """Addresses that answered "page not found" (one row per address), so broken links can be fixed
    or redirected. Bots probing for .php / wp-admin etc. are not stored."""
    path = models.CharField(max_length=500, unique=True)
    hits = models.PositiveIntegerField(default=1)
    referrer = models.CharField(max_length=500, blank=True, help_text="Last page that linked here")
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ["-hits"]

    MAX_ROWS = 5000


class SearchConsoleReport(models.Model):
    """Clicks / impressions from the Google Search Console API (last 28 days with data)."""
    fetched_at = models.DateTimeField(auto_now_add=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    ok = models.BooleanField(default=False)
    message = models.TextField(blank=True)
    totals = models.JSONField(default=dict, blank=True)       # {"clicks", "impressions", "ctr", "position"}
    pages = models.JSONField(default=list, blank=True)        # [{"key": url, "clicks", "impressions", "ctr", "position"}]
    queries = models.JSONField(default=list, blank=True)

    KEEP = 30

    class Meta:
        ordering = ["-fetched_at"]

    def __str__(self):
        return f"Search Console {self.start_date}..{self.end_date} ({'ok' if self.ok else 'failed'})"

    @classmethod
    def latest_ok(cls):
        return cls.objects.filter(ok=True).first()


class LinkCheckRun(models.Model):
    """One run of the broken link checker (Admin > SEO > Broken links, `manage.py check_links`, weekly task)."""
    STATUS = [("running", "Running"), ("done", "Finished"), ("failed", "Failed")]
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="running")
    pages_checked = models.PositiveIntegerField(default=0)
    links_checked = models.PositiveIntegerField(default=0)
    # [{"url": "/x/", "status": 404, "kind": "page|image|external", "found_on": ["/a/", ...]}]
    broken = models.JSONField(default=list, blank=True)
    note = models.CharField(max_length=255, blank=True)
    started_by = models.CharField(max_length=150, blank=True, help_text="Who started it (empty = schedule)")

    class Meta:
        ordering = ["-started_at"]

    KEEP = 10            # older runs are deleted
    STALE_HOURS = 3      # a "running" row older than this is treated as crashed

    def __str__(self):
        return f"Link check {self.started_at:%Y-%m-%d %H:%M} ({self.status})"
