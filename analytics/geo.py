"""IP -> approximate location, cached in VisitorLocation so each IP is looked up at most once
per AnalyticsSettings.geo_cache_days. Lookups run in Celery (never during a page request).

IP geolocation is approximate: it usually finds the internet provider's city, sometimes only
the country, and mobile data can show another city entirely. Never treat it as an address.
"""
import logging
from datetime import timedelta

import requests
from django.utils import timezone

from . import ip as iputil
from .models import AnalyticsSettings, VisitorLocation

log = logging.getLogger("analytics")
TIMEOUT = 6


def _ipapi(ip, s):
    r = requests.get(f"https://ipapi.co/{ip}/json/", timeout=TIMEOUT, headers={"User-Agent": "shop-analytics/1.0"})
    d = r.json()
    if r.status_code != 200 or d.get("error"):
        raise ValueError(d.get("reason") or f"HTTP {r.status_code}")
    return {"country": d.get("country_name", ""), "country_code": d.get("country_code", ""),
            "region": d.get("region", ""), "city": d.get("city", ""), "latitude": d.get("latitude"),
            "longitude": d.get("longitude"), "timezone": d.get("timezone", ""), "isp": d.get("org", "")}


def _ipinfo(ip, s):
    params = {"token": s.geo_token} if s.geo_token else {}
    r = requests.get(f"https://ipinfo.io/{ip}/json", params=params, timeout=TIMEOUT)
    d = r.json()
    if r.status_code != 200 or d.get("bogon"):
        raise ValueError(str(d.get("error") or f"HTTP {r.status_code}"))
    lat, lon = (d.get("loc") or ",").split(",") if d.get("loc") else (None, None)
    return {"country": d.get("country", ""), "country_code": d.get("country", ""), "region": d.get("region", ""),
            "city": d.get("city", ""), "latitude": float(lat) if lat else None,
            "longitude": float(lon) if lon else None, "timezone": d.get("timezone", ""), "isp": d.get("org", "")}


def _ipapicom(ip, s):
    r = requests.get(f"http://ip-api.com/json/{ip}", timeout=TIMEOUT,
                     params={"fields": "status,message,country,countryCode,regionName,city,lat,lon,timezone,isp"})
    d = r.json()
    if d.get("status") != "success":
        raise ValueError(d.get("message") or "lookup failed")
    return {"country": d.get("country", ""), "country_code": d.get("countryCode", ""),
            "region": d.get("regionName", ""), "city": d.get("city", ""), "latitude": d.get("lat"),
            "longitude": d.get("lon"), "timezone": d.get("timezone", ""), "isp": d.get("isp", "")}


PROVIDERS = {"ipapi": _ipapi, "ipinfo": _ipinfo, "ipapicom": _ipapicom}


def cached(ip):
    return VisitorLocation.objects.filter(ip_address=ip).first() if ip else None


def needs_lookup(loc, s=None):
    if loc is None:
        return True
    s = s or AnalyticsSettings.get()
    return loc.last_updated_at < timezone.now() - timedelta(days=max(1, s.geo_cache_days))


def locate(ip, force=False):
    """Return the VisitorLocation for an IP, looking it up if needed. Never raises."""
    if not ip:
        return None
    s = AnalyticsSettings.get()
    loc = cached(ip)
    if loc and not force and not needs_lookup(loc, s):
        return loc
    if not iputil.is_public(ip):
        loc, _ = VisitorLocation.objects.update_or_create(ip_address=ip, defaults={
            "is_private": True, "source": "local", "country": "", "city": "Local network"})
        return loc
    fn = PROVIDERS.get(s.geo_provider)
    if not fn:
        return loc
    try:
        data = fn(ip, s)
        data = {k: (v if v is not None else ("" if k not in ("latitude", "longitude") else None))
                for k, v in data.items()}
        data["country_code"] = (data.get("country_code") or "")[:2].upper()
        for k, n in (("country", 80), ("region", 100), ("city", 100), ("timezone", 60), ("isp", 150)):
            data[k] = (data.get(k) or "")[:n]
        loc, _ = VisitorLocation.objects.update_or_create(ip_address=ip, defaults={
            **data, "source": s.geo_provider, "lookup_failed": False, "is_private": False})
    except Exception as exc:  # network, quota, bad JSON
        log.info("IP lookup failed for %s: %s", iputil.mask(ip), exc)
        loc, _ = VisitorLocation.objects.update_or_create(ip_address=ip, defaults={
            "lookup_failed": True, "source": s.geo_provider})
    return loc


def apply_to_rows(ip, loc):
    """Copy a fresh location onto the sessions / logs that were saved before the lookup finished."""
    from .models import ActivityLog, OrderAudit, VisitorSession
    if not loc or loc.lookup_failed:
        return
    fields = {f: getattr(loc, f) for f in ("country", "country_code", "region", "city", "latitude", "longitude",
                                          "timezone")}
    for model in (VisitorSession, ActivityLog, OrderAudit):
        model.objects.filter(ip_address=ip, country_code="", city="").update(**fields)
