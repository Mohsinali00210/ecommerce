from celery import shared_task


@shared_task(ignore_result=True, rate_limit="40/m")
def lookup_ip(ip):
    """Find the location of one IP (cached), then fill it into rows saved before it was known."""
    from .geo import apply_to_rows, locate
    loc = locate(ip)
    apply_to_rows(ip, loc)


@shared_task(ignore_result=True)
def nightly_maintenance():
    """Close idle sessions, mask old IPs, delete data past its retention period, and look up
    any IP that has no location yet."""
    from .geo import cached
    from .models import VisitorSession
    from .privacy import apply_retention, close_stale_sessions
    close_stale_sessions()
    apply_retention()
    missing = (VisitorSession.objects.filter(country_code="", city="").exclude(ip_address=None)
               .values_list("ip_address", flat=True).distinct()[:500])
    for ip in missing:
        if cached(ip) is None:
            lookup_ip.delay(ip)
