"""Phase 2: SEO fields on products / categories / brands / posts, automatic defaults that never
overwrite hand-typed values, per-item + bulk editor, CSV import/export, keyword map, redirects + 410."""
import io
import json

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from products.models import Brand, Category, Product
from storefront import seo_admin, seo_defaults
from storefront.models import NotFoundLog, Redirect, SeoSettings

from .test_storefront import ShopBase


def head(html, prop):
    import re
    m = re.search(r'<meta (?:property|name)="%s" content="([^"]*)"' % re.escape(prop), html)
    return m.group(1) if m else None


class DefaultsTests(ShopBase):
    def test_category_auto_title_and_manual_override(self):
        html = Client().get("/category/lawn/").content.decode()
        self.assertIn("<title>Lawn — Shop Online in Pakistan — Shan Zee</title>", html)

        Category.objects.filter(pk=self.cat.pk).update(meta_title="Lawn Suits 2026 | Shan Zee",
                                                       meta_description="Printed lawn suits, delivered.",
                                                       og_title="New lawn is here", image_alt="Lawn fabric")
        html = Client().get("/category/lawn/").content.decode()
        self.assertIn("<title>Lawn Suits 2026 | Shan Zee</title>", html)
        self.assertEqual(head(html, "description"), "Printed lawn suits, delivered.")
        self.assertEqual(head(html, "og:title"), "New lawn is here")

        # a new template only changes items without their own title
        s = SeoSettings.get()
        s.category_title_template = "Buy {name} online{suffix}"
        s.save()
        Category.objects.create(name="Chiffon")
        self.assertIn("<title>Buy Chiffon online — Shan Zee</title>", Client().get("/category/chiffon/").content.decode())
        self.assertIn("<title>Lawn Suits 2026 | Shan Zee</title>", Client().get("/category/lawn/").content.decode())

    def test_broken_template_never_crashes(self):
        s = SeoSettings.get()
        s.product_title_template = "{name} {oops"
        s.save()
        self.assertEqual(Client().get("/product/lawn-suit/").status_code, 200)

    def test_noindex_and_canonical(self):
        Product.objects.filter(pk=self.product.pk).update(noindex=True)
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn('content="noindex, follow"', html)
        self.assertNotIn("/product/lawn-suit/", Client().get("/sitemap-products.xml").content.decode())

        Product.objects.filter(pk=self.product.pk).update(noindex=False, canonical_url="/product/other/")
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn('<link rel="canonical" href="https://shop.test/product/other/">', html)
        self.assertNotIn("/product/lawn-suit/", Client().get("/sitemap-products.xml").content.decode())

    def test_checks(self):
        self.product.focus_keywords = "silk dupatta"
        msgs = " ".join(t for _, t in seo_defaults.checks(self.product))
        self.assertIn("Focus keyword is not in the title", msgs)


class RedirectTests(ShopBase):
    def test_slug_change_adds_301_without_chains(self):
        p = Product.objects.get(pk=self.product.pk)
        p.slug = "lawn-suit-2"
        p.save()
        r = Client().get("/product/lawn-suit/?utm_source=facebook")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "/product/lawn-suit-2/?utm_source=facebook")

        p.slug = "lawn-suit-3"
        p.save()
        self.assertEqual(Redirect.objects.get(old_path="/product/lawn-suit/").new_path, "/product/lawn-suit-3/")
        # back to an old address: that address is live again, no loop
        p.slug = "lawn-suit"
        p.save()
        self.assertFalse(Redirect.objects.filter(old_path="/product/lawn-suit/").exists())
        self.assertEqual(Client().get("/product/lawn-suit/").status_code, 200)
        self.assertEqual(Client().get("/product/lawn-suit-2/")["Location"], "/product/lawn-suit/")

    def test_category_slug_change(self):
        c = Category.objects.get(pk=self.cat.pk)
        c.slug = "lawn-collection"
        c.save()
        r = Client().get("/category/lawn/")
        self.assertEqual((r.status_code, r["Location"]), (301, "/category/lawn-collection/"))

    def test_deleted_product_is_gone(self):
        Product.objects.filter(pk=self.product.pk).update(is_deleted=True)
        r = Client().get("/product/lawn-suit/")
        self.assertEqual(r.status_code, 410)
        self.assertIn('content="noindex, follow"', r.content.decode())

    def test_manual_redirect_query_and_live_pages_win(self):
        Redirect.objects.create(old_path="/search-products/?category=2", new_path="/category/lawn/")
        Redirect.objects.create(old_path="/product/lawn-suit/", new_path="/category/lawn/")   # live page
        Redirect.objects.create(old_path="/old-shop/", status_code=410)
        cache.clear()
        self.assertEqual(Client().get("/product/lawn-suit/").status_code, 200)
        self.assertEqual(Client().get("/old-shop/").status_code, 410)
        self.assertEqual(Client().get("/old-shop").status_code, 410)          # with or without slash

    def test_404_log_skips_junk(self):
        browser = Client(HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0 Safari/537.36")
        browser.get("/no-such-page/", HTTP_REFERER="https://shop.test/blog/")
        browser.get("/no-such-page/")
        browser.get("/wp-login.php")
        Client().get("/bot-only/")                        # no user agent = bot, not stored
        self.assertFalse(NotFoundLog.objects.filter(path="/bot-only/").exists())
        log = NotFoundLog.objects.get(path="/no-such-page/")
        self.assertEqual((log.hits, log.referrer), (2, "https://shop.test/blog/"))
        self.assertFalse(NotFoundLog.objects.filter(path__contains="wp-").exists())

    def test_admin_redirect_form(self):
        c = self.admin()
        r = c.post(reverse("storefront_seo_redirects"), {"old_path": "https://shanzee.com/old-lawn",
                                                          "new_path": "/category/lawn/", "status_code": 301,
                                                          "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Redirect.objects.get().old_path, "/old-lawn")
        r = c.post(reverse("storefront_seo_redirects"), {"old_path": "/x/", "new_path": "", "status_code": 301,
                                                          "is_active": "on"})
        self.assertEqual(r.status_code, 200)          # needs a target unless 410
        self.assertEqual(c.get(reverse("storefront_seo_redirects")).status_code, 200)


class EditorTests(ShopBase):
    def test_item_editor_saves_alt_texts_and_slug_redirect(self):
        im = self.add_image()
        c = self.admin()
        url = reverse("storefront_seo_item", args=["product", self.product.pk])
        self.assertEqual(c.get(url).status_code, 200)
        r = c.post(url, {"meta_title": "  Lawn   Suit  ", "meta_description": "", "focus_keywords": "lawn suit",
                         "related_keywords": "", "slug": "printed-lawn-suit", "canonical_url": "", "og_title": "",
                         "og_description": "", f"alt-{im.pk}": "Printed lawn suit, front"})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        p = Product.objects.get(pk=self.product.pk)
        self.assertEqual((p.meta_title, p.slug, p.name), ("Lawn Suit", "printed-lawn-suit", "Lawn Suit"))
        im.refresh_from_db()
        self.assertEqual(im.alt_text, "Printed lawn suit, front")
        self.assertTrue(Redirect.objects.filter(old_path="/product/lawn-suit/",
                                                new_path="/product/printed-lawn-suit/").exists())
        html = Client().get("/product/printed-lawn-suit/").content.decode()
        self.assertIn('alt="Printed lawn suit, front"', html)

    def test_item_editor_rejects_bad_canonical(self):
        r = self.admin().post(reverse("storefront_seo_item", args=["category", self.cat.pk]),
                              {"slug": "lawn", "canonical_url": "javascript:alert(1)"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Category.objects.get(pk=self.cat.pk).canonical_url, "")

    def test_bulk_save_only_changes_what_changed(self):
        Product.objects.filter(pk=self.product.pk).update(meta_description="Keep me")
        c = self.admin()
        url = reverse("storefront_seo_bulk", args=["product"])
        self.assertEqual(c.get(url).status_code, 200)
        r = c.post(url, {"ids": [self.product.pk], f"{self.product.pk}:meta_title": "Lawn Suit | Shan Zee",
                         f"{self.product.pk}:meta_description": "Keep me", f"{self.product.pk}:focus": "lawn suit",
                         f"{self.product.pk}:noindex_shown": "1", f"{self.product.pk}:noindex": "on"})
        self.assertEqual(r.status_code, 302)
        p = Product.objects.get(pk=self.product.pk)
        self.assertEqual((p.meta_title, p.meta_description, p.focus_keywords, p.noindex),
                         ("Lawn Suit | Shan Zee", "Keep me", "lawn suit", True))

    def test_templates_validation(self):
        c = self.admin()
        data = {f"{k}_{p}_template": "{name}{suffix}" for k in seo_defaults.KINDS for p in ("title", "description")}
        data["product_title_template"] = "{name} {nope}"
        c.post(reverse("storefront_seo_templates"), data)
        self.assertEqual(SeoSettings.get().product_title_template, "{name}{suffix}")

    def test_marketing_permission_needed(self):
        r = self.staff("Support Agent").get(reverse("storefront_seo_bulk", args=["product"]))
        self.assertIn(r.status_code, (302, 403))


class CsvTests(ShopBase):
    def _csv(self, rows):
        buf = io.StringIO()
        import csv
        w = csv.writer(buf)
        for r in rows:
            w.writerow(r)
        return SimpleUploadedFile("seo.csv", buf.getvalue().encode("utf-8"), content_type="text/csv")

    def test_export_then_import(self):
        Product.objects.filter(pk=self.product.pk).update(meta_title="=HYPERLINK(1)", meta_description="Old text",
                                                          og_title="Keep social")
        c = self.admin()
        out = c.get(reverse("storefront_seo_export", args=["product"])).content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1)", out)          # spreadsheet formula neutralised
        self.assertIn("auto_title", out.splitlines()[0])

        pk = self.product.pk
        f = self._csv([["id", "meta_title", "meta_description", "focus_keyword", "og_title", "noindex", "name"],
                       [pk, "New title", "", "lawn suit", "[clear]", "yes", "Renamed!"],
                       [999999, "x", "", "", "", "", ""]])
        r = c.post(reverse("storefront_seo_import", args=["product"]), {"file": f, "dry_run": "1"})
        self.assertContains(r, "no product with id 999999")
        self.assertEqual(Product.objects.get(pk=pk).meta_title, "=HYPERLINK(1)")     # dry run: nothing saved

        f.seek(0)
        c.post(reverse("storefront_seo_import", args=["product"]), {"file": f})
        p = Product.objects.get(pk=pk)
        self.assertEqual((p.meta_title, p.meta_description, p.focus_keywords, p.og_title, p.noindex, p.name),
                         ("New title", "Old text", "lawn suit", "", True, "Lawn Suit"))

    def test_bad_noindex_value(self):
        changes, errors = seo_admin.parse_import("category", self._csv([["id", "noindex"], [self.cat.pk, "maybe"]]))
        self.assertEqual(changes, [])
        self.assertIn("noindex must be yes or no", errors[0])


class KeywordMapTests(ShopBase):
    def test_cannibalization_and_duplicate_titles(self):
        Category.objects.filter(pk=self.cat.pk).update(focus_keyword="lawn suits")
        Product.objects.filter(pk=self.product.pk).update(focus_keywords="Lawn  Suits, summer")
        other = Product.objects.create(name="Lawn Suit", sku="LS2", price=100, status="active", slug="lawn-suit-b")
        report = seo_admin.keyword_report()
        self.assertEqual([k["keyword"] for k in report["conflicts"]], ["lawn suits"])
        self.assertEqual(len(report["conflicts"][0]["items"]), 2)
        self.assertTrue(any(len(v) == 2 for _, v in report["dup_titles"]))      # both "Lawn Suit — Shan Zee"
        self.assertIn(other.pk, [m["id"] for m in report["missing"]])
        self.assertEqual(self.admin().get(reverse("storefront_seo_keywords")).status_code, 200)


class ModalApiTests(ShopBase):
    def admin(self):           # the catalogue API uses JWT (the admin pages keep it in sessionStorage)
        from rest_framework_simplejwt.tokens import AccessToken
        return Client(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.root)}")

    def test_category_api_seo_fields_and_slug_is_read_only(self):
        c = self.admin()
        url = reverse("category-detail", args=[self.cat.pk])
        from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart

        def patch(data):           # the category modal sends FormData, like this
            return c.patch(url, encode_multipart(BOUNDARY, data), content_type=MULTIPART_CONTENT)
        r = patch({"meta_title": " Lawn  2026 ", "focus_keyword": "lawn", "noindex": "true",
                   "slug": "hacked", "description": "Breathable lawn."})
        self.assertEqual(r.status_code, 200, r.content)
        cat = Category.objects.get(pk=self.cat.pk)
        self.assertEqual((cat.meta_title, cat.focus_keyword, cat.noindex, cat.slug), ("Lawn 2026", "lawn", True, "lawn"))
        self.assertIn("Breathable lawn.", Client().get("/category/lawn/").content.decode())
        r = patch({"canonical_url": "javascript:x"})
        self.assertEqual(r.status_code, 400)

    def test_brand_multipart_save_keeps_noindex(self):
        b = Brand.objects.create(name="Zee", noindex=True)
        c = self.admin()
        from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
        # full multipart PUT without the checkbox: DRF would read it as False
        r = c.put(reverse("brand-detail", args=[b.pk]),
                  encode_multipart(BOUNDARY, {"name": "Zee Lux", "categories": [self.cat.pk]}),
                  content_type=MULTIPART_CONTENT)
        self.assertEqual(r.status_code, 200, r.content)
        b.refresh_from_db()
        self.assertEqual((b.name, b.noindex), ("Zee Lux", True))
