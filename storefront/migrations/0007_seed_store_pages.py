"""Create About us, Terms & Conditions, Shipping policy and Return policy with starting texts
(storefront/pages.py DEFAULTS). Pages that already exist are left untouched."""
from django.db import migrations


def seed(apps, schema_editor):
    from storefront.pages import DEFAULTS
    StorePage = apps.get_model("storefront", "StorePage")
    for p in DEFAULTS:
        StorePage.objects.get_or_create(slug=p["slug"], defaults={
            "title": p["title"], "body": p["body"], "meta_description": p["meta_description"],
            "sort_order": p["sort_order"], "is_published": True, "show_in_footer": True})


class Migration(migrations.Migration):
    dependencies = [("storefront", "0006_seo_phase1")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
