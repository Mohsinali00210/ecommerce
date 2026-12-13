"""Guest checkout with the browser session (no account is created).

    cart       Cart(user=None, session_key=...) - its id is also kept in the session, so it
               survives Django changing the session key (sign-in, sign-out)
    addresses  Address(user=None, session_key=...)
    orders     Order(user=None, guest_name/email/phone); the session remembers its order ids so the
               confirmation page and bank-receipt upload work; e-mails carry the private order link.
               The ids are also kept in a signed cookie (sz_go, 6 months) so "My Orders" keeps working
               for the guest on this browser after the session ends or they sign out
               (GuestOrdersCookieMiddleware below).
    sign-in    the guest cart is merged into the account cart (signals in accounts/signals.py)
"""
from django.db.models import Q

SESSION_CART = "guest_cart_id"
SESSION_ORDERS = "guest_order_ids"
SESSION_ADDRESSES = "guest_address_ids"


def enabled():
    from adminpanel.models import StoreSettings
    return bool(getattr(StoreSettings.get(), "guest_checkout_enabled", False))


def session_key(request, create=True):
    if not request.session.session_key and create:
        request.session.save()          # creates the key (and the cookie on the response)
    return request.session.session_key or ""


def get_cart(request, create=False):
    """The visitor's active cart: the account's, or the session's for signed-out visitors."""
    from Web.models import Cart
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        cart = Cart.objects.filter(user=user, is_active=True, is_deleted=False).order_by("-id").first()
        if cart is None and create:
            cart = Cart.objects.create(user=user, is_active=True)
        return cart
    cart = None
    cid = request.session.get(SESSION_CART)
    if cid:
        cart = Cart.objects.filter(pk=cid, user__isnull=True, is_active=True, is_deleted=False).first()
    key = session_key(request, create=create)
    if cart is None and key:
        cart = (Cart.objects.filter(session_key=key, user__isnull=True, is_active=True, is_deleted=False)
                .order_by("-id").first())
    if cart is None and create:
        cart = Cart.objects.create(session_key=key, user=None, is_active=True)
    if cart is not None and request.session.get(SESSION_CART) != cart.pk:
        request.session[SESSION_CART] = cart.pk
    return cart


def address_q(request):
    """Addresses the visitor may use: their account's, or this session's."""
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return Q(user=user)
    key = request.session.session_key
    ids = [i for i in request.session.get(SESSION_ADDRESSES, []) if isinstance(i, int)]
    own = Q(pk__in=ids)
    if key:
        own |= Q(session_key=key)
    return Q(user__isnull=True) & own


def remember_address(request, address):
    ids = [i for i in request.session.get(SESSION_ADDRESSES, []) if isinstance(i, int)][-19:]
    ids.append(address.pk)
    request.session[SESSION_ADDRESSES] = ids


COOKIE = "sz_go"
COOKIE_AGE = 60 * 60 * 24 * 183
COOKIE_SALT = "shanzee.guest-orders"
MAX_REMEMBERED = 30


def _cookie_ids(request):
    from django.core import signing
    raw = getattr(request, "COOKIES", {}).get(COOKIE)
    if not raw:
        return []
    try:
        value = signing.loads(raw, salt=COOKIE_SALT, max_age=COOKIE_AGE)
    except signing.BadSignature:
        return []
    return [i for i in (value if isinstance(value, list) else []) if isinstance(i, int)]


def guest_order_ids(request):
    """Ids of guest orders placed (or verified) on this browser: session + signed cookie."""
    ids = [i for i in (request.session.get(SESSION_ORDERS) or []) if isinstance(i, int)]
    for i in _cookie_ids(request):
        if i not in ids:
            ids.append(i)
    return ids[-MAX_REMEMBERED:]


def remember_order(request, order):
    ids = [i for i in guest_order_ids(request) if i != order.pk][-(MAX_REMEMBERED - 1):]
    ids.append(order.pk)
    request.session[SESSION_ORDERS] = ids
    if order.user_id is None:
        request._sz_guest_orders = ids         # written to the cookie by the middleware


def forget_orders(request):
    """"Remove my orders from this browser" (shared / public computers)."""
    request.session.pop(SESSION_ORDERS, None)
    request._sz_guest_orders = []


def owns_order(request, order):
    user = getattr(request, "user", None)
    if order.user_id:
        return bool(getattr(user, "is_authenticated", False) and order.user_id == user.pk)
    return order.pk in guest_order_ids(request)


def guest_orders(request):
    """This browser's guest orders, newest first."""
    from Web.models import Order
    ids = guest_order_ids(request)
    if not ids:
        return Order.objects.none()
    return (Order.objects.filter(pk__in=ids, user__isnull=True, is_deleted=False)
            .prefetch_related("items__product__images", "items__variant").order_by("-created_at"))


class GuestOrdersCookieMiddleware:
    """Writes / clears the signed guest-orders cookie when a view changed the list."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        ids = getattr(request, "_sz_guest_orders", None)
        if ids is not None:
            from django.conf import settings
            from django.core import signing
            if ids:
                response.set_cookie(COOKIE, signing.dumps([i for i in ids if isinstance(i, int)], salt=COOKIE_SALT),
                                    max_age=COOKIE_AGE, samesite="Lax", secure=not settings.DEBUG, httponly=True)
            else:
                response.delete_cookie(COOKIE, samesite="Lax")
        return response


def merge_into_user(request, user):
    """Sign-in: move the session cart's items into the account cart; keep "Buy now" selections
    pointing at the right items; give the session's addresses to the account."""
    from accounts.models import Address
    from Web.models import Cart, CartItem
    cid = request.session.get(SESSION_CART)
    src = Cart.objects.filter(pk=cid, user__isnull=True).first() if cid else None
    remap = {}
    if src is not None:
        dst = (Cart.objects.filter(user=user, is_active=True, is_deleted=False).order_by("-id").first()
               or Cart.objects.create(user=user, is_active=True))
        for item in CartItem.objects.filter(cart=src, is_deleted=False):
            existing = CartItem.objects.filter(cart=dst, product=item.product, variant=item.variant,
                                               is_deleted=False).first()
            if existing:
                existing.quantity = max(existing.quantity, item.quantity)
                existing.is_active = True
                existing.save()
                remap[item.pk] = existing.pk
                item.delete()
            else:
                item.cart = dst
                item.save()
                remap[item.pk] = item.pk
        src.is_active = False
        src.save(update_fields=["is_active"])
        request.session.pop(SESSION_CART, None)
    if remap and request.session.get("checkout_items"):
        items = request.session["checkout_items"]
        for it in items:
            try:
                old = int(it.get("cart_item_id"))
            except (TypeError, ValueError):
                continue
            if old in remap:
                it["cart_item_id"] = remap[old]
        request.session["checkout_items"] = items
    ids = [i for i in request.session.pop(SESSION_ADDRESSES, []) if isinstance(i, int)]
    if ids:  # (the session key has already changed at sign-in; the ids in the session data haven't)
        Address.objects.filter(user__isnull=True, pk__in=ids).update(user=user, session_key="")
    return len(remap)
