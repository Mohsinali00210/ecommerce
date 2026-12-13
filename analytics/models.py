"""Analytics data: visitor sessions, page views, product events, cached IP locations,
an activity log (login / signup / cart / order...) and per-order audit records.

IP addresses are personal data. See analytics/privacy.py: they can be stored masked,
are anonymised after AnalyticsSettings.ip_retention_days and everything is deleted after
data_retention_days. Only staff with the "view_visitor_ips" permission see full IPs.
"""
from django.conf import settings
from django.core.cache import cache
from django.db import models

SETTINGS_KEY = "analytics_settings_v1"


class AnalyticsSettings(models.Model):
    """Single row: Admin > Analytics > Privacy settings."""
    PROVIDERS = [("none", "Don't look up locations"), ("ipapi", "ipapi.co (free, HTTPS, ~1,000/day)"),
                 ("ipinfo", "ipinfo.io (token)"), ("ipapicom", "ip-api.com (free, non-commercial, HTTP only)")]

    enabled = models.BooleanField(default=True, help_text="Record visits, page views and product events")
    respect_dnt = models.BooleanField(default=True, verbose_name="Respect 'Do Not Track' / GPC",
                                      help_text="Browsers that send DNT or Global Privacy Control aren't tracked")
    store_full_ip = models.BooleanField(
        default=True, help_text="Off = only a masked IP is ever saved (IPv4 /24, IPv6 /48)")
    ip_retention_days = models.PositiveIntegerField(
        default=90, help_text="Full IPs are masked after this many days (0 = never)")
    data_retention_days = models.PositiveIntegerField(
        default=395, help_text="Visits, page views and product events older than this are deleted (0 = keep)")
    activity_retention_days = models.PositiveIntegerField(
        default=730, help_text="Activity log and order audit records are deleted after this (0 = keep). "
                               "Keep order records as long as the law / chargeback window requires.")
    geo_provider = models.CharField(max_length=10, choices=PROVIDERS, default="ipapi")
    geo_token = models.CharField(max_length=120, blank=True, help_text="API token (ipinfo.io)")
    geo_cache_days = models.PositiveIntegerField(default=30, help_text="Re-check a cached IP location after this")
    home_country = models.CharField(max_length=2, default="PK", help_text="Visitors from here count as local")
    session_timeout_minutes = models.PositiveIntegerField(default=30)
    exclude_staff = models.BooleanField(default=True, help_text="Don't count visits by staff users")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Analytics settings"

    def save(self, *a, **kw):
        self.pk = 1
        super().save(*a, **kw)
        cache.delete(SETTINGS_KEY)

    @classmethod
    def get(cls):
        obj = cache.get(SETTINGS_KEY)
        if obj is None:
            obj, _ = cls.objects.get_or_create(pk=1)
            cache.set(SETTINGS_KEY, obj, 60)
        return obj


class VisitorLocation(models.Model):
    """Cached IP geolocation (approximate: city level at best, often just the ISP's city)."""
    ip_address = models.GenericIPAddressField(unique=True)
    country = models.CharField(max_length=80, blank=True)
    country_code = models.CharField(max_length=2, blank=True, db_index=True)
    region = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    timezone = models.CharField(max_length=60, blank=True)
    isp = models.CharField(max_length=150, blank=True)
    source = models.CharField(max_length=20, blank=True)
    is_private = models.BooleanField(default=False, help_text="Local network / loopback address")
    lookup_failed = models.BooleanField(default=False)
    last_updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.ip_address} {self.city}, {self.country_code}"

    @property
    def label(self):
        return ", ".join(x for x in (self.city, self.region, self.country) if x) or "Unknown"


class GeoFields(models.Model):
    """Location copied from VisitorLocation at the time (reports don't need joins)."""
    country = models.CharField(max_length=80, blank=True)
    country_code = models.CharField(max_length=2, blank=True, db_index=True)
    region = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    timezone = models.CharField(max_length=60, blank=True)

    class Meta:
        abstract = True

    def copy_location(self, loc):
        for f in ("country", "country_code", "region", "city", "latitude", "longitude", "timezone"):
            setattr(self, f, getattr(loc, f))


class DeviceFields(models.Model):
    device = models.CharField(max_length=10, blank=True, db_index=True)   # desktop / mobile / tablet / bot
    browser = models.CharField(max_length=40, blank=True)
    operating_system = models.CharField(max_length=40, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)

    class Meta:
        abstract = True


class VisitorSession(GeoFields, DeviceFields):
    session_id = models.CharField(max_length=36, unique=True)
    visitor_id = models.CharField(max_length=36, db_index=True, help_text="Anonymous browser id (first-party cookie)")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="visitor_sessions")
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    ip_masked = models.BooleanField(default=False)
    accept_language = models.CharField(max_length=100, blank=True)
    referrer_url = models.CharField(max_length=500, blank=True)
    traffic_source = models.CharField(max_length=12, blank=True, db_index=True)  # direct/search/social/referral/campaign/email
    social_network = models.CharField(max_length=20, blank=True, db_index=True,
                                      help_text="facebook / instagram / tiktok / whatsapp / youtube... (social visits)")
    share_link = models.ForeignKey("ShareLink", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="sessions", help_text="Visit started from a shared link")
    utm_source = models.CharField(max_length=100, blank=True)
    utm_medium = models.CharField(max_length=100, blank=True)
    utm_campaign = models.CharField(max_length=100, blank=True)
    landing_page = models.CharField(max_length=500, blank=True)
    exit_page = models.CharField(max_length=500, blank=True)
    page_views = models.PositiveIntegerField(default=0)
    is_returning = models.BooleanField(default=False)
    started_at = models.DateTimeField(db_index=True)
    last_activity_at = models.DateTimeField(db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration = models.PositiveIntegerField(default=0, help_text="Seconds")

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["started_at", "visitor_id"])]

    def __str__(self):
        return f"{self.session_id} ({self.started_at:%Y-%m-%d})"

    @property
    def is_bounce(self):
        return self.page_views <= 1


class PageView(models.Model):
    token = models.CharField(max_length=32, blank=True, db_index=True,
                             help_text="Random id the page sends back with its time-on-page")
    session = models.ForeignKey(VisitorSession, on_delete=models.CASCADE, related_name="views")
    visitor_id = models.CharField(max_length=36, db_index=True)
    page_url = models.CharField(max_length=500, db_index=True)
    page_title = models.CharField(max_length=200, blank=True)
    url_name = models.CharField(max_length=80, blank=True)
    referrer_url = models.CharField(max_length=500, blank=True)
    previous_page = models.CharField(max_length=500, blank=True, help_text="Page before this one in the session")
    entered_at = models.DateTimeField(db_index=True)
    exited_at = models.DateTimeField(null=True, blank=True)
    time_spent = models.PositiveIntegerField(default=0, help_text="Seconds (sent by the page when it closes)")
    is_entry = models.BooleanField(default=False)
    is_exit = models.BooleanField(default=True)

    class Meta:
        ordering = ["-entered_at"]


class ProductEvent(models.Model):
    """ProductAnalytics: one row per product interaction."""
    VIEW, CLICK, VARIANT, TIME = "view", "click", "variant_view", "time"
    CART, WISHLIST, CHECKOUT, PURCHASE = "add_to_cart", "wishlist", "checkout", "purchase"
    TYPES = [(VIEW, "Product view"), (CLICK, "Click"), (VARIANT, "Variant view"), (TIME, "Time on product"),
             (CART, "Add to cart"), (WISHLIST, "Wishlist"), (CHECKOUT, "Checkout"), (PURCHASE, "Purchase")]

    product = models.ForeignKey("products.Product", on_delete=models.CASCADE, related_name="analytics_events")
    variant = models.ForeignKey("products.ProductVariant", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+")
    visitor_id = models.CharField(max_length=36, blank=True, db_index=True)
    session = models.ForeignKey(VisitorSession, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="product_events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")
    event_type = models.CharField(max_length=14, choices=TYPES, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    sku = models.CharField(max_length=100, blank=True)
    size = models.CharField(max_length=60, blank=True)
    color = models.CharField(max_length=60, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    seconds = models.PositiveIntegerField(default=0, help_text="Time on product (event 'time')")
    event_timestamp = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-event_timestamp"]
        indexes = [models.Index(fields=["product", "event_type", "event_timestamp"])]


class ActivityLog(GeoFields, DeviceFields):
    """Who did what, from where: login, signup, logout, failed login, password change,
    add to cart, wishlist, checkout, order placed... (for security and disputes)."""
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    action = models.CharField(max_length=40, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="activity_logs")
    username = models.CharField(max_length=254, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    ip_masked = models.BooleanField(default=False)
    forwarded_for = models.CharField(max_length=300, blank=True, help_text="Raw X-Forwarded-For (only from trusted proxies)")
    visitor_id = models.CharField(max_length=36, blank=True, db_index=True)
    session_id = models.CharField(max_length=36, blank=True)
    accept_language = models.CharField(max_length=100, blank=True)
    path = models.CharField(max_length=255, blank=True)
    method = models.CharField(max_length=8, blank=True)
    risk_flags = models.JSONField(default=list, blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]


class OrderAudit(GeoFields, DeviceFields):
    """Evidence captured when an order is placed (fraud checks, chargebacks, disputes)."""
    order = models.OneToOneField("Web.Order", on_delete=models.CASCADE, related_name="audit")
    created_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_masked = models.BooleanField(default=False)
    forwarded_for = models.CharField(max_length=300, blank=True)
    visitor_id = models.CharField(max_length=36, blank=True)
    session_id = models.CharField(max_length=36, blank=True)
    accept_language = models.CharField(max_length=100, blank=True)
    payment_method = models.CharField(max_length=40, blank=True)
    order_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    shipping_city = models.CharField(max_length=100, blank=True)
    terms_version = models.CharField(max_length=40, blank=True,
                                     help_text="Terms / privacy policy the customer agreed to at checkout")
    # Where the customer came from (last visit before the order / last shared link within 30 days)
    traffic_source = models.CharField(max_length=12, blank=True, db_index=True)
    social_network = models.CharField(max_length=20, blank=True, db_index=True)
    share_link = models.ForeignKey("ShareLink", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="order_audits")
    risk_flags = models.JSONField(default=list, blank=True)
    details = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Audit for order {self.order_id}"


class ShareLink(models.Model):
    """One "Share" click on the shop (product page share menu). The shared address carries
    ?sh=<token>, so the visits, carts, checkouts and orders it brings are counted here."""
    NETWORKS = [("whatsapp", "WhatsApp"), ("facebook", "Facebook"), ("messenger", "Messenger"),
                ("instagram", "Instagram"), ("tiktok", "TikTok"), ("x", "X / Twitter"), ("pinterest", "Pinterest"),
                ("telegram", "Telegram"), ("email", "E-mail"), ("copy", "Copied link"), ("native", "Phone share menu"),
                ("other", "Other")]
    token = models.CharField(max_length=16, unique=True)
    network = models.CharField(max_length=12, choices=NETWORKS, default="other", db_index=True)
    product = models.ForeignKey("products.Product", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="share_links")
    page_url = models.CharField(max_length=500, blank=True)
    visitor_id = models.CharField(max_length=36, blank=True, db_index=True, help_text="Who shared (browser id)")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # Results (updated as they happen)
    clicks = models.PositiveIntegerField(default=0, help_text="Visits that opened the shared link")
    add_to_carts = models.PositiveIntegerField(default=0)
    checkouts = models.PositiveIntegerField(default=0)
    orders = models.PositiveIntegerField(default=0)
    revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    last_click_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_network_display()} share {self.token}"
