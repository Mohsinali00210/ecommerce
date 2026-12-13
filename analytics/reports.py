"""Report queries for the admin analytics pages. All take a DateRange."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, F, Max, Min, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncWeek, TruncYear
from django.utils import timezone

from .models import ActivityLog, AnalyticsSettings, PageView, ProductEvent, VisitorSession

GROUPS = {"day": TruncDay, "week": TruncWeek, "month": TruncMonth, "year": TruncYear}
PRESETS = [("7", "Last 7 days"), ("30", "Last 30 days"), ("90", "Last 90 days"), ("365", "Last 12 months")]


@dataclass
class DateRange:
    start: date
    end: date
    group: str = "day"
    preset: str = ""

    @property
    def start_dt(self):
        return timezone.make_aware(datetime.combine(self.start, time.min))

    @property
    def end_dt(self):
        return timezone.make_aware(datetime.combine(self.end, time.max))

    @property
    def days(self):
        return (self.end - self.start).days + 1

    def query(self):
        return f"start={self.start:%Y-%m-%d}&end={self.end:%Y-%m-%d}&group={self.group}"


def parse_range(request):
    today = timezone.localdate()
    preset = request.GET.get("range", "")

    def d(name):
        try:
            return date.fromisoformat(request.GET.get(name, ""))
        except ValueError:
            return None
    start, end = d("start"), d("end")
    if preset.isdigit():
        end, start = today, today - timedelta(days=int(preset) - 1)
    end = min(end or today, today)
    start = start or end - timedelta(days=29)
    if start > end:
        start, end = end, start
    if (end - start).days > 3660:
        start = end - timedelta(days=3660)
    group = request.GET.get("group") or ("day" if (end - start).days <= 62 else "week" if (end - start).days <= 370
                                         else "month")
    if group not in GROUPS:
        group = "day"
    return DateRange(start, end, group, preset)


def _sessions(r):
    return VisitorSession.objects.filter(started_at__range=(r.start_dt, r.end_dt))


def pct(a, b):
    return round(100.0 * a / b, 1) if b else 0.0


# ---------------------------------------------------------------------------
# Visitors
# ---------------------------------------------------------------------------
def overview(r):
    s = _sessions(r)
    total = s.count()
    unique = s.values("visitor_id").distinct().count()
    returning = s.filter(is_returning=True).values("visitor_id").distinct().count()
    bounces = s.filter(page_views__lte=1).count()
    views = PageView.objects.filter(entered_at__range=(r.start_dt, r.end_dt)).count()
    active_cut = timezone.now() - timedelta(minutes=5)
    return {
        "visits": total, "unique": unique, "returning": returning, "new": max(unique - returning, 0),
        "page_views": views, "pages_per_visit": round(views / total, 2) if total else 0,
        "avg_duration": int(s.aggregate(a=Avg("duration"))["a"] or 0),
        "bounce_rate": pct(bounces, total),
        "active_now": VisitorSession.objects.filter(last_activity_at__gte=active_cut).values("visitor_id")
        .distinct().count(),
        "logged_in": s.exclude(user=None).values("user").distinct().count(),
    }


def traffic_series(r):
    trunc = GROUPS[r.group]
    rows = (_sessions(r).annotate(bucket=trunc("started_at")).values("bucket")
            .annotate(visits=Count("id"), unique=Count("visitor_id", distinct=True), views=Sum("page_views"))
            .order_by("bucket"))
    return [{"label": x["bucket"].strftime("%Y-%m-%d" if r.group in ("day", "week") else
                                           "%Y-%m" if r.group == "month" else "%Y"),
             "visits": x["visits"], "unique": x["unique"], "views": x["views"] or 0} for x in rows]


def breakdown(r, field, limit=10):
    total = _sessions(r).count()
    rows = (_sessions(r).values(field).annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True))
            .order_by("-n")[:limit])
    return [{"label": x[field] or "Unknown", "n": x["n"], "visitors": x["visitors"], "pct": pct(x["n"], total)}
            for x in rows]


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
def _ev(r):
    return ProductEvent.objects.filter(event_timestamp__range=(r.start_dt, r.end_dt))


def product_table(r, order="-views", limit=200):
    def c(kind, distinct=False, field="id"):
        return Count(field, filter=Q(event_type=kind), distinct=distinct)
    rows = (_ev(r).values("product_id", "product__name", "product__sku", "product__slug")
            .annotate(views=c("view"), viewers=c("view", True, "visitor_id"), clicks=c("click"),
                      variant_views=c("variant_view"), carts=c("add_to_cart"), wishlists=c("wishlist"),
                      checkouts=c("checkout"), purchases=c("purchase"),
                      units=Sum("quantity", filter=Q(event_type="purchase")),
                      avg_time=Avg("seconds", filter=Q(event_type="time", seconds__gt=0)),
                      total_time=Sum("seconds", filter=Q(event_type="time")))
            .order_by(order)[:limit])
    out = []
    for x in rows:
        x["total_time"] = int(x["total_time"] or 0)
        # time arrives in pieces (tab hidden / shown again): average per product view
        x["avg_time"] = int(x["total_time"] / x["views"]) if x["views"] else int(x["avg_time"] or 0)
        x["units"] = x["units"] or 0
        x["cart_rate"] = pct(x["carts"], x["viewers"])
        x["conversion"] = pct(x["purchases"], x["viewers"])
        out.append(x)
    return out


def least_viewed(r, limit=10):
    """Public products with the fewest views in the range (including none)."""
    from storefront.seo import public_products
    return list(public_products().annotate(
        views=Count("analytics_events", filter=Q(analytics_events__event_type="view",
                                                 analytics_events__event_timestamp__range=(r.start_dt, r.end_dt))))
        .order_by("views", "name").values("id", "name", "sku", "views")[:limit])


def trending(r, limit=10):
    """Views in the last 7 days of the range vs the 7 days before."""
    end = r.end_dt
    mid, start = end - timedelta(days=7), end - timedelta(days=14)
    rows = (ProductEvent.objects.filter(event_type="view", event_timestamp__range=(start, end))
            .values("product_id", "product__name")
            .annotate(now=Count("id", filter=Q(event_timestamp__gt=mid)),
                      before=Count("id", filter=Q(event_timestamp__lte=mid))))
    out = []
    for x in rows:
        if x["now"] < 2:
            continue
        x["growth"] = round(100.0 * (x["now"] - x["before"]) / x["before"], 0) if x["before"] else None
        x["score"] = x["now"] - x["before"]
        out.append(x)
    out.sort(key=lambda x: (x["score"], x["now"]), reverse=True)
    return out[:limit]


def variant_table(r, limit=200):
    return list(_ev(r).exclude(variant=None).values(
        "product__name", "variant_id", "sku", "size", "color", "price")
        .annotate(views=Count("id", filter=Q(event_type__in=["view", "variant_view"])),
                  carts=Count("id", filter=Q(event_type="add_to_cart")),
                  purchases=Count("id", filter=Q(event_type="purchase")))
        .order_by("-views")[:limit])


def funnel(r):
    e = _ev(r)
    viewers = e.filter(event_type="view").values("visitor_id").distinct().count()
    steps = [("Viewed a product", viewers)]
    for kind, label in (("add_to_cart", "Added to cart"), ("checkout", "Reached checkout"),
                        ("purchase", "Purchased")):
        steps.append((label, e.filter(event_type=kind).exclude(visitor_id="").values("visitor_id").distinct().count()
                      or e.filter(event_type=kind).values("user").distinct().count()))
    return [{"label": l, "n": n, "pct": pct(n, viewers)} for l, n in steps]


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def page_table(r, order="-views", limit=200):
    pv = PageView.objects.filter(entered_at__range=(r.start_dt, r.end_dt))
    rows = (pv.values("page_url").annotate(
        views=Count("id"), visitors=Count("visitor_id", distinct=True),
        avg_time=Avg("time_spent", filter=Q(time_spent__gt=0)), entries=Count("id", filter=Q(is_entry=True)),
        exits=Count("id", filter=Q(is_exit=True)), title=Max("page_title")).order_by(order)[:limit])
    out = []
    for x in rows:
        x["avg_time"] = int(x["avg_time"] or 0)
        x["exit_rate"] = pct(x["exits"], x["views"])
        out.append(x)
    return out


def landing_pages(r, limit=15):
    return list(_sessions(r).values("landing_page").annotate(
        n=Count("id"), bounces=Count("id", filter=Q(page_views__lte=1))).order_by("-n")[:limit])


def exit_pages(r, limit=15):
    return list(_sessions(r).values("exit_page").annotate(n=Count("id")).order_by("-n")[:limit])


def navigation_paths(r, limit=25):
    return list(PageView.objects.filter(entered_at__range=(r.start_dt, r.end_dt)).exclude(previous_page="")
                .values("previous_page", "page_url").annotate(n=Count("id")).order_by("-n")[:limit])


# ---------------------------------------------------------------------------
# Geography / IPs
# ---------------------------------------------------------------------------
def geo(r):
    s = _sessions(r)
    home = AnalyticsSettings.get().home_country
    total = s.count()
    local = s.filter(country_code=home).count()
    unknown = s.filter(country_code="").count()
    return {
        "countries": breakdown(r, "country", 50),
        "regions": list(s.exclude(region="").values("country_code", "region")
                        .annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True)).order_by("-n")[:50]),
        "cities": list(s.exclude(city="").values("country_code", "region", "city")
                       .annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True)).order_by("-n")[:100]),
        "local": local, "international": max(total - local - unknown, 0), "unknown": unknown, "total": total,
        "home": home,
    }


def map_points(r, limit=1000):
    rows = (_sessions(r).exclude(latitude=None).values("city", "country", "latitude", "longitude")
            .annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True)).order_by("-n")[:limit])
    return [{"lat": round(x["latitude"], 3), "lng": round(x["longitude"], 3), "n": x["n"], "v": x["visitors"],
             "label": ", ".join(p for p in (x["city"], x["country"]) if p) or "Unknown"} for x in rows]


def ip_table(r, q="", limit=300):
    s = _sessions(r).exclude(ip_address=None)
    if q:
        s = s.filter(Q(ip_address__startswith=q) | Q(city__icontains=q) | Q(country__icontains=q)
                     | Q(user__email__icontains=q))
    return list(s.values("ip_address").annotate(
        sessions=Count("id"), visitors=Count("visitor_id", distinct=True), users=Count("user", distinct=True),
        first=Min("started_at"), last=Max("last_activity_at"), country=Max("country"), city=Max("city"),
        views=Sum("page_views"), masked=Count("id", filter=Q(ip_masked=True))).order_by("-last")[:limit])


def activity_summary(r):
    a = ActivityLog.objects.filter(created_at__range=(r.start_dt, r.end_dt))
    return {"by_action": list(a.values("action").annotate(n=Count("id")).order_by("-n")),
            "flagged": a.exclude(risk_flags=[]).count()}


# ---------------------------------------------------------------------------
# Social networks and shared links
# ---------------------------------------------------------------------------
NETWORK_LABELS = {"facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok", "whatsapp": "WhatsApp",
                  "messenger": "Messenger", "youtube": "YouTube", "x": "X / Twitter", "pinterest": "Pinterest",
                  "linkedin": "LinkedIn", "snapchat": "Snapchat", "reddit": "Reddit", "threads": "Threads",
                  "telegram": "Telegram"}


def _orders(r):
    from .models import OrderAudit
    return OrderAudit.objects.filter(created_at__range=(r.start_dt, r.end_dt))


def source_table(r):
    """Visits, orders and revenue per traffic source (direct / search / social / referral...)."""
    visits = {x["traffic_source"] or "unknown": x for x in _sessions(r).values("traffic_source")
              .annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True))}
    orders = {x["traffic_source"] or "unknown": x for x in _orders(r).values("traffic_source")
              .annotate(orders=Count("id"), revenue=Sum("order_total"))}
    total = sum(v["n"] for v in visits.values())
    rows = []
    for key in sorted(set(visits) | set(orders), key=lambda k: -(visits.get(k, {}).get("n") or 0)):
        v, o = visits.get(key, {}), orders.get(key, {})
        n = v.get("n") or 0
        rows.append({"label": key.title() if key != "unknown" else "Not recorded", "n": n,
                     "visitors": v.get("visitors") or 0, "pct": pct(n, total), "orders": o.get("orders") or 0,
                     "revenue": o.get("revenue") or 0, "conversion": pct(o.get("orders") or 0, n)})
    return rows


def network_table(r):
    """Facebook / Instagram / TikTok / WhatsApp...: visits, orders, revenue."""
    visits = {x["social_network"]: x for x in _sessions(r).exclude(social_network="").values("social_network")
              .annotate(n=Count("id"), visitors=Count("visitor_id", distinct=True),
                        from_shares=Count("id", filter=Q(share_link__isnull=False)))}
    orders = {x["social_network"]: x for x in _orders(r).exclude(social_network="").values("social_network")
              .annotate(orders=Count("id"), revenue=Sum("order_total"))}
    total = sum(v["n"] for v in visits.values())
    rows = []
    for key in sorted(set(visits) | set(orders), key=lambda k: -(visits.get(k, {}).get("n") or 0)):
        v, o = visits.get(key, {}), orders.get(key, {})
        n = v.get("n") or 0
        rows.append({"key": key, "label": NETWORK_LABELS.get(key, key.title()), "n": n,
                     "visitors": v.get("visitors") or 0, "from_shares": v.get("from_shares") or 0,
                     "pct": pct(n, total), "orders": o.get("orders") or 0, "revenue": o.get("revenue") or 0,
                     "conversion": pct(o.get("orders") or 0, n)})
    return rows


def _shares(r):
    from .models import ShareLink
    return ShareLink.objects.filter(created_at__range=(r.start_dt, r.end_dt))


def share_totals(r):
    return _shares(r).aggregate(shares=Count("id"), clicks=Sum("clicks"), carts=Sum("add_to_carts"),
                                checkouts=Sum("checkouts"), orders=Sum("orders"), revenue=Sum("revenue"))


def share_network_table(r):
    from .models import ShareLink
    labels = dict(ShareLink.NETWORKS)
    rows = (_shares(r).values("network").annotate(
        shares=Count("id"), clicks=Sum("clicks"), carts=Sum("add_to_carts"), checkouts=Sum("checkouts"),
        orders=Sum("orders"), revenue=Sum("revenue")).order_by("-shares"))
    return [{**x, "label": labels.get(x["network"], x["network"]),
             "conversion": pct(x["orders"] or 0, x["clicks"] or 0)} for x in rows]


def share_product_table(r, limit=50):
    rows = (_shares(r).filter(product__isnull=False)
            .values("product_id", "product__name", "product__slug")
            .annotate(shares=Count("id"), clicks=Sum("clicks"), carts=Sum("add_to_carts"),
                      checkouts=Sum("checkouts"), orders=Sum("orders"), revenue=Sum("revenue"))
            .order_by("-orders", "-clicks", "-shares")[:limit])
    return list(rows)
