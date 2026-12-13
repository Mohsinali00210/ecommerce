"""Broken link checker.

Opens every public page in-process (no traffic through the internet, no analytics visit recorded), reads
its links and images and checks that each one works:

* shop pages and links       -> answer 200 (redirects are followed, up to 5 steps)
* /media/ and /static/ files -> exist in storage
* other websites (optional)  -> answer below 400

Results are kept in LinkCheckRun and shown in Admin > Marketing > SEO > Broken links.
"""
import logging
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from django.conf import settings
from django.utils import timezone

from . import seo

log = logging.getLogger("storefront.linkcheck")

USER_AGENT = "ShanZeeLinkChecker/1.0 (bot; internal)"
SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "whatsapp:", "sms:", "viber:", "fb-messenger:", "#")
# Pages that need a login or change something: linked from the shop but not crawled (a login redirect is fine).
NO_CRAWL_PREFIXES = seo.PRIVATE_PREFIXES + ("/MyCart/", "/CheckoutPage/", "/Orders/", "/orderdetail/", "/Wishlist/",
                                            "/user-", "/edit-profile/", "/change-password/", "/notifications/",
                                            "/all-notifications/", "/wallet/", "/transactions/", "/web",
                                            "/a/", "/logout", "/accounts/logout")
MAX_REDIRECTS = 5


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.images = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            if "nofollow" not in (a.get("rel") or "") or a["href"].startswith("/"):
                self.links.append(a["href"].strip())
        elif tag == "img":
            src = a.get("src") or a.get("data-src")
            if src:
                self.images.append(src.strip())
        elif tag == "source" and a.get("srcset"):
            self.images += [p.strip().split(" ")[0] for p in a["srcset"].split(",") if p.strip()]


def _host():
    from django.http.request import validate_host
    host = urlsplit(seo.site_url()).netloc
    hosts = list(settings.ALLOWED_HOSTS)
    if host and validate_host(host, hosts):
        return host
    for h in hosts:
        if h not in ("*",) and not h.startswith("."):
            return h
    return "localhost"


def _normalize(href, base, own_hosts):
    """Absolute or relative link -> ('internal', '/path?query') / ('external', url) / None (skip)."""
    if not href or href.lower().startswith(SKIP_SCHEMES) or "{{" in href or "{%" in href:
        return None
    url = urljoin(base, href)
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https", ""):
        return None
    if parts.netloc and parts.netloc.lower() not in own_hosts:
        return ("external", url.split("#")[0])
    path = parts.path or "/"
    # tracking parameters never change the page
    from urllib.parse import parse_qsl, urlencode
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in seo.TRACKING_PARAMS]
    return ("internal", path + (f"?{urlencode(query)}" if query else ""))


def _file_exists(path):
    """/media/... and /static/... are checked in storage (the app server doesn't serve them)."""
    from django.contrib.staticfiles import finders
    from django.contrib.staticfiles.storage import staticfiles_storage
    from django.core.files.storage import default_storage
    path = unquote(path.split("?")[0])
    media, static = settings.MEDIA_URL, settings.STATIC_URL
    if media and path.startswith(media):
        return default_storage.exists(path[len(media):])
    name = path[len(static):] if static and path.startswith(static) else None
    if name is None:
        return None
    try:
        if staticfiles_storage.exists(name):
            return True
    except Exception:
        pass
    return bool(finders.find(name))


def _is_file(path):
    return path.startswith((settings.MEDIA_URL or "/media/", settings.STATIC_URL or "/static/"))


def _crawlable(path):
    """Shop pages whose links are read: no login pages, no filter / sort combinations (only ?page=)."""
    p = urlsplit(path)
    if p.path.startswith(NO_CRAWL_PREFIXES) or _is_file(p.path):
        return False
    keys = {k.split("=")[0] for k in p.query.split("&") if k}
    return keys <= {"page"}


def seed_paths():
    """Home page + every address in the sitemap."""
    from .sitemaps import SITEMAPS
    paths = ["/"]
    for cls in SITEMAPS.values():
        sm = cls()
        try:
            for item in sm.items():
                loc = sm.location(item) if callable(getattr(sm, "location", None)) else item.get_absolute_url()
                if loc:
                    paths.append(loc)
        except Exception:
            log.exception("could not read sitemap section %s", cls.__name__)
    return list(dict.fromkeys(paths))


def _check_external(url):
    import requests
    try:
        r = requests.head(url, timeout=8, allow_redirects=True, headers={"User-Agent": USER_AGENT})
        if r.status_code in (403, 405, 429) or r.status_code >= 500:
            r = requests.get(url, timeout=10, allow_redirects=True, stream=True, headers={"User-Agent": USER_AGENT})
            r.close()
        # social sites often refuse bots (403/429): only "gone" answers count as broken
        return r.status_code if r.status_code in (404, 410) or r.status_code >= 500 else 200
    except requests.RequestException:
        return 0   # unreachable


def run(max_pages=3000, max_links=20000, external=False, started_by="", run_obj=None, progress=None):
    """Crawl the shop and save a LinkCheckRun. Returns the run."""
    from django.test import Client

    from .models import LinkCheckRun
    run_obj = run_obj or LinkCheckRun.objects.create(started_by=started_by[:150])
    host = _host()
    own_hosts = {host.lower(), urlsplit(seo.site_url()).netloc.lower(), "www." + host.lower()} - {""}
    base = f"https://{host}"
    client = Client(HTTP_HOST=host, HTTP_USER_AGENT=USER_AGENT, raise_request_exception=False)

    status_cache = {}          # internal path -> final status
    found_on = defaultdict(list)
    kinds = {}
    queue = seed_paths()
    queued = set(queue)
    pages = 0

    def status_of(path):
        if path in status_cache:
            return status_cache[path]
        current, status = path, 0
        for _ in range(MAX_REDIRECTS + 1):
            resp = client.get(current, secure=True, follow=False)
            status = resp.status_code
            if status in (301, 302, 303, 307, 308):
                loc = resp.get("Location", "")
                nxt = _normalize(loc, base + current, own_hosts)
                if not nxt or nxt[0] == "external":
                    status = 200          # sent to another site / login: not broken
                    break
                current = nxt[1]
                if urlsplit(current).path.startswith(NO_CRAWL_PREFIXES):
                    status = 200          # e.g. login page for a customer-only link
                    break
                continue
            break
        status_cache[path] = status
        return status, resp

    try:
        while queue and pages < max_pages and len(status_cache) < max_links:
            path = queue.pop(0)
            result = status_of(path)
            status, resp = result if isinstance(result, tuple) else (result, None)
            kinds.setdefault(path, "page")
            if status != 200 or resp is None or "text/html" not in resp.get("Content-Type", ""):
                continue
            pages += 1
            parser = _Links()
            try:
                parser.feed(resp.content.decode(resp.charset or "utf-8", errors="replace"))
            except Exception:
                continue
            for href, kind in [(h, "page") for h in parser.links] + [(s, "image") for s in parser.images]:
                n = _normalize(href, base + path, own_hosts)
                if not n:
                    continue
                where, target = n
                if where == "external":
                    if external:
                        kinds.setdefault(target, "external")
                        if len(found_on[target]) < 5 and path not in found_on[target]:
                            found_on[target].append(path)
                    continue
                if len(found_on[target]) < 5 and path not in found_on[target]:
                    found_on[target].append(path)
                if _is_file(target):
                    kinds.setdefault(target, "image" if kind == "image" else "file")
                    continue
                kinds.setdefault(target, "page")
                if target not in queued:
                    queued.add(target)
                    if _crawlable(target):
                        queue.append(target)
                    else:
                        status_of(target)            # just check it answers
            if progress and pages % 50 == 0:
                progress(pages)

        broken = []
        for target, kind in kinds.items():
            if kind in ("image", "file"):
                ok = _file_exists(target)
                status = 200 if ok or ok is None else 404
            elif kind == "external":
                status = _check_external(target)
            else:
                if target not in status_cache:
                    continue       # crawl stopped at the limit before this one
                status = status_cache[target]
                status = status[0] if isinstance(status, tuple) else status
            if status >= 400 or status == 0:
                broken.append({"url": target, "status": status, "kind": kind, "found_on": found_on.get(target, [])})
        broken.sort(key=lambda b: (-len(b["found_on"]), b["url"]))
        run_obj.broken = broken[:2000]
        run_obj.pages_checked = pages
        run_obj.links_checked = len(kinds)
        run_obj.status = "done"
        if queue:
            run_obj.note = f"Stopped at the limit of {max_pages} pages / {max_links} links."
    except Exception as exc:
        log.exception("link check failed")
        run_obj.status, run_obj.note = "failed", str(exc)[:250]
    run_obj.finished_at = timezone.now()
    run_obj.save()
    for old in LinkCheckRun.objects.order_by("-started_at")[LinkCheckRun.KEEP:]:
        old.delete()
    return run_obj


def busy():
    """A run started in the last few hours that hasn't finished."""
    from datetime import timedelta

    from .models import LinkCheckRun
    since = timezone.now() - timedelta(hours=LinkCheckRun.STALE_HOURS)
    return LinkCheckRun.objects.filter(status="running", started_at__gte=since).exists()
