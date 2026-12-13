"""Category / brand slug URLs, Best deals & New arrivals search, shipping tax, product-page
quantity total, and admin soft delete for products / categories / brands / orders.

Run:  python manage.py test storefront.tests.test_catalog_features
"""
import json
from datetime import timedelta
from decimal import Decimal

from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from payments.tests.test_orders_payments import Base as PaymentBase
from products.models import Brand, Category, Product
from Web.models import Order


@override_settings(SECURE_SSL_REDIRECT=False)
class Base(PaymentBase):
    def setUp(self):
        super().setUp()
        from analytics.models import AnalyticsSettings
        a = AnalyticsSettings.get()
        a.geo_provider = "none"
        a.save()
        Product.objects.filter(pk=self.product.pk).update(slug="lawn-suit")
        self.product.refresh_from_db()
        self.admin = Client()
        self.admin.force_login(self.root)


class SlugTests(Base):
    def test_slugs_made_from_names_and_unique(self):
        a = Category.objects.create(name="Women Lawn")
        b = Category.objects.create(name="Women Lawn", parent=a)          # same name, other parent
        self.assertEqual(a.slug, "women-lawn")
        self.assertEqual(b.slug, "women-lawn-2")
        self.assertEqual(Brand.objects.create(name="Gul Ahmed").slug, "gul-ahmed")
        self.assertEqual(Category.objects.create(name="لان").slug, "لان")   # Urdu names work

    def test_category_and_brand_pages_by_slug(self):
        cat = Category.objects.create(name="Kurtas")
        sub = Category.objects.create(name="Short Kurtas", parent=cat)
        brand = Brand.objects.create(name="Sana Safinaz")
        self.product.category.add(sub)
        Product.objects.filter(pk=self.product.pk).update(brand=brand)
        r = self.client.get("/category/kurtas/")                          # parent shows sub-category products
        self.assertContains(r, "Lawn Suit")
        self.assertContains(r, "<h1")
        self.assertContains(self.client.get("/brand/sana-safinaz/"), "Lawn Suit")
        self.assertEqual(self.client.get("/category/nope/").status_code, 404)
        # old id links -> clean URL, permanently
        r = self.client.get(f"/search-products/?category={cat.pk}")
        self.assertEqual((r.status_code, r["Location"]), (301, "/category/kurtas/"))
        # filter checkboxes post slugs, never ids
        # (a single category now 301s to its clean URL: /category/short-kurtas/)
        r = self.client.get("/search-products/", {"category": "short-kurtas"}, follow=True)
        self.assertEqual(r.redirect_chain, [("/category/short-kurtas/", 301)])
        self.assertContains(r, 'value="short-kurtas"')
        self.assertContains(r, "Lawn Suit")
        # menu API returns the slug URL
        data = self.client.get(reverse("get_cat")).json()["categories"]
        self.assertIn("/category/short-kurtas/", [c["url"] for c in data])

    def test_sitemap_and_canonical_use_slugs(self):
        from storefront.models import SeoSettings
        s = SeoSettings.get()
        s.site_address = "https://shop.test"
        s.save()
        cat = Category.objects.create(name="Kurtas")
        self.product.category.add(cat)
        xml = self.client.get("/sitemap-categories.xml").content.decode()
        self.assertIn("https://shop.test/category/kurtas/", xml)
        self.assertNotIn("?category=", xml)
        page = self.client.get("/category/kurtas/").content.decode()
        self.assertIn('rel="canonical" href="https://shop.test/category/kurtas/"', page)


class DealsAndNewArrivalsTests(Base):
    def setUp(self):
        super().setUp()
        old = timezone.now() - timedelta(days=90)
        self.plain = Product.objects.create(name="Plain Shirt", sku="PS", price=Decimal("1000"), stock_quantity=5,
                                            status="active", slug="plain-shirt")
        self.deal = Product.objects.create(name="Deal Shirt", sku="DS", price=Decimal("1000"), stock_quantity=5,
                                           status="active", slug="deal-shirt", compare_at_price=Decimal("1500"))
        Product.objects.filter(pk__in=[self.plain.pk, self.deal.pk, self.product.pk]).update(created_at=old)
        self.fresh = Product.objects.create(name="Fresh Shirt", sku="FS", price=Decimal("1000"), stock_quantity=5,
                                            status="active", slug="fresh-shirt")

    def test_best_deals(self):
        r = self.client.get("/search-products/", {"deals": "1"})
        self.assertContains(r, "Best Deals")
        self.assertContains(r, "Deal Shirt")
        self.assertNotContains(r, "Plain Shirt")
        r = self.client.get("/best-deals/")                                 # old link
        self.assertEqual(r.status_code, 302)
        self.assertIn("deals=1", r["Location"])

    def test_promotion_counts_as_deal(self):
        from products.models import Promotion
        promo = Promotion.objects.create(name="Eid", discount_type="percentage", discount_value=Decimal("10"),
                                         start_date=timezone.now() - timedelta(days=1),
                                         end_date=timezone.now() + timedelta(days=1))
        promo.products.add(self.plain)
        self.assertContains(self.client.get("/search-products/", {"deals": "1"}), "Plain Shirt")

    def test_new_arrivals(self):
        r = self.client.get("/search-products/", {"new": "1"})
        self.assertContains(r, "New Arrivals")
        self.assertContains(r, "Fresh Shirt")
        self.assertNotContains(r, "Plain Shirt")
        r = self.client.get("/new-arrivals/")                               # was a 404
        self.assertEqual(r.status_code, 302)
        self.assertIn("new=1", r["Location"])

    def test_home_buttons_point_at_search(self):
        html = self.client.get("/").content.decode()
        self.assertIn("/search-products/?deals=1", html)
        self.assertIn("/search-products/?new=1&", html)


class ShippingTaxTests(Base):
    def setUp(self):
        super().setUp()
        self.store.free_shipping_enabled = False
        self.store.weight_shipping_enabled = False
        self.store.shipping_tax_percent = Decimal("16")
        self.store.max_shipping_charge = Decimal("0")
        self.store.save()
        Product.objects.filter(pk=self.product.pk).update(shipping_charges=Decimal("200"))

    def test_tax_on_order_cart_and_checkout(self):
        c = Client()
        c.force_login(self.cust)
        self.session_items(c)
        cart = c.get(reverse("home:MyCart"))
        self.assertContains(cart, "Shipping tax (16%)")
        self.assertContains(cart, '"shipping_tax_percent": 16.0')
        self.assertContains(c.get(reverse("home:MyCheckoutPage")), "RS 32.00")
        r = self.checkout(c)
        self.assertEqual(r.status_code, 201, r.content)
        o = Order.objects.get()
        self.assertEqual((o.shipping_charges, o.shipping_tax, o.total_amount),
                         (Decimal("200.00"), Decimal("32.00"), Decimal("2732.00")))

    def test_no_tax_when_shipping_is_free(self):
        self.store.free_shipping_enabled, self.store.free_shipping_threshold = True, Decimal("1000")
        self.store.save()
        self.checkout(self.cust_client())
        self.assertEqual(Order.objects.get().shipping_tax, Decimal("0.00"))


class ProductTotalTests(Base):
    def test_quantity_total_box(self):
        r = self.client.get("/product/lawn-suit/")
        self.assertContains(r, 'id="pdpTotalBox"')
        self.assertContains(r, 'data-final="2500.00"')
        self.assertContains(r, "function updatePdpTotal()")


class SoftDeleteTests(Base):
    def test_delete_product_category_brand(self):
        cat = Category.objects.create(name="Kurtas")
        sub = Category.objects.create(name="Short", parent=cat)
        brand = Brand.objects.create(name="Khaadi")
        self.product.category.add(cat)
        api = "/Adminpanel/Products/api/v1/"
        from rest_framework_simplejwt.tokens import AccessToken
        jwt = {"HTTP_AUTHORIZATION": f"Bearer {AccessToken.for_user(self.root)}"}   # what Admin.api() sends
        self.assertEqual(self.admin.delete(f"{api}products/{self.product.pk}/", **jwt).status_code, 204)
        self.assertEqual(self.admin.delete(f"{api}categories/{cat.pk}/", **jwt).status_code, 204)
        self.assertEqual(self.admin.delete(f"{api}brands/{brand.pk}/", **jwt).status_code, 204)
        self.product.refresh_from_db()
        self.assertEqual((self.product.is_deleted, self.product.is_active, self.product.status), (True, False, "inactive"))
        for obj in (cat, sub, brand):
            obj.refresh_from_db()
            self.assertEqual((obj.is_deleted, obj.is_active), (True, False))
        # gone from the shop, search, lists
        self.assertEqual(self.client.get("/product/lawn-suit/").status_code, 410)    # "gone" (SEO phase 2)
        self.assertNotContains(self.client.get("/search-products/"), "Lawn Suit")
        self.assertEqual(self.client.get("/category/kurtas/").status_code, 404)
        self.assertNotContains(self.admin.get(reverse("products")), "Lawn Suit")
        brands = self.admin.get(f"{api}brands/", **jwt).json()
        brands = brands.get("results", brands) if isinstance(brands, dict) else brands
        self.assertNotIn("Khaadi", [b["name"] for b in brands])

    def test_delete_order(self):
        self.checkout(self.cust_client())
        order = Order.objects.get()
        r = self.admin.post(reverse("admin_order_delete", args=[order.pk]))
        self.assertEqual(r.status_code, 200)
        order.refresh_from_db()
        self.assertEqual((order.is_deleted, order.is_active), (True, False))
        listed = self.admin.get(reverse("GetOrders")).json()
        rows = listed.get("results", listed) if isinstance(listed, dict) else listed
        self.assertNotIn(order.pk, [o["id"] for o in rows])
        self.assertNotContains(self.cust_client().get(reverse("home:Orders")), order.order_number)

    def test_staff_without_permission_cannot_delete(self):
        from accounts.models import User
        from django.contrib.auth.models import Group
        clerk = User.objects.create_user(email="c@x.com", password="Pw-Strong-123", is_staff=True)
        clerk.groups.add(Group.objects.get(name="Support Agent"))
        c = Client()
        c.force_login(clerk)
        self.checkout(self.cust_client())
        order = Order.objects.get()
        self.assertNotEqual(c.post(reverse("admin_order_delete", args=[order.pk])).status_code, 200)
        order.refresh_from_db()
        self.assertFalse(order.is_deleted)

    def test_admin_pages_have_delete_buttons(self):
        self.assertContains(self.admin.get(reverse("products")), "data-delete-product")
        self.assertContains(self.admin.get(reverse("brands")), "data-delete-brand")
        self.assertContains(self.admin.get(reverse("Orders")), "data-delete-order")
