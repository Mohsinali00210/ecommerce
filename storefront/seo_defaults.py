"""Automatic SEO titles / descriptions and one place that answers "what will Google see for this item?".

Used by the live pages (storefront/seo.py), the SEO editor preview, the bulk editor, CSV export
and the keyword map, so they always agree. A value typed by hand always wins; the automatic text
is worked out on the fly and never saved.
"""
import re
from string import Formatter

from django.utils.html import strip_tags

from products.seo_fields import DESCRIPTION_MAX, TITLE_MAX, focus_of, keyword_list

KINDS = ("product", "category", "brand", "post")
KIND_LABELS = {"product": "Products", "category": "Categories", "brand": "Brands", "post": "Blog posts"}
KIND_ONE = {"product": "Product", "category": "Category", "brand": "Brand", "post": "Blog post"}
PLACEHOLDERS = ("name", "site_name", "suffix", "category", "brand", "price", "summary", "default_description")


def clean(value, length=DESCRIPTION_MAX):
    text = re.sub(r"\s+", " ", strip_tags(str(value or ""))).strip()
    if len(text) <= length:
        return text
    cut = text[:length - 1].rsplit(" ", 1)[0].rstrip(",.;:-")
    return cut + "…"


class _Safe(dict):
    def __missing__(self, key):
        return ""


def fill(template, values):
    """str.format that ignores unknown or broken placeholders instead of failing."""
    try:
        names = {f for _, f, _, _ in Formatter().parse(template or "") if f}
    except ValueError:
        return template or ""
    safe = _Safe({k: v for k, v in values.items() if k in names})
    try:
        return (template or "").format_map(safe)
    except (ValueError, IndexError, KeyError, AttributeError):
        return template or ""


def model_for(kind):
    from products.models import Brand, Category, Product
    from UserPanel.models import BlogPost
    return {"product": Product, "category": Category, "brand": Brand, "post": BlogPost}[kind]


def kind_of(obj):
    return {"Product": "product", "Category": "category", "Brand": "brand", "BlogPost": "post"}.get(
        type(obj).__name__, "")


def name_of(obj):
    return getattr(obj, "title", None) if kind_of(obj) == "post" else getattr(obj, "name", "")


def _summary(obj, kind):
    if kind == "product":
        return obj.brief_description or obj.description
    if kind == "post":
        from storefront.seo import plain_text
        return obj.excerpt or plain_text(obj.content)
    return getattr(obj, "description", "")


def values(obj, seo=None):
    from .models import SeoSettings
    seo = seo or SeoSettings.get()
    kind = kind_of(obj)
    v = {"name": name_of(obj) or "", "site_name": seo.site_name, "suffix": seo.title_suffix or "",
         "default_description": seo.default_description, "summary": clean(_summary(obj, kind), 300),
         "category": "", "brand": "", "price": ""}
    if kind == "product":
        try:   # .all() uses prefetch_related("category") when the caller did it (bulk lists)
            cat = next((c for c in obj.category.all() if not c.is_deleted), None) if obj.pk else None
        except Exception:
            cat = None
        v["category"] = cat.name if cat else ""
        v["brand"] = obj.brand.name if getattr(obj, "brand_id", None) else ""
        v["price"] = f"Rs {obj.price:,.0f}" if obj.price is not None else ""
    elif kind == "category":
        v["category"] = obj.name
    elif kind == "brand":
        v["brand"] = obj.name
    return v


def auto_title(obj, seo=None):
    from .models import SeoSettings
    seo = seo or SeoSettings.get()
    kind = kind_of(obj)
    template = getattr(seo, f"{kind}_title_template", "") or "{name}{suffix}"
    text = " ".join(fill(template, values(obj, seo)).split())
    return text or seo.home_title


def auto_description(obj, seo=None):
    from .models import SeoSettings
    seo = seo or SeoSettings.get()
    kind = kind_of(obj)
    template = getattr(seo, f"{kind}_description_template", "") or "{summary}"
    v = values(obj, seo)
    text = clean(fill(template, v))
    if not text and kind in ("category", "brand"):
        text = clean(v["summary"])
    return text or clean(seo.default_description)


def title(obj, seo=None):
    return (obj.meta_title or "").strip() or auto_title(obj, seo)


def description(obj, seo=None):
    return clean(obj.meta_description) or auto_description(obj, seo)


def image_alt(obj):
    return (getattr(obj, "image_alt", "") or "").strip() or name_of(obj) or ""


URL_NAMES = {"product": "home:Product_Details", "category": "home:category-products",
             "brand": "home:brand-products", "post": "home:blog-detail"}


def public_url(obj, kind=None, slug=None):
    """Site-relative address, e.g. /product/lawn-suit/ ('' when there is no slug)."""
    from django.urls import NoReverseMatch, reverse
    kind, slug = kind or kind_of(obj), slug if slug is not None else getattr(obj, "slug", "")
    if not slug:
        return ""
    try:
        return reverse(URL_NAMES[kind], args=[slug])
    except (NoReverseMatch, KeyError):
        return ""


def is_public(obj):
    kind = kind_of(obj)
    if kind == "post":
        return obj.status == "published" and not getattr(obj, "is_deleted", False)
    if kind == "product":
        return (not obj.is_deleted and obj.is_active and obj.status in ("active", "featured")
                and obj.visible_individually)
    return obj.is_active and not obj.is_deleted


def checks(obj, seo=None):
    """Plain-language problems/hints for the editor and the bulk list: [(level, text)]."""
    out = []
    t, d = title(obj, seo), description(obj, seo)
    focus = focus_of(obj)
    if not (obj.meta_title or "").strip():
        out.append(("info", "SEO title is automatic."))
    if len(t) > TITLE_MAX:
        out.append(("warn", f"Title is {len(t)} characters; Google shows about {TITLE_MAX}."))
    if len(t) < 25:
        out.append(("warn", "Title is short; add what it is and a selling point."))
    if not clean(obj.meta_description):
        out.append(("info", "Meta description is automatic."))
    if len(d) < 70:
        out.append(("warn", "Description is short (aim for 120-160 characters)."))
    if not focus:
        out.append(("warn", "No focus keyword."))
    else:
        if focus not in t.lower():
            out.append(("warn", "Focus keyword is not in the title."))
        if focus not in d.lower():
            out.append(("info", "Focus keyword is not in the description."))
        if focus.replace(" ", "-") not in (obj.slug or "").lower():
            out.append(("info", "Focus keyword is not in the address (slug). Changing it adds a 301 redirect."))
    if getattr(obj, "noindex", False):
        out.append(("warn", "Hidden from search engines (noindex)."))
    if getattr(obj, "canonical_url", ""):
        out.append(("info", "Canonical points to another address."))
    return out


def row(obj, seo=None):
    """Everything the bulk editor / CSV needs about one item."""
    return {
        "kind": kind_of(obj), "id": obj.pk, "name": name_of(obj), "slug": obj.slug, "url": public_url(obj),
        "public": is_public(obj),
        "meta_title": obj.meta_title or "", "meta_description": obj.meta_description or "",
        "auto_title": auto_title(obj, seo), "auto_description": auto_description(obj, seo),
        "title": title(obj, seo), "description": description(obj, seo),
        "focus_keyword": focus_of(obj), "keywords": keyword_list(obj),
        "related_keywords": getattr(obj, "related_keywords", "") or "",
        "noindex": bool(getattr(obj, "noindex", False)), "canonical_url": getattr(obj, "canonical_url", "") or "",
    }
