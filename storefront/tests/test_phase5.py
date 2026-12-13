"""Phase 5: one <h1> per page, visible breadcrumbs = BreadcrumbList schema, internal links (sub-categories,
related products, "More from ...", blog "Shop the story"), blog author/date/alt/Article schema."""
import re

from django.core.cache import cache
from django.test import Client

from products.models import Brand, Category, Product
from storefront.models import SeoSettings
from storefront.templatetags.storefront_tags import rich_text, whatsapp_number
from UserPanel.models import BlogPost

from .test_storefront import ShopBase, ld_of


def h1_count(html):
    return len(re.findall(r"<h1[\s>]", html))


def visible_crumbs(html):
    m = re.search(r'<ol class="breadcrumb[^"]*">(.*?)</ol>', html, re.S)
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), re.S)] if m else []


def schema_crumbs(html):
    ld = ld_of(html)
    for g in (ld or {}).get("@graph", []):
        if g["@type"] == "BreadcrumbList":
            return [i["name"] for i in g["itemListElement"]]
    return []


class StructureTests(ShopBase):
    def setUp(self):
        super().setUp()
        self.post = BlogPost.objects.create(title="How to style lawn", slug="style-lawn", status="published",
                                            content="Intro.\n\n## Colours\n- Navy\n- Mint\n\nSee [our lawn](/category/lawn/).",
                                            author=self.root)

    def test_one_h1_and_breadcrumbs_match_schema(self):
        parent = Category.objects.create(name="Women")
        Category.objects.filter(pk=self.cat.pk).update(parent=parent)
        for url in ("/", "/product/lawn-suit/", "/category/lawn/", "/blog/", "/blog-detail/style-lawn/",
                    "/best-deals/", "/Contact/", "/about-us/", "/privacy-policy/"):
            r = Client().get(url, follow=True)
            self.assertEqual(r.status_code, 200, url)
            html = r.content.decode()
            self.assertEqual(h1_count(html), 1, url)
            if url != "/":
                self.assertEqual(visible_crumbs(html), schema_crumbs(html), url)
                self.assertEqual(visible_crumbs(html)[0], "Home", url)
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertEqual(visible_crumbs(html), ["Home", "Women", "Lawn", "Lawn Suit"])

    def test_home_has_no_dead_shop_links(self):
        self.assertNotIn('href="products:shop"', Client().get("/").content.decode())


class InternalLinkTests(ShopBase):
    def test_related_falls_back_to_category_and_more_from_link(self):
        Product.objects.filter(pk=self.product.pk).update(brand=Brand.objects.create(name="Zee"))
        other = Product.objects.create(name="Chiffon Suit", sku="CS", price=100, status="active", slug="chiffon-suit")
        other.category.set([self.cat])           # other brand, same category
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn("/product/chiffon-suit/", html)
        self.assertIn("More from Lawn", html)

    def test_subcategory_links(self):
        Category.objects.create(name="Printed Lawn", parent=self.cat)
        Category.objects.create(name="Old", parent=self.cat, is_active=False)
        html = Client().get("/category/lawn/").content.decode()
        self.assertIn('href="/category/printed-lawn/"', html)
        self.assertNotIn("/category/old/", html)

    def test_blog_post_links_into_shop(self):
        post = BlogPost.objects.create(title="Summer edit", slug="summer-edit", status="published",
                                       content="Don't miss it.\n\nShop [lawn](/category/lawn/).", author=self.root,
                                       focus_keyword="lawn suit", image_alt="Model in navy lawn")
        html = Client().get("/blog-detail/summer-edit/").content.decode()
        self.assertIn("Shop the story", html)
        self.assertIn("/product/lawn-suit/", html)
        self.assertIn('<a href="/category/lawn/">lawn</a>', html)          # link written in the post
        self.assertIn("Don&#x27;t miss it.", html)                          # plain text still escaped
        ld = ld_of(html)
        art = next(g for g in ld["@graph"] if g["@type"] == "BlogPosting")
        self.assertIn("author", art)
        self.assertIn("datePublished", art)
        self.assertIn('<time datetime="', html)


class HelperTests(ShopBase):
    def test_rich_text_is_safe(self):
        out = str(rich_text('<script>x</script>\n\n[a](javascript:alert(1)) [b](//evil.com) [c](/category/lawn/)'))
        self.assertNotIn("<script>", out)
        self.assertNotIn('href="javascript', out)
        self.assertNotIn('href="//evil', out)
        self.assertIn('<a href="/category/lawn/">c</a>', out)

    def test_whatsapp_link_from_store_phone(self):
        self.assertEqual(whatsapp_number("0300-1234567"), "923001234567")
        self.assertEqual(whatsapp_number("+92 300 1234567"), "923001234567")
        self.assertEqual(whatsapp_number("call us"), "")
        html = Client().get("/blog/").content.decode()
        self.assertNotIn("wa.me/10000000000", html)
        SeoSettings.objects.filter(pk=1).update(phone="0300-1234567")
        cache.clear()
        self.assertIn("https://wa.me/923001234567", Client().get("/blog/").content.decode())
