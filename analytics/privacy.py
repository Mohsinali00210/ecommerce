"""Data retention and deletion (Admin > Analytics > Privacy, and the nightly task).

    ip_retention_days        full IPs in sessions / product events / activity / audits are masked
    data_retention_days      visits, page views, product events are deleted
    activity_retention_days  activity log and order audit records are deleted
    erase_visitor()          removes everything tied to a customer account or an IP (erasure requests)
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import ip as iputil
from .models import (ActivityLog, AnalyticsSettings, OrderAudit, PageView, ProductEvent, VisitorLocation,
                     VisitorSession)


def _mask_rows(qs, field="ip_address", flag="ip_masked"):
    n = 0
    for pk, ip in qs.values_list("pk", field).iterator():
        m = iputil.mask(ip)
        if m and m != ip:
            kw = {field: m}
            if flag:
                kw[flag] = True
            qs.model.objects.filter(pk=pk).update(**kw)
            n += 1
    return n


def apply_retention(now=None):
    s = AnalyticsSettings.get()
    now = now or timezone.now()
    out = {}
    if s.ip_retention_days:
        cut = now - timedelta(days=s.ip_retention_days)
        out["masked"] = (
            _mask_rows(VisitorSession.objects.filter(started_at__lt=cut, ip_masked=False).exclude(ip_address=None))
            + _mask_rows(ActivityLog.objects.filter(created_at__lt=cut, ip_masked=False).exclude(ip_address=None))
            + _mask_rows(OrderAudit.objects.filter(created_at__lt=cut, ip_masked=False).exclude(ip_address=None))
            + _mask_rows(ProductEvent.objects.filter(event_timestamp__lt=cut).exclude(ip_address=None), flag=None))
        # cached locations of full IPs nobody references any more
        VisitorLocation.objects.filter(last_updated_at__lt=cut).delete()
    if s.data_retention_days:
        cut = now - timedelta(days=s.data_retention_days)
        out["events"] = ProductEvent.objects.filter(event_timestamp__lt=cut).delete()[0]
        out["pageviews"] = PageView.objects.filter(entered_at__lt=cut).delete()[0]
        out["sessions"] = VisitorSession.objects.filter(started_at__lt=cut).delete()[0]
    if s.activity_retention_days:
        cut = now - timedelta(days=s.activity_retention_days)
        out["activity"] = ActivityLog.objects.filter(created_at__lt=cut).delete()[0]
        out["audits"] = OrderAudit.objects.filter(created_at__lt=cut).delete()[0]
    return out


def close_stale_sessions(now=None):
    s = AnalyticsSettings.get()
    now = now or timezone.now()
    cut = now - timedelta(minutes=max(5, s.session_timeout_minutes))
    n = 0
    for sess in VisitorSession.objects.filter(ended_at=None, last_activity_at__lt=cut).only(
            "pk", "last_activity_at").iterator():
        VisitorSession.objects.filter(pk=sess.pk).update(ended_at=sess.last_activity_at)
        n += 1
    return n


def erase_visitor(user=None, ip=None):
    """Delete analytics tied to a customer and/or IP. Order audits are kept (needed for the order)
    but their IP / device are blanked."""
    q_sess, q_ev, q_act = Q(pk__in=[]), Q(pk__in=[]), Q(pk__in=[])
    if user is not None:
        visitors = set(VisitorSession.objects.filter(user=user).values_list("visitor_id", flat=True))
        q_sess |= Q(user=user) | Q(visitor_id__in=visitors)
        q_ev |= Q(user=user) | Q(visitor_id__in=visitors)
        q_act |= Q(user=user)
        OrderAudit.objects.filter(order__user=user).update(ip_address=None, user_agent="", forwarded_for="",
                                                          visitor_id="", session_id="", ip_masked=True)
    if ip:
        q_sess |= Q(ip_address=ip)
        q_ev |= Q(ip_address=ip)
        q_act |= Q(ip_address=ip)
        VisitorLocation.objects.filter(ip_address=ip).delete()
    n = ProductEvent.objects.filter(q_ev).delete()[0]
    n += VisitorSession.objects.filter(q_sess).delete()[0]
    n += ActivityLog.objects.filter(q_act).delete()[0]
    return n
