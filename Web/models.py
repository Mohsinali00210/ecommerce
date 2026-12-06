from django.db import models
from django.conf import settings
from accounts.models import Address
from products.models import ProductVariant,Product
from django.core.exceptions import ValidationError

class BaseAuditModel(models.Model):
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="%(class)s_created")
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="%(class)s_modified")

    class Meta:
        abstract = True
class Cart(BaseAuditModel):
    user = models.ForeignKey( settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="carts" )
    session_key = models.CharField(max_length=40, null=True, blank=True)
    def __str__(self):
        return f"Cart ({self.user or self.session_key})"

# Create your models here.
class CartItem(BaseAuditModel):
    cart = models.ForeignKey( Cart, related_name="items", on_delete=models.CASCADE )
    product = models.ForeignKey( "products.Product", on_delete=models.CASCADE )
    variant = models.ForeignKey( "products.ProductVariant", on_delete=models.SET_NULL, null=True, blank=True )
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField( max_digits=12, decimal_places=2, help_text="Price at the time of adding to cart" )
    class Meta:
        unique_together = ("cart", "product", "variant")
    def __str__(self):
        return f"{self.product} x {self.quantity}"

import uuid
import qrcode
from io import BytesIO
from django.core.files import File


def adjust_variant_stock(variant_id, delta):
    """Change a variant's stock by `delta` (negative = sell) with single SQL
    UPDATEs, keep the product's stock/sold in sync. Returns False when there
    isn't enough stock for a sale."""
    from django.db.models import F
    from django.db.models.functions import Greatest

    qs = ProductVariant.objects.filter(pk=variant_id)
    if delta < 0:
        qs = qs.filter(stock_quantity__gte=-delta)
    if not qs.update(stock_quantity=F("stock_quantity") + delta):
        return False
    variant = ProductVariant.objects.select_related("product").get(pk=variant_id)
    product = variant.product
    if product.is_simple:
        if variant.is_active:
            Product.objects.filter(pk=product.pk).update(stock_quantity=variant.stock_quantity)
    else:
        product.sync_stock_from_variants()
    Product.objects.filter(pk=product.pk).update(sold=Greatest(F("sold") - delta, 0))
    return True

class Order(BaseAuditModel):
    PAYMENT_METHODS = [
        ('cod', 'Cash on Delivery'),
        ('bank', 'Bank Transfer'),
        ('online', 'Online (card / wallet)'),
        ('card', 'Card Payment'),      # legacy
        ('wallet', 'Wallet'),          # legacy
    ]
    PAYMENT_STATUS = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('refunded', 'Refunded'),
    ]
    ORDER_STATUS = [
        ('pending', 'Pending'),
        ('submited', 'Submited'),
        ('processing', 'Processing'),
        ('booked', 'Booked with courier'),
        ('shipped', 'Shipped'),
        ('out_for_delivery', 'Out for delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
        ('return_in_transit', 'Returning'),
        ('returned', 'Returned'),
        ('dispatch', 'Dispatch'),
        ('ordersuccessfull', 'Order Success Full'),
        ('failed', 'Payment Failed'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders")
    # Guest checkout (no account): contact details typed at checkout
    guest_name = models.CharField(max_length=255, blank=True)
    guest_email = models.EmailField(blank=True)
    guest_phone = models.CharField(max_length=30, blank=True)
    billing_address = models.ForeignKey(Address, on_delete=models.SET_NULL, null=True, blank=True, related_name="billing_orders")
    shipping_address = models.ForeignKey(Address, on_delete=models.SET_NULL, null=True, blank=True, related_name="shipping_orders")
    order_number = models.CharField(max_length=20, unique=True, blank=True)
    tracking_number = models.CharField(
        max_length=100,
        unique=True,
        null=True,     # 👈 allow NULL
        blank=True,    # 👈 allow empty in forms/admin
    )

    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    shipping_charges = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shipping_tax = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                                       help_text="Tax on the shipping charge (Store settings > Tax on shipping)")
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHODS, default='cod')
    status = models.CharField(max_length=20, choices=ORDER_STATUS, default='pending')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default='pending')
    placed_at = models.DateTimeField(auto_now_add=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    transaction_id = models.CharField(max_length=100, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    qr_code = models.ImageField(upload_to='qrcodes/', blank=True, null=True)

    def generate_order_number(self):
        return f"ORD-{uuid.uuid4().hex[:8].upper()}"
    

    def save(self, *args, **kwargs):
        if self.pk:
            old_order = Order.objects.get(pk=self.pk)
            if old_order.status not in ['cancelled', 'returned'] and self.status in ['cancelled', 'returned']:
                for item in self.items.all():
                    if item.variant_id:
                        adjust_variant_stock(item.variant_id, item.quantity)
        if not self.order_number:
            self.order_number = self.generate_order_number()
            
        if not self.qr_code:
            def _addr(a):
                return ",".join(str(x or "") for x in (a.street_address, a.city, a.state, a.country)) if a else ""
            # customer_name: account name, or the guest's checkout name
            qr_data = (f"Order No: {self.order_number}\nName: {self.customer_name}\n"
                       f"shipping Address: {_addr(self.shipping_address)}\n"
                       f"Billing Address: {_addr(self.billing_address)}\nTotal: {self.total_amount}")
            qr_img = qrcode.make(qr_data)
            blob = BytesIO()
            qr_img.save(blob, 'PNG')
            self.qr_code.save(f"order_{self.order_number}.png", File(blob), save=False)

        super().save(*args, **kwargs)
    def __str__(self):
        return f"Order {self.order_number or self.id} - {self.user}"


def _order_customer_email(self):
    return (getattr(self.user, "email", "") or self.guest_email or "") if self.user_id else (self.guest_email or "")


def _order_customer_name(self):
    if self.user_id and getattr(self.user, "full_name", ""):
        return self.user.full_name
    addr = self.shipping_address
    return self.guest_name or getattr(addr, "full_name", "") or ""


def _order_customer_phone(self):
    addr = self.shipping_address
    return self.guest_phone or getattr(addr, "phone", "") or getattr(self.user, "mobile", "") or ""


# Same customer details whether the order was placed with an account or as a guest
Order.customer_email = property(_order_customer_email)
Order.customer_name = property(_order_customer_name)
Order.customer_phone = property(_order_customer_phone)
Order.is_guest_order = property(lambda self: self.user_id is None)


class OrderItem(BaseAuditModel):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=12, decimal_places=2, help_text="Price at time of order")
    total = models.DecimalField(max_digits=12, decimal_places=2, help_text="price * quantity")

    def save(self, *args, **kwargs):
        self.total = self.price * self.quantity
        if not self.pk and self.variant_id:
            # Atomic, race-safe decrement: the UPDATE only succeeds while enough
            # stock is left, so two simultaneous checkouts can't oversell.
            if not adjust_variant_stock(self.variant_id, -self.quantity):
                raise ValidationError("Not enough stock available")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product} x {self.quantity}"
from accounts.models import User
class OrderSeenLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    order = models.ForeignKey("Order", on_delete=models.CASCADE, related_name="seen_logs")
    created_at = models.DateTimeField(auto_now_add=True)

    is_seen_by_admin = models.BooleanField(default=True)

    def __str__(self):
        return f"Order #{self.order.id} - {self.user.username}"
from django.conf import settings
from django.db import models


class SupportTicket(models.Model):

    SUPPORT_CHOICES = [
        ("order", "Order Issue"),
        ("payment", "Payment / Billing"),
        ("return", "Returns / Refunds"),
        ("account", "Account / Security"),
        ("product", "Product Question"),
        ("technical", "Technical Issue"),
        ("feedback", "Feedback"),
        ("other", "Others"),
    ]

    STATUS_CHOICES = [
        ("open", "Open"),
        ("in_progress", "In Progress"),
        ("closed", "Closed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True
    )

    name = models.CharField(max_length=255)
    email = models.EmailField()
    support_type = models.CharField(max_length=20, choices=SUPPORT_CHOICES)
    subject = models.CharField(max_length=255)
    message = models.TextField()
    attachment = models.FileField(upload_to="support_attachments/", null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="open")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.subject}"


class SupportTicketReply(models.Model):

    ticket = models.ForeignKey(
        SupportTicket,
        on_delete=models.CASCADE,
        related_name="replies"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    is_staff_reply = models.BooleanField(default=False)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        who = "Staff" if self.is_staff_reply else (self.sender or "Guest")
        return f"Reply to #{self.ticket_id} by {who}"


class OrderRequest(BaseAuditModel):
    REQUEST_TYPE_CHOICES = [
        ("cancel", "Cancel"),
        ("return", "Return"),
    ]

    PREFERRED_ACTION_CHOICES = [
        ("", "null"),
        ("refund", "Refund"),
        ("replacement", "Replacement"),
    ]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request_type = models.CharField(max_length=10, choices=REQUEST_TYPE_CHOICES)
    items = models.ManyToManyField(OrderItem, blank=True)
    reason = models.TextField(blank=True, null=True)
    preferred_action = models.CharField(max_length=20, choices=PREFERRED_ACTION_CHOICES, null=True, blank=True)
    attachment = models.FileField(upload_to="order_requests/", null=True, blank=True)
    status = models.CharField(max_length=20, default="pending")

    def __str__(self):
        return f"{self.order.order_number} - {self.request_type} by {self.user.email}"

class UserWallet(BaseAuditModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wallet"
    )
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.user.email} Wallet - {self.balance}"

class UserWalletTransaction(BaseAuditModel):
    TRANSACTION_TYPES = (
        ("credit", "Credit"),
        ("debit", "Debit"),
        ("returnorder", "Return Order"),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wallet_transactions"
    )

    wallet = models.ForeignKey(
        UserWallet,
        on_delete=models.CASCADE,
        related_name="transactions"
    )

    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.TextField(blank=True, null=True)

    order = models.ForeignKey(
        "Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.email} - {self.transaction_type} - {self.amount}"
class WithdrawalRequest(BaseAuditModel):
    METHODS = (
        ("jazzcash", "JazzCash"),
        ("easypaisa", "Easypaisa"),
        ("bank", "Bank Transfer"),
        ("stripe", "Stripe"),
    )
    STATUS = (
        ("pending", "Pending"),
        ("processing", "Processing (sent to provider)"),
        ("paid", "Approved & Paid"),
        ("rejected", "Rejected"),
        ("failed", "Payout Failed"),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="withdrawal_requests")
    wallet = models.ForeignKey(UserWallet, on_delete=models.CASCADE,
                               related_name="withdrawals")
    amount = models.DecimalField(max_digits=12, decimal_places=2)          # taken from the wallet
    fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)  # withdrawal charge
    net_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)  # sent to the user

    method = models.CharField(max_length=20, choices=METHODS)
    account_title = models.CharField(max_length=120)
    account_number = models.CharField(max_length=60)          # phone / IBAN / account no.
    bank_name = models.CharField(max_length=120, blank=True)  # only for bank transfer

    status = models.CharField(max_length=20, choices=STATUS, default="pending", db_index=True)
    admin_note = models.TextField(blank=True)
    gateway_reference = models.CharField(max_length=120, blank=True)  # payout id from gateway

    hold_transaction = models.ForeignKey(
        "UserWalletTransaction", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+")
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="+")
    processed_at = models.DateTimeField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.user.email} - {self.amount} - {self.status}"

    @property
    def payout_amount(self):
        """What is actually sent: amount minus the fee (old requests had no fee)."""
        return self.net_amount if self.net_amount is not None else self.amount - (self.fee or 0)
from django.conf import settings
from django.db import models


class OrderRequestComment(BaseAuditModel):

    request = models.ForeignKey(
        "OrderRequest",
        on_delete=models.CASCADE,
        related_name="comments"
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    status = models.CharField(max_length=50)
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_admin = models.BooleanField(default=False)

    def __str__(self):
        return f"Request #{self.request.id} - {self.status}"


# models.py
# models.py

from django.conf import settings
from django.db import models


class Notification(BaseAuditModel):

    NOTIFICATION_TYPES = [
        ('order_placed', 'Order Placed'),
        ('order_dispatched', 'Order Dispatched'),
        ('order_delivered', 'Order Delivered'),
        ('order_canceled', 'Order Canceled'),
        ('order_status', 'Order Status'),
        ('promotion', 'Promotion / Offer'),
    ]

    title = models.CharField(max_length=255)
    message = models.TextField()
    notification_type = models.CharField(max_length=50,choices=NOTIFICATION_TYPES)
    # Optional relations
    order = models.ForeignKey('Order',on_delete=models.CASCADE,null=True,blank=True)
    promotion = models.ForeignKey('products.Promotion',on_delete=models.CASCADE,null=True,blank=True)
    is_general = models.BooleanField(default=False)

    def __str__(self):
        return self.title


class NotificationRecipient(models.Model):
    notification = models.ForeignKey(Notification,on_delete=models.CASCADE,related_name="recipients")
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="user_notifications")
    is_read = models.BooleanField(default=False)
    seen_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        unique_together = ('notification', 'user')
    def __str__(self):
        return f"{self.user} - {self.notification.title}"





class ChatThread(BaseAuditModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product_id = models.IntegerField(null=True, blank=True)
    variant_id = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"Thread {self.id} - User {self.user_id}"


class ChatMessage(BaseAuditModel):
    SENDER_TYPE = (
        ('user', 'User'),
        ('admin', 'Admin'),
    )

    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name="messages")
    sender_type = models.CharField(max_length=10, choices=SENDER_TYPE)
    message = models.TextField()

    def __str__(self):
        return f"{self.sender_type}: {self.message[:20]}"
class ChatThreadRead(BaseAuditModel):
    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    last_read_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("thread", "user")

    def __str__(self):
        return f"Thread {self.thread_id} read by {self.user_id} @ {self.last_read_at}"

class WishToBuy(BaseAuditModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey("products.Product", on_delete=models.CASCADE)
    variant = models.ForeignKey("products.ProductVariant", on_delete=models.CASCADE,null=True, blank=True)


    def __str__(self):
        return f"{self.user} wants {self.product}"

class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
 
    def __str__(self):
        return self.email