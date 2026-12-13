"""Shared links and social networks.

Share menu (storefront/share_buttons.html) -> POST /a/share/ records a ShareLink, and the shared
address carries ?sh=<token>&utm_source=<network>&utm_medium=social&utm_campaign=share.

Someone opens the link -> the middleware counts a click and keeps the token for 30 days in the
`sz_sh` cookie. Add to cart, checkout and orders in that time are credited to the share.

`social_network()` names the social site a visit came from, using (in order) the shared link,
utm_source, the referrer and the in-app browser of Facebook / Instagram / TikTok... (those apps
often send no referrer, so without the user agent their visits look "direct").
"""
import logging
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.db.models import F
from django.utils import timezone

log = logging.getLogger("analytics")

COOKIE = "sz_sh"
COOKIE_AGE = 60 * 60 * 24 * 30
TOKEN_RE = re.compile(r"^[A-Za-z0-9]{8,16}$")
PARAM = "sh"

# network -> referrer domains (matched as the domain or a sub-domain)
REFERRERS = {
    "facebook": ("facebook.com", "fb.com", "fb.me", "fb.watch"),
    "messenger": ("messenger.com", "m.me"),
    "instagram": ("instagram.com", "ig.me"),
    "tiktok": ("tiktok.com",),
    "whatsapp": ("whatsapp.com", "wa.me"),
    "youtube": ("youtube.com", "youtu.be"),
    "x": ("twitter.com", "x.com", "t.co"),
    "pinterest": ("pinterest.com", "pin.it"),
    "linkedin": ("linkedin.com", "lnkd.in"),
    "snapchat": ("snapchat.com",),
    "reddit": ("reddit.com",),
    "threads": ("threads.net", "threads.com"),
    "telegram": ("t.me", "telegram.org", "telegram.me"),
}
# pinterest.co.uk, pinterest.de ...
REFERRER_PATTERNS = {"pinterest": re.compile(r"(^|\.)pinterest\.[a-z.]{2,6}$")}

# in-app browsers: (network, regex on the user agent). Order matters (Messenger before Facebook).
APP_UA = [
    ("instagram", re.compile(r"Instagram", re.I)),
    ("messenger", re.compile(r"FBAN/Messenger|MessengerForiOS|MessengerLite|Orca-Android", re.I)),
    ("facebook", re.compile(r"FBAN|FBAV|FB_IAB|FBIOS|FB4A|\[FB", re.I)),
    ("tiktok", re.compile(r"musical_ly|BytedanceWebview|TikTok|trill_", re.I)),
    ("snapchat", re.compile(r"Snapchat", re.I)),
    ("pinterest", re.compile(r"Pinterest", re.I)),
    ("linkedin", re.compile(r"LinkedInApp", re.I)),
    ("x", re.compile(r"Twitter for|TwitterAndroid", re.I)),
    ("telegram", re.compile(r"Telegram", re.I)),
]

# utm_source values -> network
UTM = {
    "whatsapp": "whatsapp", "wa": "whatsapp", "facebook": "facebook", "fb": "facebook", "meta": "facebook",
    "messenger": "messenger", "instagram": "instagram", "ig": "instagram", "insta": "instagram",
    "tiktok": "tiktok", "tt": "tiktok", "youtube": "youtube", "yt": "youtube", "twitter": "x", "x": "x",
    "pinterest": "pinterest", "linkedin": "linkedin", "snapchat": "snapchat", "telegram": "telegram",
    "threads": "threads", "reddit": "reddit",
}
SHARE_NETWORKS = {"whatsapp", "facebook", "messenger", "instagram", "tiktok", "x", "pinterest", "telegram",
                  "email", "copy", "native", "other"}
PAID_MEDIUMS = {"cpc", "ppc", "paid", "paidsocial", "paid_social", "paid-social", "ads", "ad", "display", "cpm"}


def _host_matches(host, domains):
    return any(host == d or host.endswith("." + d) for d in domains)


def network_from_referrer(referrer):
    host = urlsplit(referrer or "").netloc.lower().split(":")[0]
    if not host:
        return ""
    for net, domains in REFERRERS.items():
        if _host_matches(host, domains):
            return net
    for net, rx in REFERRER_PATTERNS.items():
        if rx.search(host):
            return net
    return ""


def network_from_ua(ua):
    for net, rx in APP_UA:
        if ua and rx.search(ua):
            return net
    return ""


def network_from_utm(source):
    s = (source or "").strip().lower()
    if not s:
        return ""
    if s in UTM:
        return UTM[s]
    for key, net in UTM.items():
        if len(key) > 3 and key in s:        # "facebook_ads", "instagram-story"...
            return net
    return ""


def social_network(referrer="", utm_source="", ua="", share=None):
    if share is not None and share.network in REFERRERS:
        return share.network
    return network_from_utm(utm_source) or network_from_referrer(referrer) or network_from_ua(ua)


def is_paid(utm_medium):
    return (utm_medium or "").strip().lower() in PAID_MEDIUMS


# ---------------------------------------------------------------------------
# Share links
# ---------------------------------------------------------------------------
def valid_token(token):
    return bool(token and TOKEN_RE.match(token))


def from_token(token, network_hint=""):
    """The ShareLink for a token; created when the share beacon was lost (ad blocker, offline)."""
    from .models import ShareLink
    if not valid_token(token):
        return None
    link = ShareLink.objects.filter(token=token).first()
    if link is None:
        net = network_from_utm(network_hint) or (network_hint if network_hint in SHARE_NETWORKS else "other")
        link, _ = ShareLink.objects.get_or_create(token=token, defaults={"network": net})
    return link


def on_request(request, info):
    """Middleware, before the view: a shared link was opened -> count the click once per browser."""
    token = (request.GET.get(PARAM) or "").strip() if request.method == "GET" else ""
    cookie = (request.COOKIES.get(COOKIE) or "").strip()
    info["share_token"] = cookie if valid_token(cookie) else ""
    if not valid_token(token) or info.get("is_bot"):
        return
    link = from_token(token, request.GET.get("utm_source", ""))
    if link is None:
        return
    info["share_token"] = token
    info["share_obj"] = link
    if cookie != token:
        info["share_cookie"] = token
        if not (link.visitor_id and link.visitor_id == info.get("visitor_id")):   # not the sharer's own click
            type(link).objects.filter(pk=link.pk).update(clicks=F("clicks") + 1, last_click_at=timezone.now())


def current(info):
    """ShareLink credited for this request (opened now or within 30 days), or None."""
    if not info:
        return None
    if "share_obj" in info:
        return info["share_obj"]
    token = info.get("share_token")
    if token is None:                              # request didn't pass through the middleware
        req = info.get("request")
        token = (req.COOKIES.get(COOKIE) or "") if req is not None else ""
    link = None
    if valid_token(token):
        from .models import ShareLink
        link = ShareLink.objects.filter(token=token, created_at__gte=timezone.now() - timedelta(days=90)).first()
        if link is not None and link.visitor_id and link.visitor_id == info.get("visitor_id"):
            link = None                            # the sharer buying through their own link
    info["share_obj"] = link
    return link


def bump(info, field, amount=1, once_key=None):
    """Credit an add to cart / checkout / order to the share (once per visit for checkouts)."""
    link = current(info)
    if link is None:
        return None
    req = info.get("request")
    if once_key and req is not None and hasattr(req, "session"):
        key = f"sh_{once_key}_{link.pk}"
        if req.session.get(key):
            return link
        req.session[key] = 1
    type(link).objects.filter(pk=link.pk).update(**{field: F(field) + amount})
    return link
