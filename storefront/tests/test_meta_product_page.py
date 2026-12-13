"""Meta Pixel on real-looking product pages: brand, images, promotion, variant URL, signed in/out.

Run:  python manage.py test storefront.tests.test_meta_product_page
"""
import io
import json
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.utils import timezone

from payments.tests.test_orders_payments import Base as PaymentBase, png_bytes
from products.models import Brand, Category, Product, ProductImage, Promotion
from storefront.models import SeoSettings

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def ok_reply():
    r = mock.Mock(status_code=200, content=b"{}")
    r.json.return_value = {"events_received": 1}
    return r


@override_settings(SECURE_SSL_REDIRECT=False)
class MetaProductPageTests(PaymentBase):
    def setUp(self):
        super().setUp()
        from analytics.models import AnalyticsSettings
        a = AnalyticsSettings.get()
        a.geo_provider = "none"
        a.save()
        s = SeoSettings.get()
        s.meta_pixel_enabled, s.meta_pixel_id = True, "1234567890123456"
        s.meta_capi_enabled, s.meta_capi_token = True, "EAAtoken"
        s.meta_test_event_code = "TEST123"
        s.save()
        brand = Brand.objects.create(name="Khaadi")
        cat = Category.objects.create(name="Kurtas")
        Product.objects.filter(pk=self.product.pk).update(slug="lawn-suit", brand=brand, description="Nice lawn")
        self.product.refresh_from_db()
        self.product.category.add(cat)
        ProductImage.objects.create(product=self.product,
                                    image=SimpleUploadedFile("a.png", png_bytes(), content_type="image/png"))
        promo = Promotion.objects.create(name="Eid", discount_type="percentage", discount_value=Decimal("10"),
                                         start_date=timezone.now() - timedelta(days=1),
                                         end_date=timezone.now() + timedelta(days=1))
        promo.products.add(self.product)
        p = mock.patch("storefront.meta.requests.post", return_value=ok_reply())
        self.mpost = p.start()
        self.addCleanup(p.stop)

    def browser(self):
        c = Client(HTTP_USER_AGENT=CHROME)
        c.cookies["sz_consent"] = "all"      # cookies accepted: server events only run after that
        return c

    def check(self, client, url):
        with self.captureOnCommitCallbacks(execute=True):
            r = client.get(url)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('fbq("init", "1234567890123456"', html, "Pixel base code missing on " + url)
        events = json.loads(re.search(r'id="sz-meta-events" type="application/json">(.*?)</script>', html).group(1))
        names = [e["name"] for e in events]
        self.assertIn("ViewContent", names, url)
        sent = [e for call in self.mpost.call_args_list for e in call.kwargs["json"]["data"]]
        self.assertIn("ViewContent", [e["event_name"] for e in sent], url)
        self.assertTrue(all(call.kwargs["json"].get("test_event_code") == "TEST123"
                            for call in self.mpost.call_args_list))
        vc = next(e for e in sent if e["event_name"] == "ViewContent")
        self.assertTrue(vc["event_source_url"].endswith(url), vc["event_source_url"])
        return vc

    def test_product_page_signed_out(self):
        vc = self.check(self.browser(), "/product/lawn-suit/")
        self.assertEqual(vc["custom_data"]["value"], 2250.0)        # promotion price

    def test_variant_url_signed_in(self):
        c = self.browser()
        c.force_login(self.cust)
        self.check(c, "/product/lawn-suit/LS-M/")

    def test_quick_view_has_no_pixel_but_does_not_break(self):
        r = Client(HTTP_USER_AGENT=CHROME).get(f"/product/{self.product.pk}/quick-view/")
        self.assertEqual(r.status_code, 200)
