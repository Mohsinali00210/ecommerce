"""Phase 3: technical SEO - robots.txt, cached sitemaps with images, paginated canonicals, non-public products,
ProductGroup schema for variants, shop-styled 404 page, broken link checker."""
from decimal import Decimal

from django.core.paginator import Paginator
from django.test import Client

from products.models import Product, ProductVariant, ProductVariantOption
from storefront import linkcheck, seo
from storefront.models import LinkCheckRun, StorePage

from .test_storefront import ShopBase, ld_of


class RobotsTests(ShopBase):
    def test_private_and_search_blocked_assets_allowed(self):
        txt = Client().get("/robots.txt").content.decode()
        for rule in ("Disallow: /CheckoutPage/", "Disallow: /MyCart/", "Disallow: /*?q=", "Disallow: /web",
                     "Disallow: /product/*/quick-view/", "Disallow: /transactions/", "Disallow: /*?*sort="):
            self.assertIn(rule, txt)
        self.assertNotIn("Disallow: /static", txt)
        self.assertNotIn("Disallow: /media", txt)
        self.assertIn("Sitemap: https://shop.test/sitemap.xml", txt)


class SitemapTests(ShopBase):
    def test_product_images_listed(self):
        self.add_image()
        xml = Client().get("/sitemap-products.xml").content.decode()
        self.assertIn('xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"', xml)
        self.assertIn("<image:loc>https://shop.test/media/", xml)

    def test_cached_until_something_changes(self):
        c = Client()
        self.assertNotIn("/pages/size-guide/", c.get("/sitemap-pages.xml").content.decode())
        StorePage.objects.create(slug="size-guide", title="Size guide", body="x", is_published=True)
        self.assertIn("/pages/size-guide/", c.get("/sitemap-pages.xml").content.decode())

    def test_bad_page_number_is_404(self):
        self.assertEqual(Client().get("/sitemap-products.xml?p=abc").status_code, 404)
        self.assertEqual(Client().get("/sitemap-nothing.xml").status_code, 404)
        r = Client().get("/sitemap.xml")
        self.assertEqual(r["X-Robots-Tag"], "noindex, noodp, noarchive")


class CanonicalTests(ShopBase):
    def test_page_number_and_with_page(self):
        page2 = Paginator(list(range(30)), 10).get_page(2)
        self.assertEqual(seo.page_number({"products": page2}, None), 2)
        last = Paginator(list(range(30)), 10).get_page(99)          # out of range -> last page
        self.assertEqual(seo.page_number({"products": last}, None), 3)
        self.assertEqual(seo.with_page("https://x/c/", 1), "https://x/c/")
        self.assertEqual(seo.with_page("https://x/c/", 3), "https://x/c/?page=3")

    def test_out_of_range_page_points_to_real_page(self):
        html = Client().get("/category/lawn/?page=7").content.decode()
        self.assertIn('<link rel="canonical" href="https://shop.test/category/lawn/">', html)

    def test_sorted_listing_noindex(self):
        html = Client().get("/category/lawn/?sort=price_low").content.decode()
        self.assertIn('content="noindex, follow"', html)

    def test_draft_product_noindex(self):
        Product.objects.filter(pk=self.product.pk).update(status="draft")
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn('content="noindex, follow"', html)


class ProductSchemaTests(ShopBase):
    def test_simple_product(self):
        ld = ld_of(Client().get("/product/lawn-suit/").content.decode())
        product = next(g for g in ld["@graph"] if g["@type"] in ("Product", "ProductGroup"))
        self.assertEqual(product["@type"], "Product")
        self.assertEqual(product["offers"]["price"], f"{self.product.price:.2f}")

    def test_variants_become_product_group(self):
        Product.objects.filter(pk=self.product.pk).update(product_type="2")
        ProductVariant.objects.filter(product=self.product).delete()
        ProductVariantOption.objects.create(product=self.product, option_name="Color", option="Red,Blue")
        ProductVariantOption.objects.create(product=self.product, option_name="Size", option="S,M")
        ProductVariant.objects.create(product=self.product, name="Red / S", sku="LS-RS", price=Decimal("2500"),
                                      stock_quantity=3)
        ProductVariant.objects.create(product=self.product, name="Blue / M", sku="LS-BM", price=Decimal("2700"),
                                      stock_quantity=0)
        ld = ld_of(Client().get("/product/lawn-suit/").content.decode())
        group = next(g for g in ld["@graph"] if g["@type"] in ("Product", "ProductGroup"))
        self.assertEqual(group["@type"], "ProductGroup")
        self.assertEqual(group["variesBy"], ["https://schema.org/color", "https://schema.org/size"])
        red, blue = group["hasVariant"]
        self.assertEqual((red["sku"], red["color"], red["size"]), ("LS-RS", "Red", "S"))
        self.assertEqual(red["offers"]["availability"], "https://schema.org/InStock")
        self.assertEqual(blue["offers"]["price"], "2700.00")
        self.assertEqual(blue["offers"]["availability"], "https://schema.org/OutOfStock")
        self.assertTrue(blue["url"].endswith("/product/lawn-suit/LS-BM/"))


class NotFoundTests(ShopBase):
    def test_shop_404_page(self):
        r = Client().get("/no-such-page/")
        self.assertEqual(r.status_code, 404)
        html = r.content.decode()
        self.assertIn("find that page", html)
        self.assertIn('content="noindex', html)
        self.assertIn("/category/lawn/", html)            # category links to keep the visitor

    def test_bot_probe_gets_plain_page(self):
        r = Client().get("/wp-login.php")
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("find that page", r.content.decode())

    def test_api_404_stays_json(self):
        r = Client().get("/api/nothing-here/")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r["Content-Type"], "application/json")


class LinkCheckTests(ShopBase):
    def test_finds_broken_link_and_missing_image(self):
        StorePage.objects.create(slug="size-guide", title="Size guide", is_published=True,
                                 body="See [old sale](/old-sale/) and [lawn](/category/lawn/).")
        run = linkcheck.run(max_pages=200)
        self.assertEqual(run.status, "done", run.note)
        broken = {b["url"]: b for b in run.broken}
        self.assertIn("/old-sale/", broken)
        self.assertEqual(broken["/old-sale/"]["status"], 404)
        self.assertIn("/pages/size-guide/", broken["/old-sale/"]["found_on"])
        self.assertNotIn("/category/lawn/", broken)
        self.assertGreater(run.pages_checked, 3)

    def test_file_checks(self):
        img = self.add_image()
        self.assertTrue(linkcheck._file_exists(img.image.url))
        self.assertFalse(linkcheck._file_exists("/media/products/nope.jpg"))
        self.assertIsNone(linkcheck._file_exists("/about-us/"))

    def test_admin_page(self):
        LinkCheckRun.objects.create(status="done", pages_checked=5, links_checked=9,
                                    broken=[{"url": "/x/", "status": 404, "kind": "page", "found_on": ["/"]}])
        c = self.admin()
        html = c.get("/Adminpanel/Storefront/seo/broken-links/").content.decode()
        self.assertIn("Broken links", html)
        self.assertIn("/x/", html)
        csv = c.get("/Adminpanel/Storefront/seo/broken-links/?format=csv").content.decode()
        self.assertIn("/x/,404,page,/", csv)
