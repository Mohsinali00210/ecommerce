"""SEO fields shared by products, categories, brands and blog posts.

Every field is optional. An empty field means "use the automatic default", which is
worked out when the page is shown (storefront/seo_defaults.py) and never written back,
so a value typed by hand is never overwritten by an update, an import or a template change.
"""
from django.core.exceptions import ValidationError
from django.db import models

TITLE_MAX = 70          # what Google usually shows; longer titles are cut with "..."
DESCRIPTION_MAX = 160


def validate_canonical(value):
    value = (value or "").strip()
    if value and not (value.startswith("/") or value.startswith("https://") or value.startswith("http://")):
        raise ValidationError("Use a path like /category/lawn/ or a full https:// address.")
    if value.startswith("//"):
        raise ValidationError("Use a path like /category/lawn/ or a full https:// address.")


class SeoExtra(models.Model):
    """The fields Product and BlogPost did not have yet."""
    canonical_url = models.CharField(
        max_length=500, blank=True, validators=[validate_canonical],
        help_text="Leave empty: the page's own address is used. Only set this to point Google at another page.")
    related_keywords = models.CharField(max_length=500, blank=True,
                                        help_text="Comma separated. Used for the keyword map and on-page checks.")
    og_title = models.CharField("Social title", max_length=120, blank=True,
                                help_text="Title shown when shared on Facebook / WhatsApp. Empty: the SEO title.")
    og_description = models.CharField("Social description", max_length=300, blank=True,
                                      help_text="Empty: the meta description.")
    og_image = models.ImageField("Social image", upload_to="seo/og/", blank=True,
                                 help_text="1200x630 px works best. Empty: the main image.")
    noindex = models.BooleanField("Hide from search engines", default=False,
                                  help_text="Adds noindex and leaves the page out of the sitemap.")

    class Meta:
        abstract = True


class SeoFields(SeoExtra):
    """Full set for categories and brands."""
    meta_title = models.CharField("SEO title", max_length=255, blank=True,
                                  help_text="Empty: made automatically from the name.")
    meta_description = models.TextField(blank=True, help_text="Empty: made automatically.")
    focus_keyword = models.CharField(max_length=120, blank=True)
    image_alt = models.CharField("Image alt text", max_length=255, blank=True,
                                 help_text="Describes the image for Google Images and screen readers. Empty: the name.")
    description = models.TextField(blank=True, help_text="Intro text shown at the top of the page (plain text).")

    class Meta:
        abstract = True


def keyword_list(obj):
    """Focus keyword + related keywords, lower-cased, without duplicates."""
    words = [focus_of(obj)] + (getattr(obj, "related_keywords", "") or "").split(",")
    seen, out = set(), []
    for w in words:
        k = " ".join(w.lower().split())
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def focus_of(obj):
    """Main keyword (Product keeps its old comma separated 'focus_keywords' field: the first one counts)."""
    raw = getattr(obj, "focus_keyword", None)
    if raw is None:
        raw = (getattr(obj, "focus_keywords", "") or "").split(",")[0]
    return " ".join((raw or "").lower().split())
