"""Ping search engines (IndexNow / Google Indexing API) when public pages change."""
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

DEDUPE_SECONDS = 600  # the same URL is sent at most once per 10 minutes


def _engines_on():
    from .models import SeoSettings
    s = SeoSettings.get()
    return (s.indexnow_enabled or s.google_indexing_enabled) and not s.hide_from_search_engines


def _queue(url, deleted):
    if not url or not cache.add(f"indexing:sent:{deleted}:{url}", 1, DEDUPE_SECONDS):
        return
    from .tasks import notify_search_engines
    transaction.on_commit(lambda: notify_search_engines.delay([url], deleted))


@receiver(post_save, sender="products.Product", dispatch_uid="storefront_product_indexing")
def product_changed(sender, instance, raw=False, **kwargs):
    if raw or not instance.slug:
        return
    try:
        if not _engines_on():
            return
        from . import seo
        public = seo.public_products().filter(pk=instance.pk).exists()
        _queue(seo.product_url(instance), deleted=not public)
    except Exception:  # never block saving a product
        import logging
        logging.getLogger("storefront.indexing").exception("Could not queue product for indexing")


@receiver(post_save, sender="UserPanel.BlogPost", dispatch_uid="storefront_post_indexing")
def post_changed(sender, instance, raw=False, **kwargs):
    if raw or not instance.slug:
        return
    try:
        if not _engines_on():
            return
        from . import seo
        public = seo.public_posts().filter(pk=instance.pk).exists()
        _queue(seo.post_url(instance), deleted=not public)
    except Exception:
        import logging
        logging.getLogger("storefront.indexing").exception("Could not queue post for indexing")


@receiver(post_save, sender="products.Product", dispatch_uid="storefront_product_merchant")
def product_merchant_sync(sender, instance, raw=False, **kwargs):
    """Keep Google Merchant Center in step with the shop (Merchant API, when switched on)."""
    if raw:
        return
    try:
        from .models import SeoSettings
        s = SeoSettings.get()
        if not (s.merchant_api_enabled and s.merchant_auto_sync):
            return
        if not cache.add(f"merchant:queued:{instance.pk}", 1, 30):
            return  # several saves in a row (admin form + inlines) -> one sync
        from .tasks import merchant_sync_product
        pk = instance.pk
        transaction.on_commit(lambda: merchant_sync_product.apply_async(args=[pk], countdown=20))
    except Exception:
        import logging
        logging.getLogger("storefront.merchant").exception("Could not queue product for Merchant API")


# ---------------------------------------------------------------------------
# Meta Pixel / Conversions API: AddToCart and Purchase (the page events are in the template tag)
# ---------------------------------------------------------------------------
def _current_request():
    try:
        from analytics.tracking import info_or_none
        info = info_or_none() or {}
        return info.get("request")
    except Exception:
        return None


@receiver(post_save, sender="Web.CartItem", dispatch_uid="storefront_meta_add_to_cart")
def meta_add_to_cart(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    request = _current_request()
    if request is None:
        return
    try:
        from . import meta
        meta.track("AddToCart", request, meta.product_data(instance.product, instance.variant, instance.price,
                                                            instance.quantity))
    except Exception:
        import logging
        logging.getLogger("storefront.meta").exception("AddToCart event failed")


@receiver(post_save, sender="Web.Order", dispatch_uid="storefront_meta_purchase")
def meta_purchase(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    request = _current_request()
    if request is None:
        return
    order = instance

    def fire():  # after commit: the order items exist by then
        try:
            from . import meta
            meta.track("Purchase", request, meta.order_data(order), user=order.user,
                       address=getattr(order, "shipping_address", None))
        except Exception:
            import logging
            logging.getLogger("storefront.meta").exception("Purchase event failed")
    transaction.on_commit(fire)


# ---------------------------------------------------------------------------
# Sitemap cache: rebuilt on the next request after anything public changes
# ---------------------------------------------------------------------------
from django.db.models.signals import post_delete  # noqa: E402

SITEMAP_SOURCES = ("products.Product", "products.ProductImage", "products.Category", "products.Brand",
                   "UserPanel.BlogPost", "storefront.StorePage", "storefront.SeoSettings")


def _bust_sitemaps(sender, raw=False, **kwargs):
    if raw:
        return
    try:
        from .sitemaps import bust
        bust()
    except Exception:  # a cache outage must never block saving
        import logging
        logging.getLogger("storefront.sitemaps").exception("Could not refresh the sitemap cache")


for _model in SITEMAP_SOURCES:
    post_save.connect(_bust_sitemaps, sender=_model, dispatch_uid=f"sitemap_bust_save_{_model}")
    post_delete.connect(_bust_sitemaps, sender=_model, dispatch_uid=f"sitemap_bust_delete_{_model}")
