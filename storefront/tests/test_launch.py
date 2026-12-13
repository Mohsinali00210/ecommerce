"""Launch checks: guest COD checkout on a phone (with real CSRF checks), Meta Pixel + Conversions
API for all five events with matching ids, GA4 ecommerce events, sitemap, Product schema, gzip.

Run:  python manage.py test storefront.tests.test_launch
"""
import json
import re
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import Address, User
from payments.tests.test_orders_payments import Base as PaymentBase
from products.models import Category
from storefront.models import SeoSettings
from Web.models import Order

IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/17.0 Mobile/15E148 Safari/604.1")


def ok_reply():
    r = mock.Mock(status_code=200, content=b"{}")
    r.json.return_value = {"events_received": 1}
    return r


@override_settings(SECURE_SSL_REDIRECT=False)
class LaunchBase(PaymentBase):
    def setUp(self):
        super().setUp()
        type(self.product).objects.filter(pk=self.product.pk).update(slug="lawn-suit")
        self.product.refresh_from_db()
        from analytics.models import AnalyticsSettings
        a = AnalyticsSettings.get()
        a.geo_provider = "none"
        a.save()

    def phone(self, csrf=True):
        c = Client(enforce_csrf_checks=csrf, HTTP_USER_AGENT=IPHONE, REMOTE_ADDR="8.8.8.8",
                   HTTP_SEC_FETCH_DEST="document")
        c.cookies["sz_consent"] = "all"      # visitor accepted cookies (Meta / GA only run after that)
        return c

    @staticmethod
    def token(client):
        return client.cookies["csrftoken"].value


class GuestCheckoutTests(LaunchBase):
    """Guest checkout keeps everything in the browser session: no account is created."""

    def guest_order(self, email="guest@example.com"):
        c = self.phone()
        page = c.get("/product/lawn-suit/")
        self.assertContains(page, "const GUEST_CHECKOUT = true")
        tok = self.token(c)
        # 1) add to cart while signed out -> session cart
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                     "quantity": 1}),
                   content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        self.assertEqual(r.status_code, 200, r.content)
        item_id = r.json()["item_id"]
        # 2) cart page and "proceed to checkout"
        self.assertContains(c.get(reverse("home:MyCart")), "Lawn Suit")
        r = c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": item_id, "product_id": self.product.pk, "variant_id": self.variant.pk, "quantity": 1}]}),
            content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        self.assertEqual(r.status_code, 200, r.content)
        # 3) checkout page lists the item and shows the guest e-mail box
        page = c.get(reverse("home:MyCheckoutPage"))
        self.assertContains(page, 'id="guestEmail"')
        self.assertContains(page, "Lawn Suit")
        self.assertNotContains(page, 'id="addressSelect"')          # guests type the address, no saved list
        tok = self.token(c)
        # 4) address + COD order
        r = c.post(reverse("add_address"), json.dumps({
            "address_type": "shipping", "full_name": "Ayesha Khan", "phone": "03001234567",
            "street_address": "House 1, Street 2", "city": "Lahore", "state": "Punjab", "postal_code": "54000",
            "country": "Pakistan"}), content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        self.assertLess(r.status_code, 300, r.content)
        addr_id = r.json()["address"]["id"]
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(reverse("place_order"), json.dumps({"address_id": addr_id, "payment_method": "cod",
                                                           "guest_email": email}),
                       content_type="application/json", HTTP_X_CSRFTOKEN=tok)
        return c, r

    def test_complete_guest_cod_order_on_mobile(self):
        users_before = User.objects.count()
        c, r = self.guest_order()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(User.objects.count(), users_before)                        # no account created
        order = Order.objects.get()
        self.assertEqual((order.user_id, order.payment_method, order.status), (None, "cod", "pending"))
        self.assertEqual((order.guest_name, order.guest_email, order.guest_phone),
                         ("Ayesha Khan", "guest@example.com", "03001234567"))
        self.assertTrue(any("guest@example.com" in m.to for m in mail.outbox))       # confirmation e-mail
        conf = c.get(reverse("OrderConfirmation") + f"?order_id={order.pk}")
        self.assertContains(conf, "Ayesha Khan")
        self.assertContains(conf, "guest@example.com")
        # another browser can not open it
        self.assertEqual(self.phone().get(reverse("OrderConfirmation") + f"?order_id={order.pk}").status_code, 404)
        from analytics.models import OrderAudit
        self.assertEqual(OrderAudit.objects.get(order=order).device, "mobile")
        from Web.models import CartItem
        self.assertFalse(CartItem.objects.filter(cart__user__isnull=True, product=self.product).exists())

    def test_guest_gets_status_change_emails(self):
        self.guest_order()
        order = Order.objects.get()
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            order.status = "shipped"
            order.save()
        self.assertTrue(any("guest@example.com" in m.to for m in mail.outbox), [m.to for m in mail.outbox])

    def test_order_without_email(self):
        _, r = self.guest_order(email="")
        self.assertEqual(r.status_code, 201, r.content)
        order = Order.objects.get()
        self.assertEqual(order.guest_email, "")
        self.assertFalse(any("confirmed" in m.subject for m in mail.outbox))

    def test_guest_off_requires_login(self):
        self.store.guest_checkout_enabled = False
        self.store.save()
        c = self.phone(csrf=False)
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk}), content_type="application/json")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(c.get(reverse("home:MyCheckoutPage")).status_code, 302)       # sent to login

    def test_buy_now_signed_out_then_sign_in_keeps_the_item(self):
        """The old bug: Buy Now as a visitor, sign in, and checkout was empty the first time."""
        c = self.phone(csrf=False)
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                     "quantity": 2}), content_type="application/json")
        c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": r.json()["item_id"], "product_id": self.product.pk, "variant_id": self.variant.pk,
             "quantity": 2}]}), content_type="application/json")
        c.post(reverse("login"), {"username": "ali@x.com", "password": "Pw-Strong-123"})
        page = c.get(reverse("home:MyCheckoutPage"))
        self.assertContains(page, "Lawn Suit")                                           # first time already
        from Web.models import CartItem
        self.assertTrue(CartItem.objects.filter(cart__user=self.cust, product=self.product, quantity=2).exists())

    def test_buy_now_signed_in_first_time(self):
        c = self.phone(csrf=False)
        c.force_login(self.cust)
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                     "quantity": 1}), content_type="application/json")
        c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": r.json()["item_id"], "product_id": self.product.pk, "variant_id": self.variant.pk,
             "quantity": 1}]}), content_type="application/json")
        page = c.get(reverse("home:MyCheckoutPage"))
        self.assertContains(page, "Lawn Suit")
        self.assertContains(page, 'id="addressSelect"')             # signed in: saved addresses

    def test_featured_products_can_be_bought(self):
        type(self.product).objects.filter(pk=self.product.pk).update(status="featured")
        c = self.phone(csrf=False)
        c.force_login(self.cust)
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk}),
                   content_type="application/json")
        c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": r.json()["item_id"], "product_id": self.product.pk, "variant_id": self.variant.pk,
             "quantity": 1}]}), content_type="application/json")
        self.assertContains(c.get(reverse("home:MyCart")), "Lawn Suit")
        self.assertContains(c.get(reverse("home:MyCheckoutPage")), "Lawn Suit")

    def test_bots_cannot_use_the_cart(self):
        c = Client(HTTP_USER_AGENT="Mozilla/5.0 (compatible; Googlebot/2.1)")
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk}), content_type="application/json")
        self.assertEqual(r.status_code, 401)


class MetaAndGa4Tests(LaunchBase):
    def setUp(self):
        super().setUp()
        s = SeoSettings.get()
        s.meta_pixel_enabled, s.meta_pixel_id = True, "1234567890123456"
        s.meta_capi_enabled, s.meta_capi_token = True, "EAAtoken"
        s.google_analytics_id = "G-TEST12345"
        s.save()
        p = mock.patch("storefront.meta.requests.post", return_value=ok_reply())
        self.mpost = p.start()
        self.addCleanup(p.stop)

    def server_ids(self, name):
        return [e["event_id"] for call in self.mpost.call_args_list for e in call.kwargs["json"]["data"]
                if e["event_name"] == name]

    def test_all_five_events_browser_and_server_with_same_ids(self):
        c = self.phone(csrf=False)
        with self.captureOnCommitCallbacks(execute=True):
            page = c.get("/product/lawn-suit/")
        html = page.content.decode()
        pv_id = re.search(r'fbq\("track", "PageView", \{\}, \{eventID: "([^"]+)"\}\)', html).group(1)
        pv_id = json.loads('"%s"' % pv_id)          # decode JS escapes, as the browser does
        self.assertIn(pv_id, self.server_ids("PageView"))                                  # 1 PageView
        events = json.loads(re.search(r'id="sz-meta-events" type="application/json">(.*?)</script>', html).group(1))
        self.assertEqual(self.server_ids("ViewContent"), [e["id"] for e in events if e["name"] == "ViewContent"])  # 2
        self.assertContains(page, 'gtag("event", GA[e.name], toGa(e))')                   # GA4 view_item
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk,
                                                         "variant_id": self.variant.pk}),
                       content_type="application/json")
        pending = c.get(reverse("storefront_meta_pending")).json()["events"]
        self.assertEqual([e["id"] for e in pending], self.server_ids("AddToCart"))         # 3 AddToCart
        c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": r.json()["item_id"], "product_id": self.product.pk, "variant_id": self.variant.pk,
             "quantity": 1}]}), content_type="application/json")
        with self.captureOnCommitCallbacks(execute=True):
            page = c.get(reverse("home:MyCheckoutPage"))
        events = json.loads(re.search(r'id="sz-meta-events" type="application/json">(.*?)</script>',
                                      page.content.decode()).group(1))
        self.assertEqual(self.server_ids("InitiateCheckout"),
                         [e["id"] for e in events if e["name"] == "InitiateCheckout"])     # 4 InitiateCheckout


@override_settings(SECURE_SSL_REDIRECT=False)
class PurchaseEventTests(TransactionTestCase):
    """Real commits (like production): the Purchase event is queued when the order commits,
    inside the order request, and shown on the confirmation page with the server's id."""

    serialized_rollback = True      # put back the data migrations' rows (gateways, tariffs, roles) afterwards

    def setUp(self):
        from allauth.socialaccount.models import SocialApp
        from django.core.cache import cache
        from analytics.models import AnalyticsSettings
        from products.models import Product, ProductVariant
        cache.clear()
        SocialApp.objects.create(provider="google", name="Google", client_id="x", secret="y")
        self.product = Product.objects.create(name="Lawn Suit", sku="LS", price=Decimal("2500"), stock_quantity=10,
                                              status="active", slug="lawn-suit")
        self.variant = ProductVariant.objects.create(product=self.product, name="M", sku="LS-M",
                                                     price=Decimal("2500"), stock_quantity=10)
        a = AnalyticsSettings.get()
        a.geo_provider = "none"
        a.save()
        s = SeoSettings.get()
        s.meta_pixel_enabled, s.meta_pixel_id = True, "1234567890123456"
        s.meta_capi_enabled, s.meta_capi_token = True, "EAAtoken"
        s.save()
        p = mock.patch("storefront.meta.requests.post", return_value=ok_reply())
        self.mpost = p.start()
        self.addCleanup(p.stop)

    def test_purchase_browser_and_server_ids_match(self):
        c = Client(HTTP_USER_AGENT=IPHONE, REMOTE_ADDR="8.8.8.8", HTTP_SEC_FETCH_DEST="document")
        c.cookies["sz_consent"] = "all"      # cookies accepted
        r = c.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk}),
                   content_type="application/json")
        c.post(reverse("SaveCheckoutSession"), json.dumps({"items": [
            {"cart_item_id": r.json()["item_id"], "product_id": self.product.pk, "variant_id": self.variant.pk,
             "quantity": 1}]}), content_type="application/json")
        ar = c.post(reverse("add_address"), json.dumps({
            "address_type": "shipping", "full_name": "Ali Raza", "phone": "03001234567", "street_address": "House 1, Street 2", "city": "Lahore",
            "postal_code": "54000", "country": "Pakistan"}), content_type="application/json")
        self.assertLess(ar.status_code, 300, ar.content)
        addr_id = ar.json()["address"]["id"]
        r = c.post(reverse("place_order"), json.dumps({"address_id": addr_id, "payment_method": "cod"}),
                   content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        conf = c.get(reverse("OrderConfirmation") + f"?order_id={r.json()['order_id']}")
        events = json.loads(re.search(r'id="sz-meta-events" type="application/json">(.*?)</script>',
                                      conf.content.decode()).group(1))
        purchase = [e for e in events if e["name"] == "Purchase"]
        server = [e for call in self.mpost.call_args_list for e in call.kwargs["json"]["data"]
                  if e["event_name"] == "Purchase"]
        self.assertEqual([e["id"] for e in purchase], [e["event_id"] for e in server])
        order = Order.objects.get()
        self.assertEqual(purchase[0]["data"]["order_id"], order.order_number)     # GA4 transaction_id
        self.assertEqual(server[0]["custom_data"]["value"], float(order.total_amount))


class SitemapSchemaPerformanceTests(LaunchBase):
    def setUp(self):
        super().setUp()
        s = SeoSettings.get()
        s.site_address = "https://shop.test"
        s.save()

    def test_new_products_and_categories_are_in_the_sitemap(self):
        cat = Category.objects.create(name="Kurtas")
        empty = Category.objects.create(name="Empty")
        new = type(self.product).objects.create(name="New Kurta", sku="NK1", price=Decimal("1800"),
                                                stock_quantity=4, status="active", slug="new-kurta")
        new.category.add(cat)
        xml = self.client.get("/sitemap-products.xml").content.decode()
        self.assertIn("https://shop.test/product/new-kurta/", xml)
        xml = self.client.get("/sitemap-categories.xml").content.decode()
        self.assertIn("https://shop.test/category/kurtas/", xml)          # slug URL, no ids
        self.assertNotIn("/category/empty/", xml)
        self.assertIn("<lastmod>", xml)
        index = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("https://shop.test/sitemap-products.xml", index)
        self.assertIn("Sitemap: https://shop.test/sitemap.xml", self.client.get("/robots.txt").content.decode())

    def test_product_schema(self):
        html = self.client.get("/product/lawn-suit/").content.decode()
        ld = next(json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
                  if '"Product"' in b)
        product = next(n for n in ld["@graph"] if n.get("@type") == "Product")
        self.assertEqual((product["sku"], product["mpn"]), ("LS", "LS"))
        offer = product["offers"]
        self.assertEqual(offer["priceCurrency"], "PKR")
        self.assertIn("priceValidUntil", offer)
        self.assertIn("shippingDetails", offer)
        self.assertIn("availability", offer)

    def test_gzip(self):
        r = self.client.get("/product/lawn-suit/", HTTP_ACCEPT_ENCODING="gzip")
        self.assertEqual(r.get("Content-Encoding"), "gzip")
