"""Category / brand slugs for clean URLs (/category/<slug>/, /brand/<slug>/).

1. add the column (not unique yet)   2. fill it from the names (unique, -2/-3 on clashes)
3. make it unique.
"""
from django.db import migrations, models
from django.utils.text import slugify


def _fill(model, fallback):
    used = set()
    for obj in model.objects.order_by("pk"):
        base = (slugify(obj.name or "", allow_unicode=True) or fallback)[:110].strip("-") or fallback
        slug, n = base, 2
        while slug in used:
            slug = f"{base}-{n}"
            n += 1
        used.add(slug)
        model.objects.filter(pk=obj.pk).update(slug=slug)


def fill(apps, schema_editor):
    _fill(apps.get_model("products", "Category"), "category")
    _fill(apps.get_model("products", "Brand"), "brand")


class Migration(migrations.Migration):
    dependencies = [("products", "0047_remove_productvariant_variant_ids_and_more")]

    operations = [
        migrations.AddField("category", "slug", models.SlugField(max_length=120, blank=True, default="",
                                                                  allow_unicode=True, db_index=False)),
        migrations.AddField("brand", "slug", models.SlugField(max_length=120, blank=True, default="",
                                                               allow_unicode=True, db_index=False)),
        migrations.RunPython(fill, migrations.RunPython.noop),
        migrations.AlterField("category", "slug", models.SlugField(
            max_length=120, unique=True, blank=True, allow_unicode=True,
            help_text="Used in the URL /category/<slug>/ (made from the name when empty)")),
        migrations.AlterField("brand", "slug", models.SlugField(
            max_length=120, unique=True, blank=True, allow_unicode=True,
            help_text="Used in the URL /brand/<slug>/ (made from the name when empty)")),
    ]
