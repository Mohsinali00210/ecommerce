from rest_framework import serializers
from Web.models import Notification,OrderItem,Order

from rest_framework.throttling import SimpleRateThrottle

class NotificationSerializer(serializers.ModelSerializer):

    class Meta:
        model = Notification
        fields = [
            "id",
            "title",
            "message",
            "notification_type",
            "is_read",
            "created_at",
        ]



 
# Order flow shown as a progress bar. cancelled / returned / failed are
# terminal states outside this flow and are shown on their own.
TRACK_STEPS = ["pending", "submited", "processing", "booked", "shipped", "out_for_delivery", "delivered"]
 
 
# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------
class TrackOrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.SerializerMethodField()
    variant = serializers.SerializerMethodField()
    product_image = serializers.SerializerMethodField()
 
    class Meta:
        model = OrderItem  # noqa: F821
        fields = ["id", "product_name", "variant", "product_image", "quantity", "price", "total"]
 
    def get_product_name(self, obj):
        return obj.product.name if obj.product else "Product no longer available"
 
    def get_variant(self, obj):
        return str(obj.variant) if obj.variant else None
 
    def get_product_image(self, obj):
        if not obj.product:
            return None
        images = list(obj.product.images.all())  # uses the prefetch, no extra query
        if not images:
            return None
        url = images[0].image.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url
 
 
class TrackOrderSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    payment_method_label = serializers.CharField(source="get_payment_method_display", read_only=True)
    payment_status_label = serializers.CharField(source="get_payment_status_display", read_only=True)
    items = TrackOrderItemSerializer(many=True, read_only=True)
    timeline = serializers.SerializerMethodField()
    shipping_address = serializers.SerializerMethodField()
    courier = serializers.SerializerMethodField()
 
    class Meta:
        model = Order  # noqa: F821
        fields = [
            "order_number", "tracking_number",
            "status", "status_label",
            "payment_method_label", "payment_status_label",
            "placed_at", "delivered_at",
            "subtotal", "shipping_charges", "total_amount",
            "items", "timeline", "shipping_address", "courier",
        ]
 
    def get_timeline(self, obj):
        labels = dict(Order.ORDER_STATUS)  # noqa: F821
 
        # cancelled / returned / failed: show the single terminal state
        if obj.status not in TRACK_STEPS:
            return [{"key": obj.status, "label": labels.get(obj.status, obj.status), "state": "stopped"}]
 
        current = TRACK_STEPS.index(obj.status)
        delivered = obj.status == "delivered"
        steps = []
        for i, key in enumerate(TRACK_STEPS):
            if i < current or delivered:
                state = "done"
            elif i == current:
                state = "current"
            else:
                state = "upcoming"
            steps.append({"key": key, "label": labels[key], "state": state})
        return steps
 
    def get_courier(self, obj):
        """Courier + scan history (no personal data, safe for anonymous lookups)."""
        from couriers.models import Shipment
        s = Shipment.active_for(obj)
        if not s:
            return None
        return {
            "name": s.provider.name,
            "tracking_number": s.tracking_number,
            "tracking_url": s.tracking_url,
            "status_label": s.get_status_display(),
            "courier_status": s.raw_status,
            "events": [
                {"label": e.raw_status, "note": e.description, "location": e.location,
                 "time": e.event_time}
                for e in s.events.exclude(source="manual")[:30]
            ],
        }

    # Fields everyone with the order number may see (status, timeline, courier scans, dates).
    LIMITED_FIELDS = ("order_number", "tracking_number", "status", "status_label", "placed_at", "delivered_at",
                      "timeline", "courier")

    def to_representation(self, obj):
        """access "full": the owner (signed in to the account, or the guest's own browser / verified
        phone). "limited": anyone else - status and delivery progress only, no items, prices,
        payment, name or address."""
        data = super().to_representation(obj)
        access = self.context.get("access", "limited")
        if access != "full":
            data = {k: data.get(k) for k in self.LIMITED_FIELDS}
            data["items_count"] = sum(i.quantity for i in obj.items.all())
            a = obj.shipping_address
            data["ship_city"] = getattr(a, "city", "") or ""
        data["access"] = access
        data["owner_type"] = "guest" if obj.user_id is None else "account"
        return data

    def get_shipping_address(self, obj):
        """Only the owner (full access) gets the address."""
        if self.context.get("access") != "full":
            return None
        a = obj.shipping_address
        if not a:
            return None
        return {
            "street_address": a.street_address,
            "city": a.city,
            "state": a.state,
            "country": a.country,
        }
 
 
# ---------------------------------------------------------------------------
# Throttle (order numbers are guessable-ish, so limit lookups per IP)
# ---------------------------------------------------------------------------
class TrackOrderThrottle(SimpleRateThrottle):
    scope = "track_order"
    rate = "20/min"  # set here so no DEFAULT_THROTTLE_RATES entry is needed
 
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}