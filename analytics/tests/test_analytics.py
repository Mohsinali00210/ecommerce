"""Visitor / page / product analytics, IP handling, geolocation cache, activity log, order
audit, privacy retention and the admin reports.

Run:  python manage.py test analytics
"""
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from analytics import ip as iputil
from analytics import tracking, ua
from analytics.models import (ActivityLog, AnalyticsSettings, OrderAudit, PageView, ProductEvent, VisitorLocation,
                              VisitorSession)
from payments.tests.test_orders_payments import Base as PaymentBase

IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/17.0 Mobile/15E148 Safari/604.1")
CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")


class IpAndUserAgentTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()

    def test_forwarded_headers_only_from_trusted_proxies(self):
        spoof = self.rf.get("/", REMOTE_ADDR="203.0.113.9", HTTP_X_FORWARDED_FOR="1.1.1.1")
        self.assertEqual(iputil.client_ip(spoof)[0], "203.0.113.9")           # untrusted peer: header ignored
        via_nginx = self.rf.get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="6.6.6.6, 198.51.100.7")
        self.assertEqual(iputil.client_ip(via_nginx)[0], "198.51.100.7")       # right-most untrusted hop
        real = self.rf.get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="198.51.100.8")
        self.assertEqual(iputil.client_ip(real)[0], "198.51.100.8")
        with override_settings(ANALYTICS_TRUSTED_PROXIES="10.0.0.0/8"):
            lb = self.rf.get("/", REMOTE_ADDR="10.1.2.3", HTTP_X_FORWARDED_FOR="198.51.100.9, 10.0.0.5")
            self.assertEqual(iputil.client_ip(lb)[0], "198.51.100.9")

    def test_ipv6_and_masking(self):
        self.assertEqual(str(iputil.parse("::ffff:8.8.8.8")), "8.8.8.8")
        self.assertEqual(str(iputil.parse("[2001:db8::1]:443")), "2001:db8::1")
        self.assertEqual(iputil.mask("8.8.4.4"), "8.8.4.0")
        self.assertEqual(iputil.mask("2001:db8:abcd:12::1"), "2001:db8:abcd::")
        self.assertEqual(iputil.display("8.8.4.4"), "8.8.x.x")
        self.assertEqual(iputil.display("8.8.4.4", full=True), "8.8.4.4")
        self.assertFalse(iputil.is_public("192.168.1.4"))
        self.assertTrue(iputil.is_public("8.8.8.8"))

    def test_user_agents(self):
        self.assertEqual(ua.parse(IPHONE), {"device": "mobile", "browser": "Safari", "os": "iOS", "is_bot": False})
        self.assertEqual(ua.parse(CHROME_WIN)["device"], "desktop")
        self.assertEqual(ua.parse(CHROME_WIN)["browser"], "Chrome")
        self.assertTrue(ua.parse("Mozilla/5.0 (compatible; Googlebot/2.1)")["is_bot"])


@override_settings(SECURE_SSL_REDIRECT=False)
class Base(PaymentBase):
    def setUp(self):
        super().setUp()
        s = AnalyticsSettings.get()
        s.geo_provider = "none"          # no network in tests
        s.save()
        type(self.product).objects.filter(pk=self.product.pk).update(slug="lawn-suit")
        VisitorLocation.objects.create(ip_address="8.8.8.8", country="Pakistan", country_code="PK",
                                       region="Punjab", city="Lahore", latitude=31.5, longitude=74.3,
                                       timezone="Asia/Karachi", source="test")

    def visitor(self, ip="8.8.8.8", agent=IPHONE, user=None):
        c = Client(REMOTE_ADDR=ip, HTTP_USER_AGENT=agent, HTTP_SEC_FETCH_DEST="document")
        if user:
            c.force_login(user)
        return c


class TrackingTests(Base):
    def test_page_views_sessions_and_product_view(self):
        c = self.visitor()
        r = c.get("/product/lawn-suit/", HTTP_REFERER="https://www.google.com/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("sz_vid", r.cookies)
        sess = VisitorSession.objects.get()
        self.assertEqual((sess.ip_address, sess.device, sess.browser, sess.operating_system),
                         ("8.8.8.8", "mobile", "Safari", "iOS"))
        self.assertEqual((sess.city, sess.country_code, sess.traffic_source), ("Lahore", "PK", "search"))
        self.assertTrue(ProductEvent.objects.filter(product=self.product, event_type="view").exists())
        self.assertContains(r, 'name="sz-pv"')
        self.assertContains(r, 'data-sz-product="%d"' % self.product.pk)
        c.get("/Contact/?x=" + "1" * 3, HTTP_SEC_FETCH_DEST="empty")   # fetch()ed: not a page view
        c.get("/MyCart/")                                   # guest checkout: the cart is a normal page
        c.get("/product/lawn-suit/")
        sess.refresh_from_db()
        self.assertEqual(sess.page_views, 3)
        views = list(PageView.objects.order_by("entered_at"))
        self.assertFalse(views[0].is_exit)
        self.assertEqual(views[1].previous_page, "/product/lawn-suit/")
        self.assertEqual(views[2].previous_page, "/MyCart/")
        self.assertEqual(VisitorSession.objects.count(), 1)

    def test_returning_visitor_after_timeout(self):
        c = self.visitor()
        c.get("/product/lawn-suit/")
        VisitorSession.objects.update(last_activity_at=timezone.now() - timedelta(hours=2))
        c.get("/product/lawn-suit/")
        self.assertEqual(VisitorSession.objects.count(), 2)
        self.assertTrue(VisitorSession.objects.order_by("-started_at").first().is_returning)

    def test_not_tracked(self):
        self.visitor(agent="Mozilla/5.0 (compatible; Googlebot/2.1)").get("/product/lawn-suit/")
        self.visitor(agent=CHROME_WIN).get("/product/lawn-suit/", HTTP_DNT="1")
        self.visitor(user=self.root).get("/product/lawn-suit/")                # staff excluded
        self.visitor().get("/product/lawn-suit/", HTTP_SEC_FETCH_DEST="empty")  # fetch() partial
        self.assertEqual(VisitorSession.objects.count(), 0)

    def test_beacon_time_on_page_and_variant(self):
        c = self.visitor()
        r = c.get("/product/lawn-suit/")
        token = PageView.objects.get().token
        body = {"e": [{"t": "leave", "pv": token, "s": 42, "title": "Lawn Suit"},
                      {"t": "time", "p": self.product.pk, "s": 40},
                      {"t": "variant", "p": self.product.pk, "v": self.variant.pk},
                      {"t": "click", "slug": "lawn-suit"}]}
        c.post(reverse("analytics_collect"), json.dumps(body), content_type="application/json")
        pv = PageView.objects.get()
        self.assertEqual((pv.time_spent, pv.page_title), (42, "Lawn Suit"))
        kinds = set(ProductEvent.objects.values_list("event_type", flat=True))
        self.assertTrue({"view", "time", "variant_view", "click"} <= kinds)
        self.assertEqual(ProductEvent.objects.get(event_type="variant_view").sku, "LS-M")
        other = self.visitor(ip="8.8.4.4")
        other.get("/product/lawn-suit/")
        other.post(reverse("analytics_collect"), json.dumps({"e": [{"t": "leave", "pv": token, "s": 999}]}),
                   content_type="application/json")
        self.assertEqual(PageView.objects.get(token=token).time_spent, 42)   # can't touch someone else's row

    def test_order_audit_and_cart_activity(self):
        c = self.visitor(user=self.cust)
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                     "quantity": 1}), content_type="application/json")
        self.assertLess(r.status_code, 400, r.content)
        from Web.models import CartItem
        CartItem.objects.all().delete()          # checkout() below sets the cart up itself
        r = self.checkout(c)
        self.assertEqual(r.status_code, 201, r.content)
        audit = OrderAudit.objects.get()
        self.assertEqual((audit.ip_address, audit.device, audit.city, audit.payment_method),
                         ("8.8.8.8", "mobile", "Lahore", "cod"))
        self.assertTrue(ActivityLog.objects.filter(action="order_placed", user=self.cust, ip_address="8.8.8.8").exists())
        self.assertTrue(ActivityLog.objects.filter(action="add_to_cart", ip_address="8.8.8.8").exists())
        self.assertTrue(ProductEvent.objects.filter(event_type="purchase", product=self.product).exists())

    def test_login_failures_are_flagged(self):
        url = reverse("login")
        c = self.visitor(agent=CHROME_WIN)
        for _ in range(6):
            c.post(url, {"email": "ali@x.com", "username": "ali@x.com", "password": "wrong"})
        failed = ActivityLog.objects.filter(action="login_failed")
        self.assertGreaterEqual(failed.count(), 5)
        self.assertIn("many_failed_logins_from_ip", failed.order_by("-created_at").first().risk_flags)
        self.assertEqual(failed.first().browser, "Chrome")

    def test_signup_logged_with_request(self):
        info = tracking.build_info(RequestFactory().get("/", REMOTE_ADDR="8.8.8.8", HTTP_USER_AGENT=CHROME_WIN))
        token = tracking.current.set(info)
        try:
            from accounts.models import User
            User.objects.create_user(email="new@x.com", password="Pw-Strong-123", full_name="New")
        finally:
            tracking.current.reset(token)
        a = ActivityLog.objects.get(action="signup")
        self.assertEqual((a.username, a.ip_address, a.city), ("new@x.com", "8.8.8.8", "Lahore"))

    def test_store_only_masked_ip(self):
        s = AnalyticsSettings.get()
        s.store_full_ip = False
        s.save()
        self.visitor(ip="8.8.4.4").get("/product/lawn-suit/")
        sess = VisitorSession.objects.get()
        self.assertEqual((sess.ip_address, sess.ip_masked), ("8.8.4.0", True))


class GeoTests(Base):
    def test_lookup_is_cached(self):
        from analytics import geo
        s = AnalyticsSettings.get()
        s.geo_provider = "ipapi"
        s.save()
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {"country_name": "United Arab Emirates", "country_code": "AE", "region": "Dubai",
                                   "city": "Dubai", "latitude": 25.2, "longitude": 55.3, "timezone": "Asia/Dubai"}
        with mock.patch("analytics.geo.requests.get", return_value=reply) as get:
            loc = geo.locate("1.0.0.1")
            again = geo.locate("1.0.0.1")
        self.assertEqual(get.call_count, 1)
        self.assertEqual((loc.city, loc.country_code, again.pk), ("Dubai", "AE", loc.pk))
        self.assertTrue(geo.locate("192.168.0.9").is_private)


class PrivacyTests(Base):
    def test_retention_masks_then_deletes(self):
        from analytics import privacy
        self.visitor().get("/product/lawn-suit/")
        old = timezone.now() - timedelta(days=100)
        VisitorSession.objects.update(started_at=old)
        ProductEvent.objects.update(event_timestamp=old)
        privacy.apply_retention()
        sess = VisitorSession.objects.get()
        self.assertEqual((sess.ip_address, sess.ip_masked), ("8.8.8.0", True))
        VisitorSession.objects.update(started_at=timezone.now() - timedelta(days=400))
        PageView.objects.update(entered_at=timezone.now() - timedelta(days=400))
        ProductEvent.objects.update(event_timestamp=timezone.now() - timedelta(days=400))
        privacy.apply_retention()
        self.assertFalse(VisitorSession.objects.exists())
        self.assertFalse(ProductEvent.objects.exists())

    def test_erase_customer(self):
        from analytics import privacy
        c = self.visitor(user=self.cust)
        self.checkout(c)
        privacy.erase_visitor(user=self.cust)
        self.assertFalse(ActivityLog.objects.filter(user=self.cust).exists())
        audit = OrderAudit.objects.get()
        self.assertIsNone(audit.ip_address)


class AdminReportTests(Base):
    def setUp(self):
        super().setUp()
        c = self.visitor()
        c.get("/product/lawn-suit/")
        self.checkout(self.visitor(user=self.cust))
        self.admin = Client()
        self.admin.force_login(self.root)

    def test_all_reports_render_and_export(self):
        for name in ("analytics_visitors", "analytics_products", "analytics_pages", "analytics_geo", "analytics_ips",
                     "analytics_activity", "analytics_orders", "analytics_settings"):
            r = self.admin.get(reverse(name), {"range": "30"})
            self.assertEqual(r.status_code, 200, name)
        r = self.admin.get(reverse("analytics_products"), {"range": "30", "format": "csv"})
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Lawn Suit", r.content.decode("utf-8-sig"))
        self.assertContains(self.admin.get(reverse("analytics_visitors"), {"format": "print"}), "window.print")
        self.assertContains(self.admin.get(reverse("analytics_ip", args=["8.8.8.8"])), "8.8.8.8")
        self.assertContains(self.admin.get(reverse("analytics_orders")), "Lahore")

    def test_ip_pages_need_permission(self):
        from accounts.models import User
        analyst = User.objects.create_user(email="an@x.com", password="Pw-Strong-123", full_name="An", is_staff=True)
        analyst.groups.add(Group.objects.get(name="Analyst"))
        c = Client()
        c.force_login(analyst)
        self.assertEqual(c.get(reverse("analytics_visitors")).status_code, 200)
        self.assertNotEqual(c.get(reverse("analytics_ips")).status_code, 200)
        self.assertNotEqual(c.get(reverse("analytics_activity")).status_code, 200)
