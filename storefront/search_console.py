"""Google Search Console API: organic clicks, impressions, CTR and position per page and per search phrase.

Uses the same service account JSON as the Google Indexing API (Marketing > SEO & search engines).
In Search Console: Settings > Users and permissions > Add user > the service account e-mail, permission
"Restricted" is enough. Then type the property in the SEO settings (sc-domain:shanzee.com).
Search Console data is 2-3 days behind, so the report covers the 28 days ending 3 days ago.
"""
import logging
from datetime import timedelta
from urllib.parse import quote

import requests
from django.utils import timezone

from .indexing import IndexingError, _google_token, parse_service_account
from .models import SearchConsoleReport, SeoSettings

log = logging.getLogger("storefront.search_console")

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
API = "https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
TIMEOUT = 20
DAYS = 28
LAG_DAYS = 3

HINTS = {
    403: "Google refused: add the service account e-mail as a user of this property in Search Console "
         "(Settings > Users and permissions), and check the property is typed exactly as it appears there.",
    404: "Search Console doesn't know this property. Use sc-domain:shanzee.com for a domain property or the "
         "exact https://... address for a URL-prefix property.",
    400: "Google didn't accept the request. Check the property name.",
}


def _row(r):
    return {"key": (r.get("keys") or [""])[0], "clicks": int(r.get("clicks", 0)),
            "impressions": int(r.get("impressions", 0)), "ctr": round(float(r.get("ctr", 0)) * 100, 2),
            "position": round(float(r.get("position", 0)), 1)}


def _query(token, prop, body):
    r = requests.post(API.format(site=quote(prop, safe="")), json=body, timeout=TIMEOUT,
                      headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        try:
            detail = r.json().get("error", {}).get("message", "")
        except ValueError:
            detail = r.text[:200]
        raise IndexingError(f"{HINTS.get(r.status_code, 'Search Console error')} ({r.status_code}: {detail})")
    return r.json().get("rows") or []


def fetch(today=None):
    """Download the report and save it. Returns the SearchConsoleReport (ok=False with a message on error)."""
    s = SeoSettings.get()
    end = (today or timezone.localdate()) - timedelta(days=LAG_DAYS)
    start = end - timedelta(days=DAYS - 1)
    report = SearchConsoleReport(start_date=start, end_date=end)
    try:
        prop = (s.search_console_property or "").strip()
        if not prop:
            raise IndexingError("Type the Search Console property in the SEO settings first.")
        if not s.google_service_account:
            raise IndexingError("Paste the Google service account JSON in the SEO settings first.")
        info = parse_service_account(s.google_service_account)
        token = _google_token(info, SCOPE)
        base = {"startDate": start.isoformat(), "endDate": end.isoformat(), "dataState": "final"}
        total_rows = _query(token, prop, dict(base))
        report.totals = _row(total_rows[0]) if total_rows else {"clicks": 0, "impressions": 0, "ctr": 0, "position": 0}
        report.totals.pop("key", None)
        report.pages = [_row(r) for r in _query(token, prop, dict(base, dimensions=["page"], rowLimit=1000))]
        report.queries = [_row(r) for r in _query(token, prop, dict(base, dimensions=["query"], rowLimit=250))]
        report.ok = True
    except IndexingError as e:
        report.message = str(e)
    except requests.RequestException:
        log.warning("search console unreachable", exc_info=True)
        report.message = "Couldn't reach Google. Try again in a few minutes."
    report.save()
    old = SearchConsoleReport.objects.values_list("pk", flat=True)[SearchConsoleReport.KEEP:]
    SearchConsoleReport.objects.filter(pk__in=list(old)).delete()
    return report


def by_path(report):
    """{"/product/x/": row} so admin pages can show the numbers next to each page."""
    from urllib.parse import urlsplit
    out = {}
    for r in (report.pages if report else []):
        out[urlsplit(r["key"]).path or "/"] = r
    return out
