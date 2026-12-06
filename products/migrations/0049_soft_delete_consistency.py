"""Rows deleted before this release only had is_deleted=True. Make them match the admin
"Delete" button: is_active=False (and status=inactive for products), so every list that filters
on is_active / status hides them too."""
from django.db import migrations


def normalise(apps, schema_editor):
    for app, model in (("products", "Product"), ("products", "Category"), ("products", "Brand"),
                       ("Web", "Order")):
        M = apps.get_model(app, model)
        M.objects.filter(is_deleted=True).update(is_active=False)
    apps.get_model("products", "Product").objects.filter(is_deleted=True).update(status="inactive")


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0048_category_brand_slugs"),
        ("Web", "0028_shipping_tax"),
    ]
    operations = [migrations.RunPython(normalise, migrations.RunPython.noop)]
