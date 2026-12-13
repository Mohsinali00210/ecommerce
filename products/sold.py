"""Product.sold = units really sold, recalculated from order lines (never edited by hand).

Counted: order lines of orders that are
    - not deleted, and
    - not cancelled / returned / returning / payment failed, and
    - cash on delivery, or already paid (online, card, wallet, bank transfer).
So unpaid online orders, cancellations and returns never inflate the number, and stock
corrections in the admin don't change it.

Kept up to date by products/signals.py (order or order line saved / deleted).
For existing data: `python manage.py recalculate_sold` (also run once by migration 0050).
"""
from django.db.models import Q, Sum

NOT_SOLD_STATUSES = ("cancelled", "returned", "return_in_transit", "failed")


def counted_lines():
    from Web.models import OrderItem
    return (OrderItem.objects.filter(is_deleted=False, order__is_deleted=False, product__isnull=False)
            .exclude(order__status__in=NOT_SOLD_STATUSES)
            .filter(Q(order__payment_method="cod") | Q(order__payment_status="paid")))


def recalculate(product_ids=None):
    """Update Product.sold for these products (None = every product). Returns how many changed."""
    from products.models import Product
    lines = counted_lines()
    products = Product._base_manager.all()
    if product_ids is not None:
        ids = {int(i) for i in product_ids if i}
        if not ids:
            return 0
        lines = lines.filter(product_id__in=ids)
        products = products.filter(pk__in=ids)
    counts = dict(lines.values("product_id").annotate(n=Sum("quantity")).values_list("product_id", "n"))
    changed = 0
    for pk, current in products.values_list("pk", "sold").iterator():
        n = int(counts.get(pk) or 0)
        if n != current:
            Product._base_manager.filter(pk=pk).update(sold=n)
            changed += 1
    return changed


def for_order(order):
    ids = list(order.items.values_list("product_id", flat=True)) if order.pk else []
    if ids:
        recalculate(ids)
