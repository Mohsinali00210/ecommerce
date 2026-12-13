"""Phase 1: store pages, cookie consent, clean category URLs, share links + social sources,
accurate sold counts, guest orders, order-tracking privacy, Turnstile, canonical host."""
import json
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse

from accounts.models import Address
from analytics import shares
from analytics.models import OrderAudit, ShareLink
from analytics.tracking import traffic_source
from storefront import consent, pages
from storefront.models import SeoSettings, StorePage
from Web.models import Order, OrderItem

from .test_storefront import ShopBase


class StorePageTests(ShopBase):
    def test_seeded_pages_render_with_seo(self):
        for slug, url in [("about-us", "/about-us/"), ("terms-and-conditions", "/terms-and-conditions/"),
                          ("shipping-policy", "/shipping-policy/"), ("return-policy", "/return-policy/")]:
            self.assertTrue(StorePage.objects.filter(slug=slug).exists(), slug)
            r = Client().get(url)
            self.assertEqual(r.status_code, 200, url)
            html = r.content.decode()
            self.assertIn(f'<link rel="canonical" href="https://shop.test{url}">', html)
            self.assertIn("BreadcrumbList", html)
            self.assertNotIn("{return_days}", html)         # placeholders filled in

    def test_one_address_per_page_and_hidden_pages_404(self):
        r = Client().get("/pages/about-us/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "/about-us/")
        StorePage.objects.filter(slug="about-us").update(is_published=False)
        cache.clear()
        self.assertEqual(Client().get("/about-us/").status_code, 404)

    def test_footer_and_sitemap_list_pages(self):
        html = Client().get("/").content.decode()
        self.assertIn('href="/terms-and-conditions/"', html)
        self.assertIn('href="/return-policy/"', html)
        self.assertNotIn('<a href="#">Careers</a>', html)
        xml = Client().get("/sitemap-pages.xml").content.decode()
        self.assertIn("https://shop.test/shipping-policy/", xml)
        page = StorePage.objects.get(slug="shipping-policy")
        page.noindex = True
        page.save()                    # like the admin form: refreshes the cached sitemap
        self.assertNotIn("/shipping-policy/", Client().get("/sitemap-pages.xml").content.decode())

    def test_text_format_is_safe(self):
        html = pages.render("## Hi\n<script>alert(1)</script> **bold** [ok](/x/) [bad](//evil.com) [js](javascript:x)\n- a\n- b")
        self.assertIn("<h2", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn('<a href="/x/">ok</a>', html)
        self.assertNotIn('href="//evil.com"', html)
        self.assertNotIn('href="javascript', html)
        self.assertIn("<ul><li>a</li><li>b</li></ul>", html)

    def test_admin_edit_page(self):
        c = Client()
        c.force_login(self.root)
        page = StorePage.objects.get(slug="about-us")
        r = c.post(reverse("storefront_page_edit", args=[page.pk]), {
            "title": "About Shan Zee", "slug": "renamed", "body": "Hello from {site_name}.", "meta_title": "",
            "meta_description": "", "is_published": "on", "show_in_footer": "on", "sort_order": 1})
        self.assertEqual(r.status_code, 302)
        page.refresh_from_db()
        self.assertEqual(page.slug, "about-us")              # built-in address can't change
        self.assertIn("Hello from", Client().get("/about-us/").content.decode())


class ConsentTests(ShopBase):
    def setUp(self):
        super().setUp()
        SeoSettings.objects.filter(pk=1).update(google_analytics_id="G-TEST123", cookie_consent_mode="opt_in")
        cache.clear()

    def test_parse(self):
        self.assertEqual(consent.parse("all"), {"analytics": True, "marketing": True})
        self.assertEqual(consent.parse("a1m0"), {"analytics": True, "marketing": False})
        self.assertIsNone(consent.parse("junk"))

    def test_opt_in_waits_for_consent(self):
        html = Client().get("/").content.decode()
        self.assertIn("analytics_storage:'denied'", html)
        self.assertIn('id="szCookie"', html)
        c = Client()
        c.cookies["sz_consent"] = "all"
        html = c.get("/").content.decode()
        self.assertIn("analytics_storage:'granted'", html)
        self.assertRegex(html, r'id="szCookie"[^>]*hidden')

    def test_notice_mode_and_switched_off(self):
        SeoSettings.objects.filter(pk=1).update(cookie_consent_mode="notice")
        cache.clear()
        self.assertIn("analytics_storage:'granted'", Client().get("/").content.decode())
        SeoSettings.objects.filter(pk=1).update(cookie_banner_enabled=False)
        cache.clear()
        self.assertNotIn('id="szCookie"', Client().get("/").content.decode())


class CategoryUrlTests(ShopBase):
    def test_single_category_goes_to_clean_url(self):
        slug = self.cat.slug
        r = Client().get(f"/search-products/?category={self.cat.pk}")
        self.assertEqual((r.status_code, r["Location"]), (301, f"/category/{slug}/"))
        r = Client().get(f"/search-products/?category={slug}&sort=price_low&min_price=100")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(f"/category/{slug}/?"))
        self.assertIn("min_price=100", r["Location"])
        # keyword search inside a category stays a (noindex) search page
        self.assertEqual(Client().get(f"/search-products/?category={slug}&q=lawn").status_code, 200)

    def test_tracking_params_keep_category_indexable(self):
        html = Client().get(f"/category/{self.cat.slug}/?utm_source=facebook&sh=abcdEFGH1234").content.decode()
        self.assertIn('content="index, follow', html)
        html = Client().get(f"/category/{self.cat.slug}/?sort=price_low").content.decode()
        self.assertIn('content="noindex, follow"', html)


class SocialSourceTests(ShopBase):
    def test_network_detection(self):
        self.assertEqual(shares.network_from_referrer("https://l.facebook.com/l.php?u=x"), "facebook")
        self.assertEqual(shares.network_from_referrer("https://www.dropbox.com/s/x"), "")   # not "x.com"
        self.assertEqual(shares.network_from_referrer("https://t.co/abc"), "x")
        self.assertEqual(shares.network_from_ua("Mozilla/5.0 (iPhone) Instagram 300.0"), "instagram")
        self.assertEqual(shares.network_from_ua("Mozilla/5.0 [FBAN/FBIOS;FBAV/400]"), "facebook")
        self.assertEqual(shares.network_from_ua("Mozilla/5.0 musical_ly_2023 BytedanceWebview"), "tiktok")
        self.assertEqual(shares.network_from_utm("instagram_story"), "instagram")
        self.assertEqual(traffic_source("https://www.dropbox.com/x", "shop.test", ""), "referral")
        self.assertEqual(traffic_source("", "shop.test", "", ua="Instagram 300"), "social")
        self.assertEqual(traffic_source("", "shop.test", "utm_source=facebook&utm_medium=cpc"), "campaign")
        self.assertEqual(traffic_source("", "shop.test", "utm_source=facebook&utm_medium=social"), "social")

    def test_share_click_cart_and_order_are_credited(self):
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
        sharer = Client(HTTP_USER_AGENT=ua, HTTP_SEC_FETCH_DEST="document")
        sharer.get("/product/lawn-suit/")
        r = sharer.post(reverse("analytics_share"), json.dumps({"t": "abcdEFGH2345", "n": "whatsapp",
                                                                "p": self.product.pk, "u": "/product/lawn-suit/"}),
                        content_type="application/json")
        self.assertEqual(r.status_code, 204)
        link = ShareLink.objects.get(token="abcdEFGH2345")
        self.assertEqual((link.network, link.product_id), ("whatsapp", self.product.pk))

        friend = Client(HTTP_USER_AGENT=ua, HTTP_SEC_FETCH_DEST="document")
        friend.force_login(self.cust)
        r = friend.get("/product/lawn-suit/?sh=abcdEFGH2345&utm_source=whatsapp&utm_medium=social")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.cookies["sz_sh"].value, "abcdEFGH2345")
        friend.get("/product/lawn-suit/?sh=abcdEFGH2345")          # same browser: one click
        link.refresh_from_db()
        self.assertEqual(link.clicks, 1)

        r = friend.post(reverse("AddToCart"), json.dumps({"product_id": self.product.pk, "variant_id": self.variant.pk,
                                                          "quantity": 1}), content_type="application/json")
        self.assertLess(r.status_code, 300, r.content)
        link.refresh_from_db()
        self.assertEqual(link.add_to_carts, 1)
        resp = self.checkout(friend)
        self.assertEqual(resp.status_code, 201, resp.content)
        link.refresh_from_db()
        self.assertEqual(link.orders, 1)
        self.assertGreater(link.revenue, 0)
        audit = OrderAudit.objects.get(order__user=self.cust)
        self.assertEqual((audit.share_link_id, audit.social_network, audit.traffic_source),
                         (link.pk, "whatsapp", "social"))

    def test_report_page(self):
        c = Client()
        c.force_login(self.root)
        r = c.get(reverse("analytics_social"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Most shared products")
        self.assertEqual(c.get(reverse("analytics_social") + "?format=csv").status_code, 200)

    def test_share_menu_on_product_page(self):
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn('data-net="whatsapp"', html)
        self.assertIn('data-net="instagram"', html)
        self.assertIn('data-share-url="https://shop.test/product/lawn-suit/"', html)


class SoldCountTests(ShopBase):
    def _order(self, **kw):
        o = Order.objects.create(user=self.cust, shipping_address=self.addr, billing_address=self.addr,
                                 total_amount=Decimal("5000"), subtotal=Decimal("5000"), **kw)
        OrderItem.objects.create(order=o, product=self.product, variant=self.variant, quantity=2,
                                 price=Decimal("2500"))
        return o

    def sold(self):
        self.product.refresh_from_db()
        return self.product.sold

    def test_only_confirmed_orders_count(self):
        cod = self._order(payment_method="cod", status="pending")
        self.assertEqual(self.sold(), 2)
        unpaid = self._order(payment_method="online", payment_status="pending")
        self.assertEqual(self.sold(), 2)                      # unpaid online order: not sold yet
        unpaid.payment_status = "paid"
        unpaid.save()
        self.assertEqual(self.sold(), 4)
        cod.status = "cancelled"
        cod.save()
        self.assertEqual(self.sold(), 2)
        # stock corrections in the admin never change the sold count
        from Web.models import adjust_variant_stock
        adjust_variant_stock(self.variant.pk, 5)
        self.assertEqual(self.sold(), 2)

    def test_recalculate_command_and_label(self):
        from django.core.management import call_command

        from products.models import Product
        self._order(payment_method="cod")
        Product.objects.filter(pk=self.product.pk).update(sold=999)
        call_command("recalculate_sold", stdout=mock.MagicMock())
        self.assertEqual(self.sold(), 2)
        self.assertIn("2 sold", Client().get("/product/lawn-suit/").content.decode())
        self.store.sold_count_min = 5
        self.store.save()
        self.assertNotIn("2 sold", Client().get("/product/lawn-suit/").content.decode())


class GuestOrderAndTrackingTests(ShopBase):
    def guest_order(self, client=None):
        addr = Address.objects.create(user=None, full_name="Guest Buyer", phone="0300 1234567",
                                      street_address="House 9, Street 4", city="Karachi", postal_code="75000")
        o = Order.objects.create(user=None, guest_name="Guest Buyer", guest_email="g@x.com",
                                 guest_phone="0300-1234567", shipping_address=addr, billing_address=addr,
                                 payment_method="cod", total_amount=Decimal("2500"), subtotal=Decimal("2500"))
        OrderItem.objects.create(order=o, product=self.product, variant=self.variant, quantity=1,
                                 price=Decimal("2500"))
        return o

    def account_order(self):
        o = Order.objects.create(user=self.cust, shipping_address=self.addr, billing_address=self.addr,
                                 payment_method="cod", total_amount=Decimal("2500"), subtotal=Decimal("2500"))
        OrderItem.objects.create(order=o, product=self.product, variant=self.variant, quantity=1,
                                 price=Decimal("2500"))
        return o

    def track(self, client, number):
        return client.get(reverse("home:track-order-api") + f"?q={number}").json()

    def test_account_order_is_limited_unless_owner(self):
        o = self.account_order()
        data = self.track(Client(), o.order_number)
        self.assertEqual(data["order"]["access"], "limited")
        for hidden in ("items", "total_amount", "payment_method_label", "shipping_address"):
            self.assertNotIn(hidden, data["order"])
        self.assertTrue(data["can_sign_in"])
        self.assertEqual(data["order"]["items_count"], 1)
        other = self.track(self.cust_client(self.other), o.order_number)
        self.assertEqual(other["order"]["access"], "limited")
        self.assertNotIn("can_verify", other)
        mine = self.track(self.cust_client(), o.order_number)
        self.assertEqual(mine["order"]["access"], "full")
        self.assertEqual(mine["order"]["shipping_address"]["city"], "Lahore")

    def test_guest_order_verify_with_phone(self):
        o = self.guest_order()
        c = Client()
        data = self.track(c, o.order_number)
        self.assertEqual(data["order"]["access"], "limited")
        self.assertTrue(data["can_verify"])
        url = reverse("home:track-order-verify")
        r = c.post(url, json.dumps({"q": o.order_number, "contact": "0311 0000000"}), content_type="application/json")
        self.assertEqual(r.status_code, 400)
        r = c.post(url, json.dumps({"q": o.order_number, "contact": "+92 300 1234567"}),
                   content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["order"]["access"], "full")
        # now listed under My Orders on this browser, and tracking shows full details
        self.assertContains(c.get(reverse("home:Orders")), o.order_number)
        self.assertEqual(self.track(c, o.order_number)["order"]["access"], "full")

    def test_verify_refuses_account_orders_and_locks_after_attempts(self):
        url = reverse("home:track-order-verify")
        acc = self.account_order()
        r = Client().post(url, json.dumps({"q": acc.order_number, "contact": "0300"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        o = self.guest_order()
        c = Client()
        for _ in range(5):
            c.post(url, json.dumps({"q": o.order_number, "contact": "03119999999"}), content_type="application/json")
        r = c.post(url, json.dumps({"q": o.order_number, "contact": "03001234567"}), content_type="application/json")
        self.assertEqual(r.status_code, 429)

    def test_guest_orders_page_survives_session_end(self):
        from Web import guest
        o = self.guest_order()
        c = Client()
        c.get("/")                                                   # session
        factory_req = RequestFactory().get("/")
        factory_req.session = c.session
        factory_req.COOKIES = {}
        guest.remember_order(factory_req, o)
        from django.core import signing
        c.cookies[guest.COOKIE] = signing.dumps([o.pk], salt=guest.COOKIE_SALT)
        r = c.get(reverse("home:Orders"))
        self.assertContains(r, o.order_number)
        self.assertContains(r, "/order/view/")
        # forget on a shared computer
        r = c.post(reverse("home:Orders"), {"action": "forget"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.cookies[guest.COOKIE].value, "")

    def test_signed_out_my_orders_without_orders(self):
        r = Client().get(reverse("home:Orders"))
        self.assertEqual(r.status_code, 200)                         # guest checkout is on by default
        self.assertContains(r, "No orders on this browser yet")


class SpamTests(ShopBase):
    def setUp(self):
        super().setUp()
        self.store.turnstile_enabled = True
        self.store.turnstile_site_key = "0x4AAAAAAAsite"
        self.store.turnstile_secret_key = "0x4AAAAAAAsecret"
        self.store.turnstile_forms = ["contact", "newsletter"]
        self.store.save()

    def test_widget_and_server_check(self):
        html = Client().get(reverse("home:Contact")).content.decode()
        self.assertIn('class="sz-turnstile', html)
        self.assertNotIn("0x4AAAAAAAsecret", html)                  # the secret never reaches the browser
        with mock.patch("adminpanel.spam.verify_token", return_value=False):
            r = Client().post(reverse("subscribe"), {"email": "a@b.com", "cf-turnstile-response": "tok"})
        self.assertEqual(r.status_code, 400)
        with mock.patch("adminpanel.spam.verify_token", return_value=True):
            r = Client().post(reverse("subscribe"), {"email": "a@b.com", "cf-turnstile-response": "tok"})
        self.assertEqual(r.status_code, 200)

    def test_honeypot_and_forms_not_selected(self):
        self.store.turnstile_enabled = False
        self.store.save()
        r = Client().post(reverse("subscribe"), {"email": "bot@b.com", "website": "http://spam"})
        self.assertEqual(r.status_code, 400)
        html = Client().get("/").content.decode()
        self.assertNotIn("challenges.cloudflare.com", html)         # nothing loads when off

    def test_secret_kept_when_left_empty(self):
        c = Client()
        c.force_login(self.root)
        from adminpanel.views_system import StoreSettingsForm
        s = type(self.store).objects.get(pk=1)
        data = {f: getattr(s, f) for f in StoreSettingsForm.Meta.fields if not isinstance(getattr(s, f), bool)}
        data.update({k: "on" for k in StoreSettingsForm.Meta.fields if getattr(s, k) is True})
        data["turnstile_secret_key"] = ""
        data["email_statuses"] = s.email_statuses
        data["turnstile_forms"] = ["contact"]
        data = {k: v for k, v in data.items() if v is not None}
        form = StoreSettingsForm(data, instance=s)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        s.refresh_from_db()
        self.assertEqual(s.turnstile_secret_key, "0x4AAAAAAAsecret")


@override_settings(DEBUG=False, SITE_URL="https://shop.test", CANONICAL_HOST="", CANONICAL_HOST_REDIRECT=True)
class CanonicalHostTests(ShopBase):
    def test_www_redirects_once(self):
        from django.http import HttpResponse

        from shanzeeecommerce.middleware import CanonicalHostMiddleware
        mw = CanonicalHostMiddleware(lambda r: HttpResponse("ok"))
        r = mw(RequestFactory().get("/product/x/?a=1", HTTP_HOST="www.shop.test"))
        self.assertEqual((r.status_code, r["Location"]), (301, "https://shop.test/product/x/?a=1"))
        r = mw(RequestFactory().get("/", HTTP_HOST="shop.test"))
        self.assertEqual(r.status_code, 200)
        r = mw(RequestFactory().get("/", HTTP_HOST="127.0.0.1"))
        self.assertEqual(r.status_code, 200)


class SocialImageTests(ShopBase):
    def test_default_card(self):
        html = Client().get("/about-us/").content.decode()
        self.assertIn('og-default', html)
        self.assertIn('<meta property="og:image:width" content="1200">', html)
