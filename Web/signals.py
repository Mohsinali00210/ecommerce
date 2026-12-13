"""Email the customer whenever an order's status changes."""
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Order


@receiver(pre_save, sender=Order)
def _remember_status(sender, instance, **kwargs):
    instance._email_old_status = (Order.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
                                  if instance.pk else None)


@receiver(post_save, sender=Order)
def _status_changed(sender, instance, created, **kwargs):
    old = getattr(instance, "_email_old_status", None)
    if created or old is None or old == instance.status or getattr(instance, "_skip_status_email", False):
        return
    from .order_emails import send_order_status_email
    oid, status = instance.pk, instance.status
    transaction.on_commit(lambda: send_order_status_email.delay(oid, status))


# ---------------------------------------------------------------------------
# Product "sold" count = confirmed order lines (products/sold.py)
# ---------------------------------------------------------------------------
from django.db.models.signals import post_delete as _sold_post_delete  # noqa: E402
from django.db.models.signals import post_save as _sold_post_save  # noqa: E402


def _recalc_sold(fn, *args):
    try:
        fn(*args)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("sold count not updated")


@receiver(_sold_post_save, sender="Web.OrderItem", dispatch_uid="sold_order_item_saved")
@receiver(_sold_post_delete, sender="Web.OrderItem", dispatch_uid="sold_order_item_deleted")
def sold_item_changed(sender, instance, raw=False, **kwargs):
    if raw or not instance.product_id:
        return
    from products import sold
    _recalc_sold(sold.recalculate, [instance.product_id])


@receiver(_sold_post_save, sender="Web.Order", dispatch_uid="sold_order_saved")
def sold_order_changed(sender, instance, created=False, raw=False, **kwargs):
    if raw or created:              # a new order has no lines yet; they count themselves
        return
    from products import sold
    _recalc_sold(sold.for_order, instance)
