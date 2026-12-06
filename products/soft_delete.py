"""Admin "Delete" for products, categories, brands and orders: nothing is erased.

The row gets is_deleted=True and is_active=False, so it disappears from the shop, search, feeds,
sitemaps and admin lists (they all filter is_deleted=False), while orders, reports and payments
that point at it keep working. A category takes its sub-categories with it.
"""


def soft_delete(obj, user=None):
    from products.models import Category
    fields = {"is_deleted": True}
    if hasattr(obj, "is_active"):
        fields["is_active"] = False
    if hasattr(obj, "modified_by") and getattr(user, "pk", None):
        fields["modified_by"] = user
    from products.models import Product
    if isinstance(obj, Product):
        fields["status"] = "inactive"      # every status="active" query drops it too
    if isinstance(obj, Category):
        ids, frontier = [obj.pk], [obj.pk]
        while frontier:
            frontier = list(Category.objects.filter(parent_id__in=frontier, is_deleted=False)
                            .values_list("pk", flat=True))
            ids.extend(frontier)
        Category.objects.filter(pk__in=ids).update(is_deleted=True, is_active=False)
        return len(ids)
    type(obj).objects.filter(pk=obj.pk).update(**fields)
    for k, v in fields.items():
        setattr(obj, k, v)
    return 1
