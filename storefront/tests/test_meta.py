"""Meta Pixel + Conversions API: page events, AJAX add to cart, checkout, purchase, deduplication ids.

Run:  python manage.py test storefront.tests.test_meta
"""
import hashlib
import json
from unittest import mock

from django.test import Client, override_settings
from django.urls import reverse

from payments.tests.test_orders_payments import Base as PaymentBase
from storefront import meta
from storefront.models import MetaEventLog, SeoSettings

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def ok_reply():
    r = mock.Mock(status_code=200, content=b"{}")
    r.json.return_value = {"events_received": 1, "fbtrace_id": "x"}
    return r


@override_settings(SECURE_SSL_REDIRECT=False)
class MetaTests(PaymentBase):
    def setUp(self):
        super().setUp()
        s = SeoSettings.get()
        s.meta_pixel_enabled, s.meta_pixel_id = True, "1234567890123456"
        s.meta_capi_enabled, s.meta_capi_token = True, "EAAtoken"
        s.save()
        type(self.product).objects.filter(pk=self.product.pk).update(slug="lawn-suit")
        from analytics.models import AnalyticsSettings
        a = AnalyticsSettings.get()
        a.geo_provider = "none"
        a.save()
        self.post = mock.patch("storefront.meta.requests.post", return_value=ok_reply())
        self.mpost = self.post.start()
        self.addCleanup(self.post.stop)

    def client_(self, user=None):
        c = Client(REMOTE_ADDR="8.8.8.8", HTTP_USER_AGENT=CHROME, HTTP_SEC_FETCH_DEST="document")
        c.cookies["sz_consent"] = "all"      # cookies accepted: server events only run after that
        c.cookies["_fbp"] = "fb.1.1700000000000.123"
        if user:
            c.force_login(user)
        return c

    def sent(self, name):
        out = []
        for call in self.mpost.call_args_list:
            for e in call.kwargs["json"]["data"]:
                if e["event_name"] == name:
                    out.append(e)
        return out

    def test_product_page_view_content_deduplicated(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client_().get("/product/lawn-suit/")
        self.assertContains(r, 'fbq("init", "1234567890123456"')
        events = json.loads(r.content.decode().split('id="sz-meta-events" type="application/json">')[1].split("<")[0])
        vc = next(e for e in events if e["name"] == "ViewContent")
        server = self.sent("ViewContent")[0]
        self.assertEqual(server["event_id"], vc["id"])                        # same id -> Meta keeps one
        self.assertEqual(server["custom_data"]["content_ids"], ["LS"])
        self.assertEqual(server["user_data"]["client_ip_address"], "8.8.8.8")
        self.assertEqual(server["user_data"]["fbp"], "fb.1.1700000000000.123")
        url = self.mpost.call_args.args[0]
        self.assertEqual(url, "https://graph.facebook.com/v22.0/1234567890123456/events")

    def test_add_to_cart_checkout_and_purchase(self):
        c = self.client_(self.cust)
        with self.captureOnCommitCallbacks(execute=True):
            c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                     "quantity": 2}), content_type="application/json")
        atc = self.sent("AddToCart")[0]
        self.assertEqual(atc["custom_data"]["value"], 5000.0)
        self.assertEqual(atc["user_data"]["em"], [hashlib.sha256(b"ali@x.com").hexdigest()])
        pending = c.get(reverse("storefront_meta_pending")).json()["events"]
        self.assertEqual([e["id"] for e in pending], [atc["event_id"]])
        self.assertEqual(c.get(reverse("storefront_meta_pending")).json()["events"], [])   # shown once
        from Web.models import CartItem
        CartItem.objects.all().delete()
        self.session_items(c)
        with self.captureOnCommitCallbacks(execute=True):
            page = c.get(reverse("home:MyCheckoutPage"))
        self.assertContains(page, "InitiateCheckout")
        self.assertEqual(self.sent("InitiateCheckout")[0]["custom_data"]["num_items"], 1)
        r = self.checkout(c)
        self.assertEqual(r.status_code, 201, r.content)
        purchase = self.sent("Purchase")[0]
        from Web.models import Order
        order = Order.objects.get()
        self.assertEqual(purchase["custom_data"]["order_id"], order.order_number)
        self.assertEqual(purchase["custom_data"]["value"], float(order.total_amount))
        self.assertIn("ct", purchase["user_data"])                            # hashed city from the address
        self.assertTrue(MetaEventLog.objects.filter(event_name="Purchase", ok=True).exists())

    def test_off_means_nothing(self):
        s = SeoSettings.get()
        s.meta_pixel_enabled = s.meta_capi_enabled = False
        s.save()
        r = self.client_().get("/product/lawn-suit/")
        self.assertNotContains(r, "fbevents.js")
        self.assertFalse(self.mpost.called)

    def test_helpers_and_admin(self):
        self.assertEqual(meta.normalize_phone("0300-1234567"), "923001234567")
        self.assertEqual(meta.normalize_phone("+92 300 1234567"), "923001234567")
        admin = Client()
        admin.force_login(self.root)
        self.assertContains(admin.get(reverse("storefront_meta")), "Setup steps")
        r = admin.post(reverse("storefront_meta"), {"action": "test"}, follow=True)
        self.assertContains(r, "Received 1 event")


@override_settings(SECURE_SSL_REDIRECT=False)
class PrivacyPolicyTests(PaymentBase):
    def test_policy_follows_settings(self):
        r = Client().get(reverse("storefront_privacy"))
        self.assertContains(r, "Privacy Policy")
        self.assertNotContains(r, "Meta Pixel")
        s = SeoSettings.get()
        s.meta_pixel_enabled, s.meta_pixel_id = True, "1234567890123456"
        s.save()
        r = Client().get(reverse("storefront_privacy"))
        self.assertContains(r, "We use the <b>Meta Pixel</b>")
        self.assertContains(r, "They send Meta")
        self.assertContains(Client().get("/"), reverse("storefront_privacy"))
