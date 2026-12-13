"""Cookie consent (banner in storefront/cookie_banner.html).

Categories
    necessary   sign-in, cart, checkout, security, the shop's own first-party visit statistics
                (no third party sees them) - always on
    analytics   Google Analytics 4
    marketing   Meta Pixel + Conversions API (and future TikTok / Google Ads tags)

Cookie `sz_consent`: "all" | "necessary" | "a1m0" style (analytics / marketing flags).

Modes (SEO settings > Cookie banner)
    opt_in   nothing third-party runs until the visitor accepts (GDPR style, recommended)
    notice   tags run unless the visitor declines (allowed for Pakistani visitors)
"""
COOKIE = "sz_consent"
MAX_AGE = 60 * 60 * 24 * 180          # ask again after 6 months
CATEGORIES = ("analytics", "marketing")

DEFAULT_TEXT = ("We use cookies to keep your cart and account working, and - with your permission - "
                "to measure visits and show relevant ads.")


def banner_settings():
    try:
        from .models import SeoSettings
        s = SeoSettings.get()
        return {"enabled": s.cookie_banner_enabled, "mode": s.cookie_consent_mode or "opt_in",
                "text": s.cookie_banner_text or DEFAULT_TEXT}
    except Exception:
        return {"enabled": True, "mode": "opt_in", "text": DEFAULT_TEXT}


def parse(value):
    """Cookie value -> {"analytics": bool, "marketing": bool} or None when no choice was made."""
    v = (value or "").strip().lower()
    if v == "all":
        return {"analytics": True, "marketing": True}
    if v == "necessary":
        return {"analytics": False, "marketing": False}
    if len(v) == 4 and v[0] == "a" and v[2] == "m" and v[1] in "01" and v[3] in "01":
        return {"analytics": v[1] == "1", "marketing": v[3] == "1"}
    return None


def choice(request):
    if request is None:
        return None
    return parse(getattr(request, "COOKIES", {}).get(COOKIE))


def allowed(request, category):
    """May third-party `category` tags run for this visitor?"""
    s = banner_settings()
    if not s["enabled"]:
        return True
    c = choice(request)
    if c is None:
        return s["mode"] == "notice"
    return bool(c.get(category))
