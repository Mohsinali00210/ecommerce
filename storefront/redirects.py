"""301 redirects for moved pages and 410 for removed ones.

* When the address (slug) of a product, category, brand or blog post changes, the old address is
  saved as a 301 redirect automatically, so old links, Google results and shared posts keep working.
* RedirectMiddleware only acts on a "page not found" answer, so a redirect can never hide a live page.
* A deleted product answers 410 "gone" (Google drops it faster than a 404), unless a redirect for it
  was set up by hand.
"""
import logging
import re

from django.db.models import F
from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.http import HttpResponseGone, HttpResponsePermanentRedirect, HttpResponseRedirect
from django.template.loader import render_to_string
from django.utils import timezone

log = logging.getLogger("storefront.redirects")

SKIP_PREFIXES = ("/static/", "/media/", "/admin", "/Adminpanel/", "/api/", "/a/")
PRODUCT_PATH = re.compile(r"^/product/(?P<slug>[^/]+)/?$")
JUNK = re.compile(r"(\.(php\d?|asp|aspx|jsp|cgi|env|git|sql|bak|ini|log|xml\.gz|map)$)|wp-|wordpress|phpmyadmin|"
                  r"/\.|xmlrpc|/cgi-bin|/vendor/|/owa/|/boaform|/actuator|favicon|apple-touch-icon", re.I)


def _lookup(request):
    from .models import Redirect
    table = Redirect.table()
    if not table:
        return None
    path = request.path
    full = request.get_full_path()
    candidates = [full, path]
    # also match with/without the trailing slash
    candidates.append(path[:-1] if path.endswith("/") and len(path) > 1 else path + "/")
    for c in candidates:
        hit = table.get(c)
        if hit:
            return c, hit
    return None


def _gone(request):
    try:
        html = render_to_string("storefront/gone.html", {"seo_noindex": True}, request=request)
    except Exception:
        html = "<h1>This page is no longer available</h1><p><a href='/'>Go to the shop</a></p>"
    return HttpResponseGone(html)


def _deleted_product(path):
    m = PRODUCT_PATH.match(path)
    if not m:
        return False
    from products.models import Product
    slug = m.group("slug")
    return (Product.objects.filter(slug=slug, is_deleted=True).exists()
            and not Product.objects.filter(slug=slug, is_deleted=False).exists())


class RedirectMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code != 404 or request.method not in ("GET", "HEAD"):
            return response
        if request.path.startswith(SKIP_PREFIXES):
            return response
        try:
            found = _lookup(request)
            if found:
                key, (new, status, pk) = found
                from .models import Redirect
                Redirect.objects.filter(pk=pk).update(hits=F("hits") + 1, last_hit_at=timezone.now())
                if status == 410:
                    return _gone(request)
                if new and request.GET and "?" not in new and "?" not in key:
                    new = f"{new}?{request.GET.urlencode()}"      # keep ?page=2, utm_... on the new address
                return (HttpResponsePermanentRedirect if status == 301 else HttpResponseRedirect)(new)
            if _deleted_product(request.path):
                return _gone(request)
            log_not_found(request)
        except Exception:  # never turn a 404 into a 500
            log.exception("redirect lookup failed for %s", request.path)
        return response


def log_not_found(request):
    path = request.get_full_path()[:500]
    if len(path) > 300 or JUNK.search(request.path):
        return
    info = getattr(request, "analytics", None) or {}
    if info.get("is_bot") and "googlebot" not in request.META.get("HTTP_USER_AGENT", "").lower():
        return
    from .models import NotFoundLog
    ref = request.META.get("HTTP_REFERER", "")[:500]
    updated = NotFoundLog.objects.filter(path=path).update(
        hits=F("hits") + 1, last_seen=timezone.now(), **({"referrer": ref} if ref else {}))
    if not updated and NotFoundLog.objects.count() < NotFoundLog.MAX_ROWS:
        NotFoundLog.objects.get_or_create(path=path, defaults={"referrer": ref})


# ---------------------------------------------------------------------------
# Automatic 301 when an address changes
# ---------------------------------------------------------------------------
def _slug_changed(sender, instance, kind):
    if not instance.pk or not instance.slug:
        return
    old = sender._default_manager.filter(pk=instance.pk).values_list("slug", flat=True).first()
    if not old or old == instance.slug:
        return
    from . import seo_defaults
    from .models import Redirect
    old_url = seo_defaults.public_url(None, kind, old)
    new_url = seo_defaults.public_url(None, kind, instance.slug)
    if old_url and new_url:
        Redirect.add_move(old_url, new_url, note=f"{kind} #{instance.pk} address changed")
        log.info("redirect %s -> %s", old_url, new_url)


@receiver(pre_save, sender="products.Product", dispatch_uid="seo_redirect_product")
def product_slug(sender, instance, raw=False, **kw):
    if not raw:
        _slug_changed(sender, instance, "product")


@receiver(pre_save, sender="products.Category", dispatch_uid="seo_redirect_category")
def category_slug(sender, instance, raw=False, **kw):
    if not raw:
        _slug_changed(sender, instance, "category")


@receiver(pre_save, sender="products.Brand", dispatch_uid="seo_redirect_brand")
def brand_slug(sender, instance, raw=False, **kw):
    if not raw:
        _slug_changed(sender, instance, "brand")


@receiver(pre_save, sender="UserPanel.BlogPost", dispatch_uid="seo_redirect_post")
def post_slug(sender, instance, raw=False, **kw):
    if not raw:
        _slug_changed(sender, instance, "post")
