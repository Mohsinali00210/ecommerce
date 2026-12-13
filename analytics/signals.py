"""Hooks that record activity without changing any view: cart, wishlist, orders, sign-ups."""
import logging

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from . import tracking

log = logging.getLogger("analytics")


@receiver(post_save, sender="Web.CartItem", dispatch_uid="analytics_cart")
def cart_item_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    user = getattr(instance.cart, "user", None)
    tracking.product_event("add_to_cart", instance.product, instance.variant, quantity=instance.quantity, user=user)
    info = tracking.info_or_none()
    if info:
        from . import shares
        try:
            shares.bump(info, "add_to_carts")
        except Exception:
            log.exception("analytics: share add-to-cart not counted")
    tracking.record_activity("add_to_cart", user=user, details={
        "product": instance.product_id, "variant": instance.variant_id, "quantity": instance.quantity,
        "price": str(instance.price)})


@receiver(post_save, sender="products.Wishlist", dispatch_uid="analytics_wishlist")
def wishlist_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    tracking.product_event("wishlist", instance.product, user=instance.user)
    tracking.record_activity("wishlist_add", user=instance.user, details={"product": instance.product_id})


@receiver(post_save, sender="Web.OrderItem", dispatch_uid="analytics_purchase")
def order_item_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created or not instance.product_id:
        return
    tracking.product_event("purchase", instance.product, instance.variant, quantity=instance.quantity,
                           user=instance.order.user)


@receiver(post_save, sender="Web.Order", dispatch_uid="analytics_order")
def order_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    tracking.record_order(instance)


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="analytics_signup")
def user_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    if tracking.info_or_none() is None:      # created from the shell / a command, not a visitor
        return
    tracking.record_activity("signup", user=instance, username=instance.email or "")
