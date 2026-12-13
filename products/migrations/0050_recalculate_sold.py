"""One-off: recalculate Product.sold from real orders (see products/sold.py)."""
from django.db import migrations
from django.db.models import Q, Sum

NOT_SOLD_STATUSES = ("cancelled", "returned", "return_in_transit", "failed")


def forwards(apps, schema_editor):
    Product = apps.get_model("products", "Product")
    OrderItem = apps.get_model("Web", "OrderItem")
    counts = dict(
        OrderItem.objects.filter(is_deleted=False, order__is_deleted=False, product__isnull=False)
        .exclude(order__status__in=NOT_SOLD_STATUSES)
        .filter(Q(order__payment_method="cod") | Q(order__payment_status="paid"))
        .values("product_id").annotate(n=Sum("quantity")).values_list("product_id", "n"))
    for pk, current in Product.objects.values_list("pk", "sold"):
        n = int(counts.get(pk) or 0)
        if n != current:
            Product.objects.filter(pk=pk).update(sold=n)


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0049_soft_delete_consistency"),
        ("Web", "0028_shipping_tax"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
