"""Admin > Analytics pages. Every report accepts ?range= / ?start=&end=&group= and
?format=csv (download) or ?format=print (printable page: use the browser's "Save as PDF").

Access (accounts/rbac.py): reports need view_dashboard; IP history, the activity log and order
audits need view_visitor_ips; privacy settings need manage_settings.
"""
import csv
import json

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts import rbac
from accounts.error_logging import security_event

from . import ip as iputil
from . import reports
from .models import ActivityLog, AnalyticsSettings, OrderAudit, PageView, VisitorLocation, VisitorSession


def _can_see_ips(user):
    return rbac.has_admin_perm(user, "view_visitor_ips")


def _base(request, r, **extra):
    return {"r": r, "presets": reports.PRESETS, "groups": list(reports.GROUPS), "full_ip": _can_see_ips(request.user),
            "printing": request.GET.get("format") == "print", "settings": AnalyticsSettings.get(), **extra}


def _csv(name, header, rows):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{name}-{timezone.localdate():%Y%m%d}.csv"'
    resp.write("﻿")  # Excel opens UTF-8 correctly
    w = csv.writer(resp)
    w.writerow(header)
    for row in rows:
        w.writerow(["" if v is None else v for v in row])
    return resp


def _hms(secs):
    secs = int(secs or 0)
    return f"{secs // 60}m {secs % 60:02d}s" if secs >= 60 else f"{secs}s"


# ---------------------------------------------------------------------------
def visitors(request):
    r = reports.parse_range(request)
    data = {"o": reports.overview(r), "series": reports.traffic_series(r),
            "devices": reports.breakdown(r, "device"), "browsers": reports.breakdown(r, "browser"),
            "systems": reports.breakdown(r, "operating_system"), "sources": reports.breakdown(r, "traffic_source"),
            "languages": reports.breakdown(r, "accept_language", 8)}
    if request.GET.get("format") == "csv":
        return _csv("visitors", ["Period", "Visits", "Unique visitors", "Page views"],
                    [(x["label"], x["visits"], x["unique"], x["views"]) for x in data["series"]])
    data["chart"] = json.dumps({
        "labels": [x["label"] for x in data["series"]], "visits": [x["visits"] for x in data["series"]],
        "unique": [x["unique"] for x in data["series"]], "views": [x["views"] for x in data["series"]],
        "devices": [[x["label"], x["n"]] for x in data["devices"]],
        "sources": [[x["label"], x["n"]] for x in data["sources"]]})
    return render(request, "analytics/visitors.html", _base(request, r, tab="visitors", **data))


def products(request):
    r = reports.parse_range(request)
    order = request.GET.get("order", "-views")
    allowed = {"-views", "-viewers", "-clicks", "-carts", "-purchases", "-avg_time", "-conversion", "views"}
    if order not in allowed or order == "-conversion":
        order = "-views"
    table = reports.product_table(r, order)
    if request.GET.get("sort") == "conversion":
        table.sort(key=lambda x: x["conversion"], reverse=True)
    if request.GET.get("format") == "csv":
        if request.GET.get("table") == "variants":
            return _csv("product-variants", ["Product", "SKU", "Size", "Color", "Price", "Views", "Add to cart",
                                             "Purchases"],
                        [(x["product__name"], x["sku"], x["size"], x["color"], x["price"], x["views"], x["carts"],
                          x["purchases"]) for x in reports.variant_table(r)])
        return _csv("products", ["Product", "SKU", "Views", "Unique viewers", "Clicks", "Variant views",
                                 "Avg time (s)", "Add to cart", "Wishlist", "Checkout", "Purchases", "Units",
                                 "Cart rate %", "Conversion %"],
                    [(x["product__name"], x["product__sku"], x["views"], x["viewers"], x["clicks"],
                      x["variant_views"], x["avg_time"], x["carts"], x["wishlists"], x["checkouts"], x["purchases"],
                      x["units"], x["cart_rate"], x["conversion"]) for x in table])
    top = table[:10]
    return render(request, "analytics/products.html", _base(
        request, r, tab="products", table=table, top=top, least=reports.least_viewed(r),
        trending=reports.trending(r), variants=reports.variant_table(r, 100), funnel=reports.funnel(r),
        chart=json.dumps({"labels": [x["product__name"][:30] for x in top], "views": [x["views"] for x in top],
                          "viewers": [x["viewers"] for x in top]})))


def pages(request):
    r = reports.parse_range(request)
    table = reports.page_table(r)
    if request.GET.get("format") == "csv":
        return _csv("pages", ["Page", "Title", "Views", "Visitors", "Avg time (s)", "Entries", "Exits", "Exit rate %"],
                    [(x["page_url"], x["title"], x["views"], x["visitors"], x["avg_time"], x["entries"], x["exits"],
                      x["exit_rate"]) for x in table])
    low = sorted([x for x in table if x["views"] >= 3], key=lambda x: (x["avg_time"], -x["exit_rate"]))[:10]
    return render(request, "analytics/pages.html", _base(
        request, r, tab="pages", table=table[:100], low=low, landing=reports.landing_pages(r),
        exits=reports.exit_pages(r), paths=reports.navigation_paths(r)))


def geography(request):
    r = reports.parse_range(request)
    g = reports.geo(r)
    if request.GET.get("format") == "csv":
        return _csv("visitor-locations", ["Country", "Region", "City", "Visits", "Visitors"],
                    [(x["country_code"], x["region"], x["city"], x["n"], x["visitors"]) for x in g["cities"]])
    return render(request, "analytics/geo.html", _base(request, r, tab="geo", g=g,
                                                        points=json.dumps(reports.map_points(r))))


# ---------------------------------------------------------------------------
# Restricted: IP history, activity log, order audits
# ---------------------------------------------------------------------------
def ips(request):
    r = reports.parse_range(request)
    q = request.GET.get("q", "").strip()[:60]
    rows = reports.ip_table(r, q)
    full = _can_see_ips(request.user)
    if request.GET.get("format") == "csv":
        security_event("analytics_ip_export", request, severity="WARNING", rows=len(rows))
        return _csv("visitor-ips", ["IP", "Sessions", "Visitors", "Accounts", "Page views", "Country", "City",
                                    "First seen", "Last seen"],
                    [(iputil.display(x["ip_address"], full), x["sessions"], x["visitors"], x["users"], x["views"],
                      x["country"], x["city"], x["first"], x["last"]) for x in rows])
    return render(request, "analytics/ips.html", _base(request, r, tab="ips", rows=rows, q=q))


def ip_detail(request, ip):
    parsed = iputil.parse(ip)
    if parsed is None:
        return redirect("analytics_ips")
    ip = str(parsed)
    security_event("analytics_ip_viewed", request, severity="INFO", ip=iputil.mask(ip))
    sessions = VisitorSession.objects.filter(ip_address=ip).select_related("user").order_by("-started_at")
    return render(request, "analytics/ip_detail.html", _base(
        request, reports.parse_range(request), tab="ips", ip=ip, loc=VisitorLocation.objects.filter(ip_address=ip).first(),
        sessions=Paginator(sessions, 50).get_page(request.GET.get("page")),
        activity=ActivityLog.objects.filter(ip_address=ip).select_related("user")[:100],
        audits=OrderAudit.objects.filter(ip_address=ip).select_related("order")[:50],
        users=sessions.exclude(user=None).values("user__email").annotate(n=Count("id")).order_by("-n")[:20]))


def session_detail(request, session_id):
    sess = get_object_or_404(VisitorSession.objects.select_related("user"), session_id=session_id)
    return render(request, "analytics/session_detail.html", _base(
        request, reports.parse_range(request), tab="ips", s=sess, views=sess.views.order_by("entered_at"),
        events=sess.product_events.select_related("product", "variant").order_by("event_timestamp")))


def activity(request):
    r = reports.parse_range(request)
    qs = ActivityLog.objects.filter(created_at__range=(r.start_dt, r.end_dt)).select_related("user")
    action, q, flagged = request.GET.get("action", ""), request.GET.get("q", "").strip()[:80], request.GET.get("flagged")
    if action:
        qs = qs.filter(action=action)
    if flagged:
        qs = qs.exclude(risk_flags=[])
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(user__email__icontains=q) | Q(ip_address__startswith=q)
                       | Q(city__icontains=q) | Q(visitor_id=q))
    full = _can_see_ips(request.user)
    if request.GET.get("format") == "csv":
        security_event("analytics_activity_export", request, severity="WARNING")
        return _csv("activity", ["When", "Action", "User", "IP", "Country", "City", "Device", "Browser", "OS",
                                 "Flags", "Details"],
                    [(a.created_at, a.action, a.username, iputil.display(a.ip_address, full), a.country_code, a.city,
                      a.device, a.browser, a.operating_system, " ".join(a.risk_flags), json.dumps(a.details))
                     for a in qs[:20000]])
    return render(request, "analytics/activity.html", _base(
        request, r, tab="activity", page=Paginator(qs, 50).get_page(request.GET.get("page")),
        summary=reports.activity_summary(r), f_action=action, q=q, flagged=flagged,
        actions=ActivityLog.objects.values_list("action", flat=True).distinct().order_by("action")))


def order_audits(request):
    r = reports.parse_range(request)
    qs = OrderAudit.objects.filter(created_at__range=(r.start_dt, r.end_dt)).select_related("order", "order__user")
    q = request.GET.get("q", "").strip()[:60]
    if q:
        qs = qs.filter(Q(order__order_number__icontains=q) | Q(ip_address__startswith=q)
                       | Q(order__user__email__icontains=q))
    if request.GET.get("flagged"):
        qs = qs.exclude(risk_flags=[])
    full = _can_see_ips(request.user)
    if request.GET.get("format") == "csv":
        security_event("analytics_order_audit_export", request, severity="WARNING")
        return _csv("order-audits", ["Order", "Placed", "Customer", "Total", "Payment", "IP", "Country", "City",
                                     "Shipping city", "Device", "Browser", "OS", "Language", "Flags"],
                    [(a.order.order_number, a.created_at, getattr(a.order.user, "email", ""), a.order_total,
                      a.payment_method, iputil.display(a.ip_address, full), a.country_code, a.city, a.shipping_city,
                      a.device, a.browser, a.operating_system, a.accept_language, " ".join(a.risk_flags))
                     for a in qs[:20000]])
    return render(request, "analytics/orders.html", _base(
        request, r, tab="orders", page=Paginator(qs, 50).get_page(request.GET.get("page")), q=q,
        flagged=request.GET.get("flagged")))


# ---------------------------------------------------------------------------
# Privacy settings
# ---------------------------------------------------------------------------
class SettingsForm(forms.ModelForm):
    class Meta:
        model = AnalyticsSettings
        exclude = ["updated_at"]
        widgets = {"geo_token": forms.PasswordInput(render_value=True)}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-check-input" if isinstance(f.widget, forms.CheckboxInput)
                                      else "form-select" if isinstance(f.widget, forms.Select) else "form-control")

    def clean_home_country(self):
        return (self.cleaned_data.get("home_country") or "PK").strip().upper()[:2]


def privacy_settings(request):
    obj = AnalyticsSettings.objects.get_or_create(pk=1)[0]
    form = SettingsForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        s = form.save()
        security_event("analytics_settings_changed", request, severity="WARNING", full_ip=s.store_full_ip,
                       ip_days=s.ip_retention_days, data_days=s.data_retention_days, provider=s.geo_provider)
        messages.success(request, "Analytics settings saved.")
        return redirect("analytics_settings")
    counts = {"sessions": VisitorSession.objects.count(), "views": PageView.objects.count(),
              "activity": ActivityLog.objects.count(), "audits": OrderAudit.objects.count(),
              "locations": VisitorLocation.objects.count()}
    return render(request, "analytics/settings.html", _base(request, reports.parse_range(request), tab="settings",
                                                            form=form, counts=counts))


@require_POST
def privacy_action(request):
    from . import privacy
    action = request.POST.get("action")
    if action == "retention":
        out = privacy.apply_retention()
        messages.success(request, f"Retention applied: {out}")
    elif action == "erase":
        email = (request.POST.get("email") or "").strip()
        ip_raw = (request.POST.get("ip") or "").strip()
        user = None
        if email:
            from accounts.models import User
            user = User.objects.filter(email__iexact=email).first()
            if not user:
                messages.error(request, "No customer with that e-mail.")
                return redirect("analytics_settings")
        ip = str(iputil.parse(ip_raw)) if iputil.parse(ip_raw) else None
        if not (user or ip):
            messages.error(request, "Enter a customer e-mail or an IP address.")
            return redirect("analytics_settings")
        n = privacy.erase_visitor(user=user, ip=ip)
        security_event("analytics_data_erased", request, severity="WARNING", user_email=email,
                       ip=iputil.mask(ip) if ip else "", rows=n)
        messages.success(request, f"Erased {n} analytics record(s). Order audit records were kept but anonymised.")
    return redirect("analytics_settings")


# ---------------------------------------------------------------------------
# Social networks & shared links
# ---------------------------------------------------------------------------
def social(request):
    from .models import ShareLink
    r = reports.parse_range(request)
    data = {"sources": reports.source_table(r), "networks": reports.network_table(r),
            "share_totals": reports.share_totals(r), "share_networks": reports.share_network_table(r),
            "share_products": reports.share_product_table(r)}
    if request.GET.get("format") == "csv":
        table = request.GET.get("table", "networks")
        if table == "shares":
            return _csv("shared-products", ["Product", "Shares", "Visits", "Add to cart", "Checkouts", "Orders",
                                            "Revenue"],
                        [(x["product__name"], x["shares"], x["clicks"], x["carts"], x["checkouts"], x["orders"],
                          x["revenue"]) for x in data["share_products"]])
        return _csv("social-networks", ["Network", "Visits", "Visitors", "From shared links", "Orders", "Revenue",
                                        "Conversion %"],
                    [(x["label"], x["n"], x["visitors"], x["from_shares"], x["orders"], x["revenue"],
                      x["conversion"]) for x in data["networks"]])
    data["recent"] = (ShareLink.objects.filter(created_at__range=(r.start_dt, r.end_dt))
                      .select_related("product")[:30])
    data["chart"] = json.dumps({"networks": [[x["label"], x["n"]] for x in data["networks"]]})
    return render(request, "analytics/social.html", _base(request, r, tab="social", **data))
