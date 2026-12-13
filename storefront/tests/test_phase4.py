"""Phase 4: WebP copies of uploaded images (never touching the original), srcset / width / height /
lazy loading in the templates, optimize_images command, cached header menu, Product indexes."""
import io
from unittest import mock

from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from PIL import Image

from products import images
from products.models import ProductImage

from .test_storefront import ShopBase


def jpeg_bytes(size=(2000, 1000), orientation=None):
    img = Image.new("RGB", size, (200, 120, 40))
    buf = io.BytesIO()
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation          # 6 = phone held upright: rotate 90 degrees
        exif[0x8825] = {2: (31, 30, 0)}     # GPS position that must not leak
        img.save(buf, "JPEG", exif=exif.tobytes())
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


class OptimizeTests(ShopBase):
    def image(self, data, name="photo.jpg"):
        with mock.patch("products.images.queue"):         # process by hand in these tests
            return ProductImage.objects.create(product=self.product,
                                               image=SimpleUploadedFile(name, data, content_type="image/jpeg"))

    def test_three_webp_widths_original_untouched(self):
        im = self.image(jpeg_bytes())
        original = default_storage.open(im.image.name).read()
        data = images.optimize(im.image.name)
        self.assertEqual(data, {"w": 2000, "h": 1000, "widths": [400, 800, 1600]})
        for w in (400, 800, 1600):
            with default_storage.open(images.derived_name(im.image.name, w)) as fh:
                out = Image.open(fh)
                self.assertEqual(out.format, "WEBP")
                self.assertEqual(out.size, (w, w // 2))
        self.assertEqual(default_storage.open(im.image.name).read(), original)   # never changed
        self.assertIn("/_opt/", images.derived_name(im.image.name, 800))

    def test_phone_rotation_fixed_and_metadata_removed(self):
        im = self.image(jpeg_bytes((1200, 800), orientation=6))
        data = images.optimize(im.image.name)
        self.assertEqual((data["w"], data["h"]), (800, 1200))          # upright
        with default_storage.open(images.derived_name(im.image.name, 1600)) as fh:
            out = Image.open(fh)
            self.assertFalse(out.getexif())                              # no GPS / camera data

    def test_small_image_never_upscaled(self):
        im = self.image(jpeg_bytes((300, 300)))
        data = images.optimize(im.image.name)
        self.assertEqual(data["widths"], [300])
        with default_storage.open(images.derived_name(im.image.name, 1600)) as fh:
            self.assertEqual(Image.open(fh).size, (300, 300))
        self.assertEqual(len(images.srcset(im.image).split(", ")), 1)       # one entry: 300w

    def test_broken_file_is_skipped(self):
        im = self.image(b"not an image", name="bad.jpg")
        self.assertEqual(images.optimize(im.image.name), {})
        self.assertEqual(images.url_for(im.image, 800), im.image.url)    # falls back to the original

    def test_upload_is_queued_after_commit(self):
        with mock.patch("products.tasks.optimize_images_task.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                im = ProductImage.objects.create(product=self.product, image=SimpleUploadedFile(
                    "new.jpg", jpeg_bytes((900, 600)), content_type="image/jpeg"))
        delay.assert_called_once_with([im.image.name])

    def test_info_survives_cache_loss(self):
        im = self.image(jpeg_bytes())
        images.optimize(im.image.name)
        cache.clear()
        self.assertEqual(images.info(im.image.name)["w"], 2000)          # read back from the manifest file

    def test_command_is_resumable(self):
        im = self.image(jpeg_bytes())
        out = io.StringIO()
        call_command("optimize_images", stdout=out)
        self.assertIn("1 optimised", out.getvalue())
        self.assertTrue(images.info(im.image.name)["widths"])
        out = io.StringIO()
        call_command("optimize_images", stdout=out)
        self.assertIn("0 optimised, 1 already done", out.getvalue())


class TemplateTests(ShopBase):
    def setUp(self):
        super().setUp()
        with mock.patch("products.images.queue"):
            self.im = ProductImage.objects.create(product=self.product, image=SimpleUploadedFile(
                "card.jpg", jpeg_bytes((1600, 2000)), content_type="image/jpeg"))

    def test_before_optimising_original_is_used(self):
        html = Client().get("/product/lawn-suit/").content.decode()
        self.assertIn(f'src="{self.im.image.url}"', html)

    def test_product_page_uses_webp_with_priority(self):
        images.optimize(self.im.image.name)
        html = Client().get("/product/lawn-suit/").content.decode()
        big = images.url_for(self.im.image, 1600)
        self.assertTrue(big.endswith("-1600.webp"))
        self.assertIn(f'<img src="{big}" width="1600" height="2000" fetchpriority="high"', html)
        self.assertIn(f'data-full="{big}"', html)
        self.assertIn(images.url_for(self.im.image, 400), html)            # thumbnails

    def test_product_card_srcset(self):
        images.optimize(self.im.image.name)
        html = Client().get("/category/lawn/").content.decode()
        self.assertIn(images.url_for(self.im.image, 800), html)
        self.assertIn("-400.webp 400w,", html)
        self.assertIn('sizes="(max-width: 576px) 50vw', html)
        self.assertIn('loading="lazy"', html)


class HeaderMenuTests(ShopBase):
    def test_cached_and_refreshed_on_change(self):
        from products.models import Category
        c = Client()
        r = c.get("/webget_cat/")
        self.assertEqual(r["Cache-Control"], "public, max-age=300")
        self.assertIn("Lawn", [x["name"] for x in r.json()["categories"]])
        cat = Category.objects.get(pk=self.cat.pk)
        cat.name = "Lawn 2027"
        cat.save()                                                         # signal -> new cache version
        self.assertIn("Lawn 2027", [x["name"] for x in c.get("/webget_cat/").json()["categories"]])

    def test_robots_lets_google_load_the_menu(self):
        txt = Client().get("/robots.txt").content.decode()
        self.assertIn("Allow: /webget_cat/", txt)
        self.assertLess(txt.index("Allow: /webget_cat/"), txt.index("Disallow: /web"))
