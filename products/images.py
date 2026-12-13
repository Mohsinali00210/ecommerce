"""Image optimisation for the shop: WebP copies in 3 widths for every product, category, brand, banner,
slider and blog image.

* The uploaded original is never changed or deleted (it stays the fallback and the "zoom" image).
* Copies are written next to it:  products/2026/12/photo.jpg ->  products/2026/12/_opt/photo-400.webp
                                                                  products/2026/12/_opt/photo-800.webp
                                                                  products/2026/12/_opt/photo-1600.webp
  plus products/2026/12/_opt/photo.json with the original size and the widths made, so pages can write
  srcset, width and height (no layout shift) without opening the image.
* Every copy: turned upright (phone EXIF rotation), metadata (GPS, camera) removed, never wider than the
  original, WebP quality 80.
* New uploads are processed automatically (signals below); existing ones with
  `python manage.py optimize_images` (safe to stop and run again: done images are skipped).
"""
import io
import json
import logging
import posixpath

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

log = logging.getLogger("products.images")

WIDTHS = (400, 800, 1600)
QUALITY = 80
OPT_DIR = "_opt"
CACHE_SECONDS = 30 * 24 * 3600
MISSING_SECONDS = 600          # not optimised yet: look again after 10 minutes

# (model label, image fields) processed on upload and by optimize_images
SOURCES = {
    "products.ProductImage": ("image",),
    "products.Category": ("image",),
    "products.Brand": ("logo",),
    "products.Promotion": ("mobile_image", "web_image", "banner_image"),
    "products.Picture": ("picture",),
    "UserPanel.BlogPost": ("featured_image",),
}


def _split(name):
    folder, filename = posixpath.split(name)
    stem = posixpath.splitext(filename)[0]
    return posixpath.join(folder, OPT_DIR), stem


def derived_name(name, width):
    folder, stem = _split(name)
    return f"{folder}/{stem}-{width}.webp"


def manifest_name(name):
    folder, stem = _split(name)
    return f"{folder}/{stem}.json"


def _cache_key(name):
    return "imgopt:v1:" + name[:200]


def info(name, storage=None):
    """{"w": 1200, "h": 1500, "widths": [400, 800, 1200]} for an optimised image, {} otherwise. Cached."""
    if not name or f"/{OPT_DIR}/" in name:
        return {}
    key = _cache_key(name)
    data = cache.get(key)
    if data is not None:
        return data
    storage = storage or default_storage
    data, ttl = {}, MISSING_SECONDS
    try:
        with storage.open(manifest_name(name)) as fh:
            data = json.loads(fh.read().decode("utf-8"))
            ttl = CACHE_SECONDS
    except (OSError, ValueError):
        pass
    except Exception:  # remote storage errors
        log.exception("could not read the image manifest for %s", name)
    cache.set(key, data, ttl)
    return data


def _write(storage, name, data):
    if storage.exists(name):
        storage.delete(name)
    storage.save(name, ContentFile(data))


def optimize(name, storage=None, force=False):
    """Make the WebP copies for one stored image. Returns the manifest ({} when the file can't be read)."""
    from PIL import Image, ImageOps
    storage = storage or default_storage
    if not name or f"/{OPT_DIR}/" in name:
        return {}
    if not force:
        done = info(name, storage)
        if done.get("widths"):
            return done
    try:
        with storage.open(name) as fh:
            img = Image.open(io.BytesIO(fh.read()))
            img.load()
    except Exception as exc:   # missing file, not an image, decompression bomb...
        log.warning("cannot optimise %s: %s", name, exc)
        return {}
    img = ImageOps.exif_transpose(img)           # upright, as the phone showed it
    if img.mode in ("P", "LA"):
        img = img.convert("RGBA")
    elif img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")                  # CMYK, 16-bit... -> RGB
    w, h = img.size
    encoded = {}                 # real width -> WebP bytes (a small original answers for the bigger sizes too)
    for target in WIDTHS:
        width = min(target, w)
        if width not in encoded:
            copy = img if width == w else img.resize((width, max(1, round(h * width / w))), Image.LANCZOS)
            buf = io.BytesIO()
            copy.save(buf, "WEBP", quality=QUALITY, method=4)     # no exif/icc passed -> metadata removed
            encoded[width] = buf.getvalue()
        _write(storage, derived_name(name, target), encoded[width])
    data = {"w": w, "h": h, "widths": sorted(encoded)}
    _write(storage, manifest_name(name), json.dumps(data).encode("utf-8"))
    cache.set(_cache_key(name), data, CACHE_SECONDS)
    return data


def url_for(field_or_name, width):
    """URL of the WebP copy closest to `width` (or the original's URL when not optimised yet)."""
    name = getattr(field_or_name, "name", field_or_name) or ""
    data = info(name)
    if data.get("widths"):
        target = next((t for t in WIDTHS if t >= width), WIDTHS[-1])
        return default_storage.url(derived_name(name, target))
    try:
        return field_or_name.url if hasattr(field_or_name, "url") else default_storage.url(name)
    except ValueError:
        return ""


def srcset(field_or_name):
    """'…-400.webp 400w, …-800.webp 800w, …' (only the widths that exist; empty when not optimised)."""
    name = getattr(field_or_name, "name", field_or_name) or ""
    data = info(name)
    if not data.get("widths"):
        return ""
    parts, seen = [], set()
    for t in WIDTHS:
        real = min(t, data["w"])
        if real in seen:
            continue
        seen.add(real)
        parts.append(f"{default_storage.url(derived_name(name, t))} {real}w")
    return ", ".join(parts)


def delete_copies(name, storage=None):
    storage = storage or default_storage
    for t in WIDTHS:
        n = derived_name(name, t)
        if storage.exists(n):
            storage.delete(n)
    if storage.exists(manifest_name(name)):
        storage.delete(manifest_name(name))
    cache.delete(_cache_key(name))


# ---------------------------------------------------------------------------
# New uploads
# ---------------------------------------------------------------------------
def queue(names):
    names = [n for n in names if n]
    if not names:
        return
    from .tasks import optimize_images_task

    def send():
        try:
            optimize_images_task.delay(names)
        except Exception:      # no worker / broker: do it now (a few hundred ms per photo)
            for n in names:
                optimize(n)
    transaction.on_commit(send)


def _on_save(sender, instance, raw=False, **kwargs):
    if raw:
        return
    fields = SOURCES.get(sender._meta.label, ())
    try:
        names = [getattr(instance, f).name for f in fields if getattr(instance, f, None)]
        queue([n for n in names if not info(n).get("widths")])
    except Exception:   # never block saving a product because of an image
        log.exception("could not queue image optimisation")


for _label in SOURCES:
    post_save.connect(_on_save, sender=_label, dispatch_uid=f"imgopt_{_label}")
