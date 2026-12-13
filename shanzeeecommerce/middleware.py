"""Site-wide middleware."""
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponsePermanentRedirect


class CanonicalHostMiddleware:
    """https://www.shanzee.com/x and http://www.shanzee.com/x -> https://shanzee.com/x in ONE 301,
    so search engines index a single address. Only the www. variant of the canonical host is
    redirected (localhost, server IPs and health checks are untouched). Off when DEBUG is on."""

    def __init__(self, get_response):
        self.get_response = get_response
        site = urlsplit(getattr(settings, "SITE_URL", "") or "")
        self.host = (getattr(settings, "CANONICAL_HOST", "") or site.hostname or "").lower()
        self.scheme = site.scheme or "https"
        self.enabled = bool(self.host and not settings.DEBUG and getattr(settings, "CANONICAL_HOST_REDIRECT", True))

    def __call__(self, request):
        if self.enabled:
            # Raw Host header (get_host() would reject www. if it isn't in ALLOWED_HOSTS)
            raw = (request.META.get("HTTP_X_FORWARDED_HOST") if settings.USE_X_FORWARDED_HOST else None) \
                or request.META.get("HTTP_HOST", "")
            host = raw.split(",")[0].strip().lower().rsplit(":", 1)[0] if raw else ""
            if host == "www." + self.host:
                return HttpResponsePermanentRedirect(f"{self.scheme}://{self.host}{request.get_full_path()}")
        return self.get_response(request)
