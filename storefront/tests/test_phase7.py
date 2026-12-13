"""Phase 7: SEO dashboard (audit + suggested fixes), Search Console API, Merchant feed vs. shop check."""
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from products.models import Product, ProductImage, Promotion
from storefront import search_console, seo_audit
from storefront.models import NotFoundLog, SearchConsoleReport, SeoSettings

from .test_storefront import ShopBase

FAKE_KEY = {"type": "service_account", "client_email": "seo@proj.iam.gserviceaccount.com",
            "private_key": "x", "private_key_id": "1", "token_uri": "https://oauth2.googleapis.com/token"}


class FakeResponse:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, json.dumps(data)

    def json(self):
        return self._data


class DashboardTests(ShopBase):
    def test_dashboard_renders_with_suggestions(self):
        self.add_image()
        NotFoundLog.objects.create(path="/old-page/", hits=4)
        r = self.admin().get(reverse("storefront_seo_dashboard"))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Suggested fixes", html)
        self.assertIn("Verify the shop in Google Search Console", html)
        self.assertIn("Redirect them to the right page", html)
        a = seo_audit.get()
        self.assertEqual(a["content"]["product"]["indexable"], 1)
        self.assertGreaterEqual(a["indexable_total"], 2)
        self.assertTrue(all(not x["error"] for x in a["sitemaps"]))

    def test_cached_and_refresh(self):
        c = self.admin()
        c.get(reverse("storefront_seo_dashboard"))
        with mock.patch.object(seo_audit, "build", wraps=seo_audit.build) as b:
            c.get(reverse("storefront_seo_dashboard"))
            self.assertEqual(b.call_count, 0)
            c.post(reverse("storefront_seo_dashboard"), {"action": "refresh"})
            self.assertEqual(b.call_count, 1)

    def test_needs_marketing_permission(self):
        r = self.staff("Support Agent").get(reverse("storefront_seo_dashboard"))
        self.assertIn(r.status_code, (302, 403))


class MerchantCheckTests(ShopBase):
    def test_min_quantity_promotion_and_stock_mismatch(self):
        self.add_image()
        now = timezone.now()
        promo = Promotion.objects.create(name="Buy 3", discount_type="percentage", discount_value=Decimal("20"),
                                         start_date=now - timedelta(days=1), end_date=now + timedelta(days=5),
                                         compare_at=3)
        promo.products.add(self.product)
        from products.models import ProductVariant
        ProductVariant.objects.filter(product=self.product).update(stock_quantity=0)   # all variants
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=10, stock_status="in_stock")
        items = seo_audit.merchant_mismatches()["items"]
        self.assertEqual(len(items), 1)
        text = " ".join(items[0]["problems"])
        self.assertIn("minimum quantity", text)
        self.assertIn("every variant has 0 in stock", text)

    def test_clean_product_has_no_problem(self):
        self.add_image()
        self.assertEqual(seo_audit.merchant_mismatches()["items"], [])


class SearchConsoleTests(ShopBase):
    def setUp(self):
        super().setUp()
        SeoSettings.objects.filter(pk=1).update(search_console_property="sc-domain:shop.test",
                                                google_service_account=json.dumps(FAKE_KEY))
        cache.clear()

    def test_fetch_and_dashboard_opportunities(self):
        def fake_post(url, json=None, **kw):
            dims = (json or {}).get("dimensions")
            if not dims:
                return FakeResponse(200, {"rows": [{"clicks": 40, "impressions": 2000, "ctr": 0.02, "position": 8.4}]})
            if dims == ["page"]:
                return FakeResponse(200, {"rows": [
                    {"keys": ["https://shop.test/product/lawn-suit/"], "clicks": 30, "impressions": 900,
                     "ctr": 0.033, "position": 7.2},
                    {"keys": ["https://shop.test/"], "clicks": 10, "impressions": 300, "ctr": 0.033, "position": 2.1}]})
            return FakeResponse(200, {"rows": [{"keys": ["lawn suit"], "clicks": 12, "impressions": 400,
                                                "ctr": 0.03, "position": 6}]})
        with mock.patch("storefront.search_console._google_token", return_value="tok"), \
             mock.patch("storefront.search_console.requests.post", side_effect=fake_post) as post:
            report = search_console.fetch(today=date(2026, 12, 7))
        self.assertTrue(report.ok, report.message)
        self.assertEqual((report.start_date, report.end_date), (date(2026, 11, 7), date(2026, 12, 4)))
        self.assertEqual(report.totals["clicks"], 40)
        self.assertIn("sc-domain%3Ashop.test", post.call_args_list[0].args[0])
        self.assertEqual(search_console.by_path(report)["/product/lawn-suit/"]["clicks"], 30)
        a = seo_audit.get(refresh=True)
        self.assertEqual([r["key"] for r in a["search"]["opportunities"]], ["https://shop.test/product/lawn-suit/"])
        html = self.admin().get(reverse("storefront_seo_dashboard")).content.decode()
        self.assertIn("lawn suit", html)
        self.assertIn("Almost on page 1", html)

    def test_permission_error_is_explained(self):
        with mock.patch("storefront.search_console._google_token", return_value="tok"), \
             mock.patch("storefront.search_console.requests.post",
                        return_value=FakeResponse(403, {"error": {"message": "User does not have sufficient permission"}})):
            r = self.admin().post(reverse("storefront_seo_search_console"))
        self.assertEqual(r.status_code, 302)
        last = SearchConsoleReport.objects.first()
        self.assertFalse(last.ok)
        self.assertIn("add the service account e-mail", last.message)

    def test_daily_task_skips_when_not_set_up(self):
        from storefront.tasks import search_console_refresh
        SeoSettings.objects.filter(pk=1).update(search_console_property="")
        cache.clear()
        with mock.patch("storefront.search_console.fetch") as f:
            search_console_refresh()
        f.assert_not_called()
