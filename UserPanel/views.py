from django_ratelimit.decorators import ratelimit  # noqa: E402
from django.utils.decorators import method_decorator  # noqa: E402

from django.shortcuts import render,get_object_or_404
from django.utils import timezone
from django.db.models import Sum
from django.core.exceptions import ValidationError
from products.models import Product, Category, ProductImage,Promotion,ProductQuestion,ProductReview  # adjust import path/names if different
from products.images import url_for as optimized_url   # WebP copies of uploaded images

# All of Cart, CartItem, WishToBuy, Notification, NotificationRecipient came from the
# single models.py you sent — I'm assuming that app is called "orders". Change this
# import if your app label is different (e.g. "cart", "store", etc).
from Web.models import Cart, CartItem, WishToBuy,SupportTicket, Notification,OrderItem, NotificationRecipient
from datetime import timedelta
import json
from django.http import JsonResponse
from django.core.serializers.json import DjangoJSONEncoder
from products.models import Product, Promotion,  Wishlist 

PRODUCTS_PER_ROW_SECTION = 8

def _get_or_create_cart(request):
    """Return the active cart for the logged-in user or anonymous session (see Web/guest.py)."""
    from Web import guest
    return guest.get_cart(request, create=True)

def _cart_count(request):
    from Web import guest
    cart = guest.get_cart(request)          # never creates a cart just to show "0" in the header
    if cart is None:
        return 0
    total = CartItem.objects.filter(cart=cart, is_deleted=False,
                    product__status="active").aggregate(
        qty=Sum("quantity")
    )["qty"]
    return total or 0


def _wishlist_count(request):
    if not request.user.is_authenticated:
        return 0
    return WishToBuy.objects.filter(user=request.user, is_deleted=False).count()


def _unread_notification_count(request):
    if not request.user.is_authenticated:
        return 0
    return NotificationRecipient.objects.filter(
        user=request.user, is_read=False
    ).count()

def header_counts(request):
    """Single endpoint backing the navbar badges (cart, wishlist, notifications)."""
    return JsonResponse({
        "cart_count": _cart_count(request),
        "wishlist_count": _wishlist_count(request),
        "notification_count": _unread_notification_count(request),
    })
from django.views.decorators.http import require_GET, require_POST
from .models import TopbarItem
@require_GET
def topbar_items(request):
    """GET -> {"left": [...], "right": [...]} with only the active items, already in order."""
    data = {"left": [], "right": []}
    for i in TopbarItem.objects.filter(is_active=True):     # ordered by side, order
        data[i.side].append({
            "kind": i.kind,
            "label": i.label,
            "icon": i.icon,
            "href": i.href,
            "open_in_new_tab": i.open_in_new_tab,
            "visible_from": i.visible_from,
        })
    return JsonResponse(data)
from django.db.models import Exists, OuterRef
from products.models import Wishlist as WishlistModel
from django.utils import timezone
# views.py
import json
from datetime import timedelta
import json
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

# Uses the same helpers as ProductDetails:
#   get_active_promotion(product, now)  and  build_pricing(price, promo)


# ---------------------------------------------------------------------------
# Simple vs Grouped on the storefront
#   Simple  -> one default variant, never shown to the customer; it is attached
#              to the cart line / order automatically.
#   Grouped -> several variants; the customer picks one (colour, size...).
# Flip the flag below to hide the picker on grouped products as well - the first
# in-stock variant is then used automatically.
# ---------------------------------------------------------------------------
HIDE_VARIANT_PICKER_FOR_GROUPED = False
def active_variants(product):
    return product.variants.filter(is_active=True, is_deleted=False)

def active_options(product):
    return product.variant_options.filter(is_active=True, is_deleted=False)

def show_variant_picker(product):
    return product.is_grouped and not HIDE_VARIANT_PICKER_FOR_GROUPED


def ensure_default_variant(product):
    """A simple product always owns its default variant (created on first view if missing)."""
    if product.is_simple and not active_variants(product).exists():
        product.sync_default_variant()


def ensure_item_variant(item):
    if item.variant_id or not item.product_id:
        return
    product = item.product
    ensure_default_variant(product)
    variants = list(active_variants(product).order_by("id")[:50])
    if len(variants) == 1:
        chosen = variants[0]
    elif variants and not show_variant_picker(product):
        chosen = next((v for v in variants if (v.stock_quantity or 0) > 0), variants[0])
    else:
        return                      # grouped + picker shown: the customer must choose
    item.variant = chosen
    item.save(update_fields=["variant"])


def build_variant_data(product, promo, sku=None):
    variants = (
        active_variants(product)
        .select_related("image")
        .prefetch_related("images")
        .order_by("id")
    )
    data = []
    selected = None
    for v in variants:
        img_obj = v.image or next(iter(v.images.all()), None)
        # the 1600px WebP copy the main image uses (the original until the copies exist)
        img_url = optimized_url(img_obj.image, 1600) if img_obj and img_obj.image else None

        vp = build_pricing(v.price, promo)
        entry = {
            "id": v.id,
            "sku": v.sku,
            "name": v.name,
            "price": float(vp["price"]),
            "final_price": float(vp["final"]),
            "was_price": float(vp["was"]) if vp["was"] else None,
            "percent_off": float(vp["percent_off"]),
            "stock": v.stock_quantity,
            "image": img_url,
        }
        data.append(entry)
        if sku and v.sku == sku:
            selected = entry
    return data, selected


from django.db.models import Prefetch

def product_quick_view(request, product_id):
    now = timezone.now()

    product = get_object_or_404(
        Product.objects
        .select_related("size_chart")
        .prefetch_related(
            "images",
            Prefetch(
                "variant_options",
                queryset=ProductVariantOption.objects.filter(is_deleted=False)
                                                     .order_by("option_name", "id"),
                to_attr="active_option_list",
            ),
        ),
        id=product_id,
        is_deleted=False,
    )

    ensure_default_variant(product)
    promo = get_active_promotion(product, now)
    pricing = build_pricing(product.price, promo)

    variant_data, _ = build_variant_data(product, promo)
    picker = show_variant_picker(product)

    available_stock = (product.stock_quantity or 0) or sum(max(v["stock"] or 0, 0) for v in variant_data)
    in_stock = available_stock > 0

    return render(request, "home/partials/product_quick_view.html", {
        "product": product,
        "in_stock": in_stock,
        "available_stock": available_stock,
        "pricing": pricing,
        "images": product.images.all(),
        "options": product.active_option_list if picker else [],
        "show_variant_picker": picker,
        "variants_json": json.dumps(variant_data, cls=DjangoJSONEncoder),
        "estimated_date": now + timedelta(days=product.handling_time),
    })
from products.models import Picture
# def home(request):

#     current_date = timezone.now()

#     # =========================================================
#     # WISHLIST CHECK
#     # =========================================================

#     if request.user.is_authenticated:

#         wishlist_exists = WishlistModel.objects.filter(
#             user=request.user,
#             product=OuterRef("pk")
#         )

#     else:

#         # Empty queryset for guest users
#         wishlist_exists = WishlistModel.objects.none()


#     # =========================================================
#     # FEATURED PRODUCTS
#     # =========================================================

#     featured_products = (
#         Product.objects
#         .filter(status="active")
#         .annotate(
#             is_wishlisted=Exists(wishlist_exists)
#         )
#         .prefetch_related(
#             "images",
#             "variants",
#             "category",
#             "promotions"
#         )
#     )


#     # =========================================================
#     # ACTIVE PROMOTIONS
#     # =========================================================

#     promotions = (
#         Promotion.objects
#         .filter(
#             start_date__lte=current_date,
#             end_date__gte=current_date,
#             is_active=True
#         )
#         .prefetch_related("products")
#     )


#     # =========================================================
#     # APPLY PROMOTION INFORMATION
#     # =========================================================

#     for product in featured_products:

#         product.final_price = product.price
#         product.has_discount = False
#         product.discount_percent = 0
#         product.promotion = None

#         promo = (
#             product.promotions
#             .filter(
#                 start_date__lte=current_date,
#                 end_date__gte=current_date,
#                 is_active=True
#             )
#             .first()
#         )

#         if promo:

#             product.promotion = promo

#             product.final_price = promo.get_discounted_price(
#                 product.price
#             )

#             product.has_discount = (
#                 product.final_price != product.price
#             )

#             if promo.discount_type == "percentage":

#                 product.discount_percent = int(
#                     promo.discount_value
#                 )


#     # =========================================================
#     # ACTIVE PRODUCTS
#     # =========================================================

#     active_products = (
#         Product.objects
#         .filter(is_active=True)
#         .annotate(
#             is_wishlisted=Exists(wishlist_exists)
#         )
#     )


#     # =========================================================
#     # BEST SELLERS
#     # =========================================================

#     best_sellers = (
#         active_products
#         .order_by("-sold")
#         [:PRODUCTS_PER_ROW_SECTION]
#     )


#     # =========================================================
#     # NEW ARRIVALS
#     # =========================================================

#     new_arrivals = (
#         active_products
#         .order_by("-created_at")
#         [:PRODUCTS_PER_ROW_SECTION]
#     )


#     # =========================================================
#     # CATEGORIES
#     # =========================================================

#     categories = Category.objects.filter(
#         parent__isnull=True
#     )


#     # =========================================================
#     # CONTEXT
#     # =========================================================
#     hero_slides = list(
#         Picture.objects
#         .filter(picture_type="slider", is_active=True)
#         .order_by("sort_order", "-created_at")[:8]
#     )
#     context = {
#         "hero_slides": hero_slides,
#         "featured_products": featured_products,
#         "best_sellers": best_sellers,
#         "new_arrivals": new_arrivals,
#         "categories": categories,
#         "cart_count": _cart_count(request),
#         "wishlist_count": _wishlist_count(request),
#         "notification_count": _unread_notification_count(request),
#         "recent_notifications": (
#             NotificationRecipient.objects
#             .filter(user=request.user)
#             .select_related("notification")
#             .order_by("-notification__created_at")[:3]
#             if request.user.is_authenticated
#             else []
#         ),
#         "sale_ends_at": (
#             timezone.now() +
#             timezone.timedelta(hours=6)
#         ),
#     }


#     # =========================================================
#     # RETURN RESPONSE
#     # =========================================================

#     return render(
#         request,
#         "home/index.html",
#         context
#     )
from datetime import timedelta

from django.core.paginator import Paginator
from django.db.models import (
    BooleanField, Count, Exists, Max, Min, OuterRef, Prefetch, Q, Value,
)
from django.shortcuts import render
from django.utils import timezone

# Keep your existing imports for: Product, Category, Brand, Tag, Promotion,
# WishlistModel, Picture, NotificationRecipient, ProductVariantOption,
# SORT_OPTIONS, SORT_FIELD_MAP, PAGE_SIZE, PRODUCTS_PER_ROW_SECTION,
# _to_decimal, _build_option_facets, _cart_count, _wishlist_count,
# _unread_notification_count


# =========================================================
# SHARED PRICING / PROMOTION HELPERS
# (move to utils/pricing.py if you prefer)
# =========================================================

def active_promo_prefetch(now=None):
    """Prefetch only currently-active promotions into product.active_promos."""
    now = now or timezone.now()
    return Prefetch(
        "promotions",
        queryset=Promotion.objects.filter(
            is_active=True,
            start_date__lte=now,
            end_date__gte=now,
        ).order_by("pk"),
        to_attr="active_promos",
    )


def apply_promotion_info(products):
    """Attach promotion / final_price / has_discount / discount_percent
    to every product. Requires active_promo_prefetch() on the queryset."""
    for product in products:
        promo = product.active_promos[0] if product.active_promos else None

        product.promotion = promo
        product.final_price = product.price
        product.has_discount = False
        product.discount_percent = 0

        if promo:
            product.final_price = promo.get_discounted_price(product.price)
            product.has_discount = product.final_price != product.price
            if promo.discount_type == "percentage":
                product.discount_percent = int(promo.discount_value)
    return products


def wishlist_subquery(user):
    if user.is_authenticated:
        return WishlistModel.objects.filter(user=user, product=OuterRef("pk"))
    return WishlistModel.objects.none()


# =========================================================
# SEARCH
# =========================================================

def _ids_from(model, values):
    """?category= / ?brand= values may be slugs (current links) or ids (old links)."""
    ids = {int(v) for v in values if str(v).isdigit()}
    slugs = [v for v in values if not str(v).isdigit()]
    if slugs:
        ids |= set(model.objects.filter(slug__in=slugs).values_list("pk", flat=True))
    return ids


def _with_children(category_ids):
    """A category page also shows the products of its sub-categories."""
    ids, frontier = set(category_ids), set(category_ids)
    while frontier:
        frontier = set(Category.objects.filter(parent_id__in=frontier, is_active=True, is_deleted=False)
                       .values_list("pk", flat=True)) - ids
        ids |= frontier
    return ids


NEW_ARRIVAL_DAYS = 30


def search_products(request, category_slug=None, brand_slug=None):
    now = timezone.now()

    q = request.GET.get("q", "").strip()
    min_price_raw = request.GET.get("min_price", "").strip()
    max_price_raw = request.GET.get("max_price", "").strip()
    category_values = [c for c in request.GET.getlist("category") if c]
    brand_values = [b for b in request.GET.getlist("brand") if b]
    tag_slugs = [t for t in request.GET.getlist("tag") if t]
    deals_only = request.GET.get("deals") == "1"          # "Find Best Deal"
    new_only = request.GET.get("new") == "1"              # "New Arrivals"

    # One category picked (menu, home page, filter sidebar, old ?category=3 links) -> its clean
    # address /category/<slug>/, keeping the other filters. Only keyword searches stay on /search-products/.
    if category_slug is None and brand_slug is None and len(category_values) == 1 and not q:
        value = str(category_values[0])
        target = Category.objects.filter(**({"pk": int(value)} if value.isdigit() else {"slug": value}),
                                         is_active=True, is_deleted=False).first()
        if target and target.slug:
            from django.shortcuts import redirect
            rest = request.GET.copy()
            rest.pop("category", None)
            url = target.get_absolute_url() + (f"?{rest.urlencode()}" if rest else "")
            return redirect(url, permanent=set(rest.keys()) <= {"page"})

    page_category = page_brand = None
    subcategories = []
    if category_slug is not None:
        page_category = get_object_or_404(Category, slug=category_slug, is_active=True, is_deleted=False)
        category_values.append(page_category.slug)
        # crawlable links to the sub-categories (no orphan category pages)
        subcategories = list(page_category.children.filter(is_active=True, is_deleted=False).order_by("name")[:30])
    if brand_slug is not None:
        page_brand = get_object_or_404(Brand, slug=brand_slug, is_active=True, is_deleted=False)
        brand_values.append(page_brand.slug)
    chosen_categories = _ids_from(Category, category_values)
    chosen_brands = _ids_from(Brand, brand_values)
    category_ids = sorted(_with_children(chosen_categories))
    brand_ids = sorted(chosen_brands)
    selected_category_slugs = list(Category.objects.filter(pk__in=chosen_categories).values_list("slug", flat=True))
    selected_brand_slugs = list(Brand.objects.filter(pk__in=chosen_brands).values_list("slug", flat=True))

    sort = request.GET.get("sort", "newest" if new_only else "relevance")
    if sort not in SORT_OPTIONS and sort != "relevance":
        sort = "relevance"

    min_price = _to_decimal(min_price_raw)
    max_price = _to_decimal(max_price_raw)

    # Dynamic variant-option filters, e.g. ?opt_Color=Red&opt_Color=Blue&opt_Size=XL
    selected_options = {}
    for key in request.GET:
        if key.startswith("opt_"):
            option_name = key[4:]
            values = [v for v in request.GET.getlist(key) if v]
            if values:
                selected_options[option_name] = values

    def apply_common_filters(base_qs):
        """Keyword + price + category + brand + tag filters (everything except
        the dynamic option filters, used both for the final result set and
        as the base for facet counts)."""
        qs = base_qs
        if q:
            qs = qs.filter(
                Q(name__icontains=q)
                | Q(description__icontains=q)
                | Q(brief_description__icontains=q)
                | Q(sku__icontains=q)
                | Q(meta_title__icontains=q)
                | Q(focus_keywords__icontains=q)
                | Q(tags__name__icontains=q)
                | Q(variants__name__icontains=q)
                | Q(variants__sku__icontains=q)
                | Q(variant_options__option__icontains=q)
                | Q(variant_options__option_name__icontains=q)
            )
        if category_ids:
            qs = qs.filter(category__id__in=category_ids)
        if brand_ids:
            qs = qs.filter(brand__id__in=brand_ids)
        if tag_slugs:
            qs = qs.filter(tags__slug__in=tag_slugs)
        if deals_only:
            # running promotion, or a discount set on the product itself
            qs = qs.filter(
                Q(promotions__start_date__lte=now, promotions__end_date__gte=now)
                | Q(discount_percentage__gt=0)
                | Q(compare_at_price__gt=F("price"))
            )
        if new_only:
            qs = qs.filter(Q(mark_as_new=True) | Q(created_at__gte=now - timedelta(days=NEW_ARRIVAL_DAYS)))
        if min_price is not None:
            qs = qs.filter(price__gte=min_price)
        if max_price is not None:
            qs = qs.filter(price__lte=max_price)
        return qs.distinct()

    base_qs = Product.objects.filter(status__in=["active", "featured"], is_deleted=False)
    facet_base_qs = apply_common_filters(base_qs)

    # ----- Facets are computed from facet_base_qs (pre option-filter), so
    # ----- checking one option value doesn't make the others disappear.
    category_facets = (
        Category.objects.filter(products__in=facet_base_qs, is_active=True, is_deleted=False)
        .annotate(count=Count("products", filter=Q(products__in=facet_base_qs), distinct=True))
        .filter(count__gt=0)
        .order_by("name")
    )
    brand_facets = (
        Brand.objects.filter(product__in=facet_base_qs, is_active=True, is_deleted=False)
        .annotate(count=Count("product", filter=Q(product__in=facet_base_qs), distinct=True))
        .filter(count__gt=0)
        .order_by("name")
    )
    tag_facets = (
        Tag.objects.filter(product__in=facet_base_qs, is_active=True)
        .annotate(count=Count("product", filter=Q(product__in=facet_base_qs), distinct=True))
        .filter(count__gt=0)
        .order_by("name")
    )
    option_facets = _build_option_facets(facet_base_qs)
    for option_name, entries in option_facets.items():
        selected_values = set(selected_options.get(option_name, []))
        for entry in entries:
            entry["selected"] = entry["value"] in selected_values

    # ----- Apply the dynamic option filters on top to get the actual result set -----
    qs = facet_base_qs
    for option_name, values in selected_options.items():
        value_q = Q()
        for v in values:
            value_q |= Q(option__icontains=v)
        matching_product_ids = list(
            ProductVariantOption.objects
            .filter(product__in=qs, option_name=option_name)
            .filter(value_q)
            .values_list("product_id", flat=True)
        )
        qs = qs.filter(id__in=matching_product_ids)

    # Wishlist flag (same as home)
    if request.user.is_authenticated:
        qs = qs.annotate(is_wishlisted=Exists(wishlist_subquery(request.user)))
    else:
        qs = qs.annotate(is_wishlisted=Value(False, output_field=BooleanField()))

    qs = (
        qs.select_related("brand")
        .prefetch_related(
            "images",
            "tags",
            Prefetch("category", queryset=Category.objects.filter(is_active=True, is_deleted=False)),
            active_promo_prefetch(now),
        )
    )
    qs = with_review_stats(qs)      # <-- new

    if sort in SORT_FIELD_MAP:
        qs = qs.order_by(SORT_FIELD_MAP[sort])
    else:
        qs = qs.order_by("-mark_as_new", "-sold", "name")
    price_bounds = Product.objects.filter(status__in=["active", "featured"], is_deleted=False).aggregate(
        min_price=Min("price"), max_price=Max("price")
    )

    paginator = Paginator(qs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    # Same promo pricing as home, applied to the current page only
    apply_promotion_info(page_obj.object_list)

    # Preserve every current filter except "page" for pagination links
    querydict = request.GET.copy()
    querydict.pop("page", None)

    return render(request, "home/SearchResults.html", {
        "products": page_obj,
        "query": q,
        "sort": sort,
        "sort_options": SORT_OPTIONS,
        "min_price": min_price_raw,
        "max_price": max_price_raw,
        "price_bounds": price_bounds,
        "category_facets": category_facets,
        "brand_facets": brand_facets,
        "tag_facets": tag_facets,
        "option_facets": option_facets,
        "selected_category_ids": [str(i) for i in category_ids],
        "selected_brand_ids": [str(i) for i in brand_ids],
        "selected_category_slugs": selected_category_slugs,
        "selected_brand_slugs": selected_brand_slugs,
        "page_category": page_category,
        "subcategories": subcategories,
        "page_brand": page_brand,
        "deals_only": deals_only,
        "new_only": new_only,
        "selected_tag_slugs": tag_slugs,
        "selected_options": selected_options,
        "base_querystring": querydict.urlencode(),
        "result_count": paginator.count,
        "cart_count": _cart_count(request),
        "wishlist_count": _wishlist_count(request),
    })


# =========================================================
# HOME
# =========================================================

def home(request):
    current_date = timezone.now()
    wishlist_exists = wishlist_subquery(request.user)
    promo_prefetch = active_promo_prefetch(current_date)

    # ----- Featured products (promo pricing applied) -----
    featured_products = with_review_stats(
        Product.objects
        .filter(status="active", is_deleted=False)
        .annotate(is_wishlisted=Exists(wishlist_exists))
        .prefetch_related("images", "variants", Prefetch("category", queryset=Category.objects.filter(is_active=True, is_deleted=False)), promo_prefetch)
    )
    apply_promotion_info(featured_products)

    active_products = with_review_stats(
        Product.objects
        .filter(is_active=True, is_deleted=False, status__in=["active", "featured"])
        .annotate(is_wishlisted=Exists(wishlist_exists))
        .prefetch_related("images", Prefetch("category", queryset=Category.objects.filter(is_active=True, is_deleted=False)), active_promo_prefetch(current_date))
    )

    best_sellers = apply_promotion_info(
        active_products.order_by("-sold")[:PRODUCTS_PER_ROW_SECTION]
    )
    new_arrivals = apply_promotion_info(
        active_products.order_by("-created_at")[:PRODUCTS_PER_ROW_SECTION]
    )

    # ----- Categories / hero slides -----
    categories = Category.objects.filter(parent__isnull=True, is_active=True, is_deleted=False).order_by("name")

    hero_slides = list(
        Picture.objects
        .filter(picture_type="slider", is_active=True)
        .order_by("sort_order", "-created_at")[:8]
    )

    context = {
        "hero_slides": hero_slides,
        "featured_products": featured_products,
        "best_sellers": best_sellers,
        "new_arrivals": new_arrivals,
        "categories": categories,
        "cart_count": _cart_count(request),
        "wishlist_count": _wishlist_count(request),
        "notification_count": _unread_notification_count(request),
        "recent_notifications": (
            NotificationRecipient.objects
            .filter(user=request.user)
            .select_related("notification")
            .order_by("-notification__created_at")[:3]
            if request.user.is_authenticated
            else []
        ),
        "sale_ends_at": current_date + timedelta(hours=6),
    }

    return render(request, "home/index.html", context)
from django.db.models import Avg, Count, Q

def with_review_stats(qs):
    """Annotate products with the number of reviews and their average rating."""
    valid = Q(reviews__is_active=True, reviews__is_deleted=False)
    return qs.annotate(
        review_count=Count("reviews", filter=valid, distinct=True),
        review_avg=Avg("reviews__rating", filter=valid),
    )
# views.py
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST
import json

@login_required
@require_POST
@ratelimit(key="user", rate="10/h", block=True)
def submit_review(request):
    from adminpanel import spam
    spam_error = spam.check(request, "review")
    if spam_error:
        return JsonResponse({"success": False, "message": spam_error}, status=400)
    try:
        data = json.loads(request.body)
        product_id = data.get("product_id")
        rating = int(data.get("rating", 0))
        comment = (data.get("comment") or "").strip()
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"success": False, "message": "Invalid request."}, status=400)

    if rating < 1 or rating > 5:
        return JsonResponse({"success": False, "field": "rating", "message": "Rating must be between 1 and 5."},
                            status=400)
    from django.core.exceptions import ValidationError as _VE

    from adminpanel import validation
    try:
        comment = validation.text(comment, "Review", min_len=10, max_len=2000, max_links=1)
    except _VE as exc:
        return JsonResponse({"success": False, "field": "comment", "message": exc.messages[0]}, status=400)

    if not str(product_id or "").isdigit():
        return JsonResponse({"success": False, "message": "Invalid request."}, status=400)
    product = get_object_or_404(Product, id=int(product_id), is_deleted=False)

    # Must have received a delivered order containing this product — same rule
    # as `can_review` in the PDP view, so it can't be bypassed via direct POST.
    has_purchased = OrderItem.objects.filter(
        order__user=request.user,
        order__status="delivered",
        product=product,
    ).exists()
    if not has_purchased:
        return JsonResponse(
            {"success": False, "message": "You can review this item after it's delivered to you."},
            status=403,
        )

    if ProductReview.objects.filter(product=product, user=request.user).exists():
        return JsonResponse(
            {"success": False, "message": "You've already reviewed this product."},
            status=409,
        )

    ProductReview.objects.create(
        product=product,
        user=request.user,
        rating=rating,
        comment=comment,
    )

    return JsonResponse({"success": True, "message": "Review submitted — thank you!"})
# # views.py
@login_required
@require_POST
@ratelimit(key="user", rate="10/h", block=True)
def submit_question(request):
    from adminpanel import spam
    spam_error = spam.check(request, "question")
    if spam_error:
        return JsonResponse({"success": False, "message": spam_error}, status=400)
    try:
        data = json.loads(request.body)
        product_id = data.get("product_id")
        question = (data.get("question") or "").strip()
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"success": False, "message": "Invalid request."}, status=400)

    from django.core.exceptions import ValidationError as _VE

    from adminpanel import validation
    try:
        question = validation.text(question, "Question", min_len=5, max_len=1000, max_links=1)
    except _VE as exc:
        return JsonResponse({"success": False, "field": "question", "message": exc.messages[0]}, status=400)

    if not str(product_id or "").isdigit():
        return JsonResponse({"success": False, "message": "Invalid request."}, status=400)
    product = get_object_or_404(Product, id=int(product_id), is_deleted=False)

    ProductQuestion.objects.create(
        product=product,
        user=request.user,
        question=question,
    )

    return JsonResponse({
        "success": True,
        "message": "Question submitted — we'll answer it soon.",
    })
# def ProductDetails(request, slug, sku=None):
#     """
#     URLs:
#       /product/<slug>/           -> plain product page, no variant preselected
#       /product/<slug>/<sku>/     -> product page with that variant preselected
#     """
#     product = get_object_or_404(
#         Product.objects.prefetch_related("images", "variants", "variant_options"),
#         slug=slug,
#     )
 
#     max_handling_days = product.handling_time
#     estimated_date = timezone.now() + timedelta(days=max_handling_days)
#     now = timezone.now()
 
#     # Product promotions
#     promotions = Promotion.objects.filter(products=product, start_date__lte=now, end_date__gte=now)
#     if promotions.exists():
#         promo = promotions.first()
#         product.final_price = promo.get_discounted_price(product.price)
#         promo.discounted_price = promo.get_discounted_price(product.price)
#         promo.off_price = promo.get_off_price(product.price)
#     else:
#         product.final_price = product.price
#         product.off_price = product.old_price - product.final_price
 
#     # Related products
#     related_products = (
#         Product.objects.filter(category__in=product.category.all(), brand=product.brand)
#         .exclude(id=product.id)
#         .prefetch_related("images", "promotions")[:5]
#     )
 
#     for prd in related_products:
#         promo = prd.promotions.filter(start_date__lte=now, end_date__gte=now).first()
#         if promo:
#             prd.final_price = promo.get_discounted_price(prd.price)
#             prd.discounted_price = promo.get_discounted_price(prd.price)
#             prd.off_price = promo.get_off_price(prd.price)
#         else:
#             prd.final_price = prd.price
#             prd.discounted_price = prd.price
#             prd.off_price = prd.old_price - prd.final_price
 
#     questions_qs = product.questions.filter(is_deleted=False).select_related("user", "answered_by")

#     if request.user.is_authenticated:
#         Questions = questions_qs.filter(
#             Q(answer__isnull=False) | Q(user=request.user)
#         ).order_by("-created_at")
#     else:
#         Questions = questions_qs.filter(answer__isnull=False).order_by("-created_at")

#     Reviews = product.reviews.filter(
#         is_active=True,
#         is_deleted=False,
#         product=product,
#     ).select_related("user").order_by("-created_at")
 
#     variants = product.variants.select_related("image")
#     variant_data = []
#     selected_variant = None
 
#     for v in variants:
#         variant_promotions = Promotion.objects.filter(products=product, start_date__lte=now, end_date__gte=now)
 
#         if variant_promotions.exists():
#             promo = variant_promotions.first()
#             final_price = promo.get_discounted_price(v.price)
#             off_price = promo.get_off_price(v.price)
#         else:
#             final_price = v.price
#             off_price = product.old_price - final_price
 
#         entry = {
#             "id": v.id,
#             "sku": v.sku,  # used to build /product/<slug>/<sku>/ links and to preselect on load
#             "name": v.name,
#             "price": float(v.price),
#             "final_price": float(final_price),
#             "off_price": float(off_price),
#             "stock": v.stock_quantity,
#         }
#         variant_data.append(entry)
 
#         if sku and v.sku == sku:
#             selected_variant = entry
 
#     variants_json = json.dumps(variant_data, cls=DjangoJSONEncoder)
 
#     can_review = False

#     if request.user.is_authenticated:
#         can_review = OrderItem.objects.filter(
#             order__user=request.user,
#             order__status="delivered",
#             product=product,
#         ).exists()
 
#     wishlist_ids = []
#     if request.user.is_authenticated:
#         wishlist_ids = WishToBuy.objects.filter(
#             user=request.user,
#         ).values_list("product_id", flat=True)
 
#     context = {
#         "product": product,
#         "promotions": promotions,
#         "images": product.images.all(),
#         "variants": variants,
#         "variants_json": variants_json,
#         "options": product.variant_options.all(),
#         "related_products": related_products,
#         "Reviews": Reviews,
#         "Questions": Questions,
#         "can_review": can_review,
#         "estimated_date": estimated_date,
#         "user_wishlist_ids": wishlist_ids,
#         "show_message_box": True,
#         "selected_variant": selected_variant,  # None if no sku in URL or sku didn't match any variant
#     }
 
#     return render(request, "home/product_details.html", context)

import json
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

# Keep your existing model imports (Product, Promotion, OrderItem, WishToBuy, ...)

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")
 
# Shipping in the cart never exceeds this amount (RS).
# Shipping cap / free-shipping threshold now live in Admin > Store settings (adminpanel/shipping.py).

def get_active_promotion(product, now):
    """One query per product. Newest running promotion wins."""
    return (
        Promotion.objects
        .filter(products=product, start_date__lte=now, end_date__gte=now)
        .order_by("-start_date")
        .first()
    )
def promo_for_qty(promo, qty):
    """Return the promotion only if `qty` reaches its minimum quantity, else None."""
    if promo and int(qty) >= promo_min_qty(promo):
        return promo
    return None
def item_shipping(product):
    if product.free_shipping:
        return ZERO
    return (product.shipping_charges or ZERO) + (product.additional_shipping_charges or ZERO)
 
 
def cap_shipping(raw_total):
    """Cart shipping = sum of the lines, capped at Store settings > max shipping charge."""
    from adminpanel import shipping as shipping_rules
    return shipping_rules.cap(raw_total)
def promo_min_qty(promo):
    """
    Minimum quantity the customer must buy for the promotion to apply.
    Read from Promotion.compare_at  (0 or 1 = applies at any quantity).
    """
    return int(promo.compare_at or 0) if promo else 0
 
 
def build_pricing(price, promo):
    """
    Single source of truth for every price shown on the page
    (product, each variant, each related product).

    Returns:
      price        original / list price
      final        price after the promotion (== price when no discount)
      was          original price to strike through, or None when no discount
      off          amount saved
      percent_off  0 when no discount. For a percentage promotion this is
                   exactly promo.discount_value; for a fixed promotion it is
                   the computed, rounded percentage.
    """
    price = Decimal(price)
    final = price
    percent_off = Decimal("0")

    if promo and promo.discount_value:
        if promo.discount_type == "percentage":
            final = price - (price * promo.discount_value / Decimal("100"))
            percent_off = promo.discount_value
        elif promo.discount_type == "fixed":
            # discount_value = flat amount off. (The old code returned
            # promo.discounted_price, which is one number for the whole
            # promotion and can't work when variants have different prices.)
            final = price - promo.discount_value

    final = max(final, ZERO).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    has_discount = final < price

    if not has_discount:
        percent_off = Decimal("0")
    elif not percent_off and price > 0:
        percent_off = ((price - final) / price * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    return {
        "price": price,
        "final": final,
        "was": price if has_discount else None,
        "off": (price - final) if has_discount else ZERO,
        "percent_off": percent_off,
    }


def active_promos_prefetch(now=None):
    """
    For querysets of CartItem: prefetches each product's running promotions in ONE query
    into `product.active_promos` (newest first).
 
        CartItem.objects.select_related("product", "variant").prefetch_related(active_promos_prefetch())
    """
    now = now or timezone.now()
    return Prefetch(
        "product__promotions",
        queryset=Promotion.objects.filter(start_date__lte=now, end_date__gte=now).order_by("-start_date"),
        to_attr="active_promos",
    )
def price_cart_item(item, qty):
    product = item.product
    variant = item.variant
 
    # Real price = the variant's price (falls back to the product price)
    unit = variant.price if variant else product.price
 
    active = getattr(product, "active_promos", None)
    if active is None:
        promo = get_active_promotion(product, timezone.now())
    else:
        promo = active[0] if active else None
 
    full = build_pricing(unit, promo)                          # promotion at full effect
    applied = build_pricing(unit, promo_for_qty(promo, qty))   # what applies at THIS quantity
 
    return {
        "promo": promo,
        "full": full,
        "applied": applied,
        "qty": qty,
        "line_original": unit * qty,               # list price x qty
        "line_saved": applied["off"] * qty,        # promotion saving
        "line_final": applied["final"] * qty,      # what the customer pays for the goods
        "shipping": item_shipping(product),        # 0 when the product ships free
        # weight added to the parcel (0 = free item / no weight); see adminpanel/shipping.py
        "weight_grams": _shipping_line_grams(product, variant, qty),
    }
 
 
def _shipping_line_grams(product, variant, qty):
    from adminpanel import shipping as shipping_rules
    return shipping_rules.line_weight_grams(product, variant, qty)


def summarize_lines(lines, destination=None):
    """Totals for a list of price_cart_item() results: weight-based tariff for the
    destination zone, flat charges, cap + free-shipping threshold (adminpanel/shipping.py)."""
    from adminpanel import shipping as shipping_rules
    return shipping_rules.summarize(lines, destination)
# def ProductDetails(request, slug, sku=None):
#     """
#     URLs:
#       /product/<slug>/           -> plain product page, no variant preselected
#       /product/<slug>/<sku>/     -> product page with that variant preselected
#     """
#     now = timezone.now()

#     # Active promotions, prefetched once for the related-products loop below
#     active_promos_qs = (
#         Promotion.objects
#         .filter(start_date__lte=now, end_date__gte=now)
#         .order_by("-start_date")
#     )

#     product = get_object_or_404(
#         Product.objects.prefetch_related("images",   Prefetch(
#             "variants",
#             queryset=ProductVariant.objects.filter(is_active=True),
#         ), "variant_options",'size_chart'),
#         slug=slug,
#     )

#     estimated_date = now + timedelta(days=product.handling_time)

#     ensure_default_variant(product)    # simple product: its default variant always exists

#     # ---- Product-level pricing ----
#     promo = get_active_promotion(product, now)
#     pricing = build_pricing(product.price, promo)

#     # ---- Related products (no per-item promotion queries) ----
#     related_products = list(
#         Product.objects
#         .filter(category__in=product.category.all(), brand=product.brand,is_active=True,status="active")
#         .exclude(id=product.id)
#         .distinct()
#         .prefetch_related(
#             "images",
#             Prefetch("promotions", queryset=active_promos_qs, to_attr="active_promos"),
#         )[:5]
#     )
#     for prd in related_products:
#         prd_promo = prd.active_promos[0] if prd.active_promos else None
#         prd.pricing = build_pricing(prd.price, prd_promo)

#     # ---- Q&A ----
#     questions_qs = product.questions.filter(is_deleted=False).select_related("user", "answered_by")
#     if request.user.is_authenticated:
#         Questions = questions_qs.filter(
#             Q(answer__isnull=False) | Q(user=request.user)
#         ).order_by("-created_at")
#     else:
#         Questions = questions_qs.filter(answer__isnull=False).order_by("-created_at")

#     Reviews = product.reviews.filter(
#         is_active=True,
#         is_deleted=False,
#     ).select_related("user").order_by("-created_at")

#     # ---- Variants: real price + discounted price per variant ----
#     variants = product.variants.filter(is_active=True).select_related("image")
#     variant_data = []
#     selected_variant = None

#     for v in variants:
#         vp = build_pricing(v.price, promo)  # same promo, computed once above
#         entry = {
#             "id": v.id,
#             "sku": v.sku,
#             "name": v.name,
#             "price": float(vp["price"]),
#             "final_price": float(vp["final"]),
#             "was_price": float(vp["was"]) if vp["was"] else None,
#             "percent_off": float(vp["percent_off"]),
#             "stock": v.stock_quantity,
#         }
#         variant_data.append(entry)

#         if sku and v.sku == sku:
#             selected_variant = entry

#     variants_json = json.dumps(variant_data, cls=DjangoJSONEncoder)

#     can_review = False
#     if request.user.is_authenticated:
#         can_review = OrderItem.objects.filter(
#             order__user=request.user,
#             order__status="delivered",
#             product=product,
#         ).exists()

#     wishlist_ids = []
#     if request.user.is_authenticated:
#         wishlist_ids = WishToBuy.objects.filter(
#             user=request.user,
#         ).values_list("product_id", flat=True)
    
#     context = {
#         "product": product,
#         "promo": promo,
#         "pricing": pricing,  # template uses pricing.final / .was / .percent_off
#         "images": product.images.all(),
#         "variants": variants,
        
#         "variants_json": variants_json,
#         # "options": product.variant_options.all(),
#         "options": product.variant_options.order_by("option_name", "id") if show_variant_picker(product) else product.variant_options.none(),
#         "show_variant_picker": show_variant_picker(product),
#         "related_products": related_products,
#         "Reviews": Reviews,
#         "Questions": Questions,
#         "can_review": can_review,
#         "estimated_date": estimated_date,
#         "user_wishlist_ids": wishlist_ids,
#         "show_message_box": True,
#         "selected_variant": selected_variant,
#     }

#     return render(request, "home/product_details.html", context)
# Uses active_promo_prefetch() and apply_promotion_info() from views_updated.py
# (or wherever you moved them, e.g. utils/pricing.py). Keep your other imports.

def ProductDetails(request, slug, sku=None):
    """
    URLs:
      /product/<slug>/           -> plain product page, no variant preselected
      /product/<slug>/<sku>/     -> product page with that variant preselected
    """
    now = timezone.now()

    product = get_object_or_404(
        Product.objects.prefetch_related(
            Prefetch(
                "images",
                queryset=ProductImage.objects.filter(is_deleted=False),   # drop if ProductImage has no is_deleted
            ),
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.filter(is_active=True, is_deleted=False)
                                            .select_related("image")
                                            .order_by("id"),
            ),
            Prefetch(
                "variant_options",
                queryset=ProductVariantOption.objects.filter(is_active=True, is_deleted=False).order_by("id"),
            ),
            "size_chart",
        ),
        slug=slug,
        is_deleted=False,   # also skip soft-deleted products
    )

    estimated_date = now + timedelta(days=product.handling_time)

    ensure_default_variant(product)    # simple product: its default variant always exists

    # ---- Product-level pricing ----
    promo = get_active_promotion(product, now)
    pricing = build_pricing(product.price, promo)

    # ---- Wishlist ids (evaluated once, reused for related products) ----
    wishlist_ids = []
    if request.user.is_authenticated:
        wishlist_ids = list(
            WishToBuy.objects
            .filter(user=request.user)
            .values_list("product_id", flat=True)
        )
    wishlist_id_set = set(wishlist_ids)

    # ---- Related products: same category, same brand first, then the rest of the category ----
    # (every product links to up to 8 others, so no product page is an orphan)
    from storefront.seo import primary_category
    main_category = primary_category(product)
    live_cats = product.category.filter(is_active=True, is_deleted=False)
    related_base = (Product.objects.filter(category__in=live_cats, is_active=True, is_deleted=False, status="active")
                    .exclude(id=product.id).distinct())
    related_ids = list(related_base.filter(brand=product.brand).order_by("-sold", "-id")
                       .values_list("id", flat=True)[:8]) if product.brand_id else []
    if len(related_ids) < 8:
        related_ids += list(related_base.exclude(id__in=related_ids).order_by("-sold", "-id")
                            .values_list("id", flat=True)[:8 - len(related_ids)])
    order = {pk: i for i, pk in enumerate(related_ids)}
    related_products = sorted(with_review_stats(
        Product.objects.filter(id__in=related_ids)
        .prefetch_related("images", active_promo_prefetch(now))
    ), key=lambda p: order[p.id])
    apply_promotion_info(related_products)   # sets promotion / final_price / has_discount / discount_percent
    for prd in related_products:
        prd.pricing = build_pricing(prd.price, prd.promotion)   # keeps existing templates working
        prd.is_wishlisted = prd.id in wishlist_id_set

    # ---- Q&A ----
    questions_qs = product.questions.filter(is_deleted=False).select_related("user", "answered_by")
    if request.user.is_authenticated:
        Questions = questions_qs.filter(
            Q(answer__isnull=False) | Q(user=request.user)
        ).order_by("-created_at")
    else:
        Questions = questions_qs.filter(answer__isnull=False).order_by("-created_at")

    Reviews = product.reviews.filter(
        is_active=True,
        is_deleted=False,
    ).select_related("user").order_by("-created_at")

    # ---- Variants: real price + discounted price per variant ----
    variants = (
        product.variants.filter(is_active=True, is_deleted=False)
        .select_related("image")
        .prefetch_related("images")
    )
    variant_data = []
    selected_variant = None

    for v in variants:
        vp = build_pricing(v.price, promo)

        # Variant image: the dedicated FK first, then the first image in its gallery
        img_obj = v.image or next(iter(v.images.all()), None)
        # the 1600px WebP copy the main image uses (the original until the copies exist)
        img_url = optimized_url(img_obj.image, 1600) if img_obj and img_obj.image else None

        entry = {
            "id": v.id,
            "sku": v.sku,
            "name": v.name,
            "price": float(vp["price"]),
            "final_price": float(vp["final"]),
            "was_price": float(vp["was"]) if vp["was"] else None,
            "percent_off": float(vp["percent_off"]),
            "stock": v.stock_quantity,
            "image": img_url,          # <-- new
        }
        variant_data.append(entry)

        if sku and v.sku == sku:
            selected_variant = entry

    variants_json = json.dumps(variant_data, cls=DjangoJSONEncoder)

    can_review = False
    if request.user.is_authenticated:
        can_review = OrderItem.objects.filter(
            order__user=request.user,
            order__status="delivered",
            product=product,
        ).exists()

    picker = show_variant_picker(product)

    context = {
        "product": product,
        "promo": promo,
        "pricing": pricing,  # template uses pricing.final / .was / .percent_off
        "images": product.images.all(),
        "variants": variants,
        "variants_json": variants_json,
        "options": product.variant_options.order_by("option_name", "id") if picker else product.variant_options.none(),
        "show_variant_picker": picker,
        "related_products": related_products,
        "main_category": main_category,
        "Reviews": Reviews,
        "Questions": Questions,
        "can_review": can_review,
        "estimated_date": estimated_date,
        "user_wishlist_ids": wishlist_ids,
        "show_message_box": True,
        "selected_variant": selected_variant,
        "promo_min_qty": promo_min_qty(promo),   # promotion price only from this quantity (0/1 = always)
    }

    return render(request, "home/product_details.html", context)
from accounts.models import Address
from decimal import Decimal

def _checkout_quantity(session_item, item):
    """
    Quantity chosen on the cart page, sanitised: a whole number >= 1 and never above the stock.
    (The browser sent it, so never trust it as is.)
    """
    try:
        qty = int(session_item.get("quantity", item.quantity))
    except (TypeError, ValueError):
        qty = item.quantity
 
    stock = item.variant.stock_quantity if item.variant else item.product.stock_quantity
    qty = max(1, qty)
    return min(qty, stock) if stock > 0 else qty
 
 
SELLABLE_STATUSES = ("active", "featured")


def _shop_cart(request):
    from Web import guest
    return guest.get_cart(request)


def _guest_or_login(request):
    """Cart / checkout pages: signed-in customers, or anyone when guest checkout is on."""
    from django.contrib.auth.views import redirect_to_login
    from Web import guest
    if request.user.is_authenticated or guest.enabled():
        return None
    return redirect_to_login(request.get_full_path())


def _checkout_lines(request, now):
    """Items ticked on the cart page, priced. Returns (items, lines, handling_days)."""
    # {cart_item_id: {"quantity": ..}} for the items ticked on the cart page
    checkout_items = request.session.get("checkout_items", [])
    checkout_lookup = {str(i["cart_item_id"]): i for i in checkout_items}

    cart = (
        Cart.objects
        .filter(pk=getattr(_shop_cart(request), "pk", None))   # account or guest-session cart
        .prefetch_related(
            Prefetch(
                "items",
                queryset=CartItem.objects.filter(
                    is_active=True,
                    is_deleted=False,
                    product__status__in=SELLABLE_STATUSES,
                    product__is_deleted=False,
                )
                .select_related("product", "variant")
                .prefetch_related("product__images", active_promos_prefetch(now)),
            )
        )
        .first()
    )

    filtered_items, lines, handling_days = [], [], []
    if cart:
        for item in cart.items.all():
            # skip items that weren't selected for checkout
            session_item = checkout_lookup.get(str(item.id))
            if session_item is None:
                continue

            ensure_item_variant(item)      # simple product: attach the default variant
            qty = _checkout_quantity(session_item, item)
            item.quantity = qty

            line = price_cart_item(item, qty)
            lines.append(line)

            # what the template shows for this line
            item.unit_price = line["full"]["price"]        # variant price
            item.unit_final = line["applied"]["final"]     # after the promotion
            item.percent_off = line["applied"]["percent_off"]
            item.line_original = line["line_original"]
            item.line_saved = line["line_saved"]
            item.line_final = line["line_final"]

            handling_days.append(item.product.handling_time)
            filtered_items.append(item)
    return filtered_items, lines, handling_days


def _totals_context(totals):
    return {
        "subtotal": totals["subtotal"],               # at list (variant) prices
        "total_off_price": totals["discount"],        # promotion savings
        "shipping_raw": totals["shipping_raw"],
        "shipping_total": totals["shipping_total"],   # capped, free-shipping products add 0
        "shipping_capped": totals["shipping_capped"],
        "max_shipping": totals["max_shipping"],
        "free_shipping_applied": totals["free_shipping_applied"],
        "free_shipping_threshold": totals["free_shipping_threshold"],
        "final_total": totals["final_total"],
        "shipping_tax": totals.get("shipping_tax", 0),
        "shipping_tax_percent": totals.get("shipping_tax_percent", 0),
        "weight_based": totals.get("weight_based", False),
        "weight_kg": totals.get("weight_kg"),
        "shipping_zone_label": totals.get("shipping_zone_label", ""),
        "shipping_estimated": totals.get("shipping_estimated", False),
        "shipping_city": totals.get("shipping_city", ""),
    }


def CheckoutPage(request):
    _deny = _guest_or_login(request)
    if _deny is not None:
        return _deny
    now = timezone.now()

    from Web import guest
    mine = Address.objects.filter(guest.address_q(request))      # account or guest-session addresses
    defaultaddresses = mine.filter(is_default=True)
    if not defaultaddresses.exists():
        defaultaddresses = mine.order_by("-id")[:1]               # a guest's last typed address
    addresses = mine

    filtered_items, lines, handling_days = _checkout_lines(request, now)

    # Shipping is priced for the address pre-selected on the page (default address)
    totals = summarize_lines(lines, destination=defaultaddresses.first())

    estimated_date = now + timedelta(days=max(handling_days) if handling_days else 0)

    context = {"cart_items": filtered_items, "estimated_date": estimated_date, **_totals_context(totals)}

    return render(
        request,
        "home/checkout.html",
        {
            "items": context,
            "defaultaddresses": defaultaddresses,
            "addresses": addresses,
        },
    )


def checkout_shipping_quote(request):
    _deny = _guest_or_login(request)
    if _deny is not None:
        return _deny
    """Totals for the checkout items shipped to a saved address (?address_id=) or a typed
    city/state (?city=&state=). The checkout page calls this when the address changes."""
    from django.http import JsonResponse
    destination = None
    address_id = request.GET.get("address_id")
    if address_id:
        from Web import guest
        destination = Address.objects.filter(guest.address_q(request), pk=address_id).first()
    if destination is None and request.GET.get("city"):
        destination = {"city": request.GET.get("city", "")[:100], "state": request.GET.get("state", "")[:100]}
    _, lines, _ = _checkout_lines(request, timezone.now())
    t = summarize_lines(lines, destination=destination)
    data = _totals_context(t)
    out = {k: (float(v) if isinstance(v, Decimal) else v) for k, v in data.items()}
    return JsonResponse({"success": True, **out})


def MyCart(request):
    _deny = _guest_or_login(request)
    if _deny is not None:
        return _deny
    now = timezone.now()

    cart = (
        Cart.objects
        .filter(pk=getattr(_shop_cart(request), "pk", None))   # account or guest-session cart
        .prefetch_related(
            Prefetch(
                "items",
                queryset=CartItem.objects.filter(
                    is_active=True,
                    is_deleted=False,
                    product__status__in=SELLABLE_STATUSES,
                    product__is_deleted=False,
                )
                .select_related("product", "variant")
                .prefetch_related("product__images", active_promos_prefetch(now)),
            )
        )
        .first()
    )

    items = list(cart.items.all()) if cart else []

    lines = []          # price_cart_item() result per item
    browser_lines = {}  # per-item pricing rules for the page's JavaScript
    handling_days = []

    for item in items:
        ensure_item_variant(item)          # simple product: attach the default variant
        line = price_cart_item(item, item.quantity)
        lines.append(line)

        product, variant = item.product, item.variant

        # ---- Stock check (pre-order products are never blocked by stock) ----
        stock = (variant.stock_quantity if variant else product.stock_quantity) or 0
        preorder = bool(product.available_for_preorder)

        item.stock = stock
        # True -> the checkbox starts unchecked + locked and the item is left out of the totals
        item.insufficient_stock = (not preorder) and item.quantity > stock

        item.unit_price = line["full"]["price"]
        item.unit_final = line["applied"]["final"]
        item.unit_saved = line["applied"]["off"]
        item.percent_off = line["applied"]["percent_off"]
        item.line_saved = line["line_saved"]
        if product.free_shipping == True:
            item.shipping_display = "FREE"
            item.shipping_amount = 0
        else:
            item.shipping_display = line["shipping"]
            item.shipping_amount = line["shipping"]
        item.weight_kg = Decimal(line["weight_grams"]) / 1000 if line["weight_grams"] else None
        handling_days.append(product.handling_time)

        browser_lines[str(item.id)] = {
            "price": float(line["full"]["price"]),
            "promo_price": float(line["full"]["final"]) if line["full"]["was"] else None,
            "promo_percent": float(line["full"]["percent_off"]),
            "min_qty": promo_min_qty(line["promo"]),
            "shipping": float(line["shipping"]),   # 0 when the product ships free
            "weight": int(line["weight_grams"] // max(1, item.quantity)),  # grams per unit (0 = flat)
            "stock": stock,
            "preorder": preorder,                  # NEW: stock limits are ignored when True
        }

    # Totals only cover the items that start checked (enough stock or pre-order)
    purchasable_lines = [l for l, it in zip(lines, items) if not it.insufficient_stock]
    from Web import guest
    mine = Address.objects.filter(guest.address_q(request))
    destination = mine.filter(is_default=True).first() or mine.order_by("-id").first()
    totals = summarize_lines(purchasable_lines, destination=destination)
    from adminpanel import shipping as shipping_rules
    browser = shipping_rules.browser_rules(destination)

    estimated_date = now + timedelta(days=max(handling_days) if handling_days else 0)

    cart_json = json.dumps(
        {"lines": browser_lines, **browser},   # max_shipping, free_threshold, weight tariff
        cls=DjangoJSONEncoder,
    )

    context = {
        "cart": cart,
        "items": items,
        "subtotal": totals["subtotal"],
        "total_off_price": totals["discount"],
        "shipping_raw": totals["shipping_raw"],
        "shipping_total": totals["shipping_total"],
        "shipping_capped": totals["shipping_capped"],
        "max_shipping": totals["max_shipping"],
        "free_shipping_applied": totals["free_shipping_applied"],
        "free_shipping_threshold": totals["free_shipping_threshold"],
        "final_total": totals["final_total"],
        "shipping_tax": totals["shipping_tax"],
        "shipping_tax_percent": totals["shipping_tax_percent"],
        "estimated_date": estimated_date,
        "cart_json": cart_json,
        "weight_based": totals["weight_based"],
        "weight_kg": totals["weight_kg"],
        "shipping_zone_label": totals["shipping_zone_label"],
        "shipping_estimated": totals["shipping_estimated"],
        "shipping_city": totals["shipping_city"],
        "weight_shipping_on": browser["weight"] is not None,
    }
    return render(request, "home/cart.html", context)
from Web.models import OrderRequest, Order

def MyOrders(request):
    if not request.user.is_authenticated:
        return guest_orders_page(request)
    type_filter = request.GET.get("f", "")

    orders = (
        Order.objects
        .filter(user=request.user, is_deleted=False)
        .prefetch_related("items", "items__product", "items__product__images","requests")
        .order_by("-created_at")
    )

    return render(request, "home/orders.html", {
        "orders": orders,
        "type_filter":type_filter
    })

def guest_orders_page(request):
    """Signed-out visitors: the guest orders placed (or verified) on this browser - no account needed."""
    from django.contrib import messages
    from django.contrib.auth.views import redirect_to_login
    from django.shortcuts import redirect
    from django.urls import reverse

    from Web import guest
    from Web.order_emails import order_token
    if request.method == "POST" and request.POST.get("action") == "forget":
        guest.forget_orders(request)
        messages.success(request, "Your orders were removed from this browser. "
                                  "You can still open them from your order e-mails.")
        return redirect("home:Orders")
    orders = list(guest.guest_orders(request))
    if not orders and not guest.enabled():
        return redirect_to_login(request.get_full_path())
    for o in orders:
        o.public_url = reverse("order_public", args=[order_token(o)])
    return render(request, "home/guest_orders.html", {"orders": orders})


def OrderDetail(request, order_number):
    if not request.user.is_authenticated:
        # A guest order opened on the browser that placed it -> its private page; anything else -> sign in
        from django.shortcuts import redirect

        from Web import guest
        from Web.order_emails import order_token
        order = Order.objects.filter(order_number=order_number, user__isnull=True, is_deleted=False).first()
        if order is not None and guest.owns_order(request, order):
            return redirect("order_public", order_token(order))
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    return _order_detail_account(request, order_number)


@login_required
def _order_detail_account(request, order_number):
    order = get_object_or_404(
        Order.objects
        .select_related("user", "shipping_address", "billing_address")
        .prefetch_related(
            "items",
            "items__product",
            "items__product__images",
            "items__variant",
            "requests",
        ),
        order_number=order_number,
        user=request.user,
        is_deleted=False,
    )
 
    return render(request, "home/OrderDetail.html", {"order": order})



 
@login_required
def Wishlist(request):
    wishlist_items = (
        WishToBuy.objects
        .filter(user=request.user)
        .select_related("product", "variant")
        .prefetch_related("product__images")
        .order_by("-created_at")
    )
 
    return render(request, "home/wishlist.html", {
        "wishlist_items": wishlist_items,
    })
 
from accounts.error_logging import log_error

@login_required
def wish_to_buy(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
 
            product_id = data.get("product_id")
            variant_id = data.get("variant_id")
 
            if not product_id:
                return JsonResponse({
                    "status": "error",
                    "message": "Product ID missing"
                }, status=400)
 
            product = Product.objects.get(id=product_id)
            variant = ProductVariant.objects.filter(id=variant_id).first()
 
            obj, created = WishToBuy.objects.get_or_create(
                user=request.user,
                product=product,
                variant=variant
            )
 
            return JsonResponse({
                "status": "success",
                "created": created,
                "message": "Saved Successfully" if created else "Already requested"
            })
 
        except Product.DoesNotExist:
            return JsonResponse({
                "status": "error",
                "message": "Product not found"
            }, status=404)
 
        except Exception as e:
            log_error(request, e, 500)
            return JsonResponse({
                "status": "error",
                "message": str(e)
            }, status=500)
 
    elif request.method == "DELETE":
        try:
            data = json.loads(request.body)
 
            product_id = data.get("product_id")
            variant_id = data.get("variant_id")
 
            if not product_id:
                return JsonResponse({
                    "status": "error",
                    "message": "Product ID missing"
                }, status=400)
 
            deleted_count, _ = WishToBuy.objects.filter(
                user=request.user,
                product_id=product_id,
                variant_id=variant_id
            ).delete()
 
            if deleted_count:
                return JsonResponse({"status": "success", "message": "Removed from wishlist"})
            return JsonResponse({"status": "error", "message": "Item not found in wishlist"}, status=404)
 
        except Exception as e:
            log_error(request, e, 500)
            return JsonResponse({
                "status": "error",
                "message": str(e)
            }, status=500)
 
    return JsonResponse({
        "status": "error",
        "message": "Method not allowed"
    }, status=405)



from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db.models import Count, Max, Min, Q
from django.shortcuts import render

from products.models import Brand, Category, Product, ProductVariant,ProductVariantOption, Tag  # adjust import path


PAGE_SIZE = 24

SORT_OPTIONS = {
    "relevance": "Relevance",
    "newest": "Newest",
    "price_asc": "Price: Low to High",
    "price_desc": "Price: High to Low",
    "popularity": "Best Selling",
}

SORT_FIELD_MAP = {
    "newest": "-created_at",
    "price_asc": "price",
    "price_desc": "-price",
    "popularity": "-sold",
}


# def search_products(request):
#     q = request.GET.get("q", "").strip()
#     min_price_raw = request.GET.get("min_price", "").strip()
#     max_price_raw = request.GET.get("max_price", "").strip()
#     category_ids = [c for c in request.GET.getlist("category") if c]
#     brand_ids = [b for b in request.GET.getlist("brand") if b]
#     tag_slugs = [t for t in request.GET.getlist("tag") if t]
#     sort = request.GET.get("sort", "relevance")
#     if sort not in SORT_OPTIONS:
#         sort = "relevance"

#     min_price = _to_decimal(min_price_raw)
#     max_price = _to_decimal(max_price_raw)

#     # Dynamic variant-option filters, e.g. ?opt_Color=Red&opt_Color=Blue&opt_Size=XL
#     selected_options = {}
#     for key in request.GET:
#         if key.startswith("opt_"):
#             option_name = key[4:]
#             values = [v for v in request.GET.getlist(key) if v]
#             if values:
#                 selected_options[option_name] = values

#     def apply_common_filters(base_qs):
#         """Keyword + price + category + brand + tag filters (everything except
#         the dynamic option filters — used both for the final result set and
#         as the base for facet counts)."""
#         qs = base_qs
#         if q:
#             qs = qs.filter(
#                 Q(name__icontains=q)
#                 | Q(description__icontains=q)
#                 | Q(brief_description__icontains=q)
#                 | Q(sku__icontains=q)
#                 | Q(meta_title__icontains=q)
#                 | Q(focus_keywords__icontains=q)
#                 | Q(tags__name__icontains=q)
#                 | Q(variants__name__icontains=q)
#                 | Q(variants__sku__icontains=q)
#                 | Q(variant_options__option__icontains=q)
#                 | Q(variant_options__option_name__icontains=q)
#             )
#         if category_ids:
#             qs = qs.filter(category__id__in=category_ids)
#         if brand_ids:
#             qs = qs.filter(brand__id__in=brand_ids)
#         if tag_slugs:
#             qs = qs.filter(tags__slug__in=tag_slugs)
#         if min_price is not None:
#             qs = qs.filter(price__gte=min_price)
#         if max_price is not None:
#             qs = qs.filter(price__lte=max_price)
#         return qs.distinct()

#     base_qs = Product.objects.filter(status__in=["active", "featured"])
#     facet_base_qs = apply_common_filters(base_qs)

#     # ----- Facets are computed from facet_base_qs (pre option-filter), so
#     # ----- checking one option value doesn't make the others disappear.
#     category_facets = (
#         Category.objects.filter(products__in=facet_base_qs)
#         .annotate(count=Count("products", filter=Q(products__in=facet_base_qs), distinct=True))
#         .filter(count__gt=0)
#         .order_by("name")
#     )
#     brand_facets = (
#         Brand.objects.filter(product__in=facet_base_qs)
#         .annotate(count=Count("product", filter=Q(product__in=facet_base_qs), distinct=True))
#         .filter(count__gt=0)
#         .order_by("name")
#     )
#     tag_facets = (
#         Tag.objects.filter(product__in=facet_base_qs)
#         .annotate(count=Count("product", filter=Q(product__in=facet_base_qs), distinct=True))
#         .filter(count__gt=0)
#         .order_by("name")
#     )
#     option_facets = _build_option_facets(facet_base_qs)
#     for option_name, entries in option_facets.items():
#         selected_values = set(selected_options.get(option_name, []))
#         for entry in entries:
#             entry["selected"] = entry["value"] in selected_values

#     # ----- Apply the dynamic option filters on top to get the actual result set -----
#     qs = facet_base_qs
#     for option_name, values in selected_options.items():
#         value_q = Q()
#         for v in values:
#             value_q |= Q(option__icontains=v)
#         matching_product_ids = list(
#             ProductVariantOption.objects
#             .filter(product__in=qs, option_name=option_name)
#             .filter(value_q)
#             .values_list("product_id", flat=True)
#         )
#         qs = qs.filter(id__in=matching_product_ids)

#     qs = qs.select_related("brand").prefetch_related("images", "tags", "category")

#     if sort in SORT_FIELD_MAP:
#         qs = qs.order_by(SORT_FIELD_MAP[sort])
#     else:
#         qs = qs.order_by("-mark_as_new", "-sold", "name")

#     price_bounds = Product.objects.filter(status__in=["active", "featured"], is_deleted=False).aggregate(
#         min_price=Min("price"), max_price=Max("price")
#     )

#     paginator = Paginator(qs, PAGE_SIZE)
#     page_obj = paginator.get_page(request.GET.get("page"))

#     # Preserve every current filter except "page" for pagination links
#     querydict = request.GET.copy()
#     querydict.pop("page", None)

#     return render(request, "home/SearchResults.html", {
#         "products": page_obj,
#         "query": q,
#         "sort": sort,
#         "sort_options": SORT_OPTIONS,
#         "min_price": min_price_raw,
#         "max_price": max_price_raw,
#         "price_bounds": price_bounds,
#         "category_facets": category_facets,
#         "brand_facets": brand_facets,
#         "tag_facets": tag_facets,
#         "option_facets": option_facets,
#         "selected_category_ids": category_ids,
#         "selected_brand_ids": brand_ids,
#         "selected_tag_slugs": tag_slugs,
#         "selected_options": selected_options,
#         "base_querystring": querydict.urlencode(),
#         "result_count": paginator.count,
#     })


def _to_decimal(raw_value):
    if not raw_value:
        return None
    try:
        return Decimal(raw_value)
    except InvalidOperation:
        return None


def _build_option_facets(qs):
    """
    ProductVariantOption stores its values as a single comma-separated string
    (e.g. option_name="Color", option="Red,Blue,Green") rather than one row
    per value, so faceting has to happen in Python rather than via a plain
    annotate/Count. Fine at catalog sizes where this fits in memory; if the
    catalog grows large, this is the first thing to move into either a
    proper through-table or a search index (Elasticsearch/Postgres GIN).
    """
    rows = (
        ProductVariantOption.objects
        .filter(product__in=qs)
        .values("product_id", "option_name", "option")
    )

    # option_name -> value -> set(product_id)
    tally = defaultdict(lambda: defaultdict(set))
    for row in rows:
        values = [v.strip() for v in (row["option"] or "").split(",") if v.strip()]
        for v in values:
            tally[row["option_name"]][v].add(row["product_id"])

    facets = {}
    for option_name, value_map in tally.items():
        facets[option_name] = sorted(
            [{"value": v, "count": len(pids)} for v, pids in value_map.items()],
            key=lambda item: item["value"].lower()
        )
    return dict(sorted(facets.items()))

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from Web.models import Order, UserWallet, WishToBuy  # adjust import path to match your app


@login_required
def profile(request):
    user = request.user

    wallet, _ = UserWallet.objects.get_or_create(user=user)
    recent_transactions = wallet.transactions.order_by("-created_at")[:5]

    orders_count = (
        Order.objects.filter(user=user, is_deleted=False)
        .exclude(status__in=["cancelled", "returned", "failed"])
        .count()
    )
    pending_orders_count = Order.objects.filter(
        user=user, is_deleted=False, status__in=["pending", "processing", "shipped"]
    ).count()
    wishlist_count = WishToBuy.objects.filter(user=user).count()

    return render(request, "home/Profile.html", {
        "wallet": wallet,
        "recent_transactions": recent_transactions,
        "orders_count": orders_count,
        "pending_orders_count": pending_orders_count,
        "wishlist_count": wishlist_count,
    })
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import ProfileEditForm  # adjust import path to match your app


@login_required
def edit_profile(request):
    user = request.user

    if request.method == "POST":
        form = ProfileEditForm(request.POST, request.FILES, instance=user)
        if form.is_valid():
            email_changed = form.cleaned_data["email"] != (user.email or "")
            updated_user = form.save(commit=False)

            if email_changed:
                # Re-verification required after an email change
                updated_user.is_varified = False

            updated_user.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("home:user-profile")
    else:
        form = ProfileEditForm(instance=user)

    return render(request, "home/EditProfile.html", {"form": form})


from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import render

from Web.models import UserWallet, UserWalletTransaction  # adjust import path to match your app

PAGE_SIZE = 15


@login_required
def wallet_view(request):
    wallet, _ = UserWallet.objects.get_or_create(user=request.user)

    txn_type = request.GET.get("type", "")
    valid_types = dict(UserWalletTransaction.TRANSACTION_TYPES)

    transactions = wallet.transactions.select_related("order").order_by("-created_at")
    if txn_type in valid_types:
        transactions = transactions.filter(transaction_type=txn_type)

    paginator = Paginator(transactions, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    totals = wallet.transactions.aggregate(
        total_credit=Sum("amount", filter=Q(transaction_type__in=["credit", "returnorder"])),
        total_debit=Sum("amount", filter=Q(transaction_type="debit")),
    )

    return render(request, "home/Wallet.html", {
        "wallet": wallet,
        "transactions": page_obj,
        "selected_type": txn_type,
        "transaction_types": UserWalletTransaction.TRANSACTION_TYPES,
        "total_credit": totals["total_credit"] or 0,
        "total_debit": totals["total_debit"] or 0,
        "result_count": paginator.count,
    })

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import WithdrawalForm
from Web.models import UserWallet, WithdrawalRequest
from .services import (create_withdrawal, approve_withdrawal,
                       reject_withdrawal, MIN_WITHDRAWAL)


# ---------- USER SIDE ----------
@login_required
def wallet_withdraw(request):
    wallet, _ = UserWallet.objects.get_or_create(user=request.user)
    form = WithdrawalForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        try:
            create_withdrawal(request.user, form.cleaned_data)
        except ValueError as e:
            form.add_error("amount", str(e))
        else:
            messages.success(
                request,
                "Withdrawal request submitted. You will receive your amount within 2 working days.")
            return redirect("home:user-withdraw")

    history = WithdrawalRequest.objects.filter(user=request.user)[:20]
    from payments.models import PayoutMethod
    methods = list(PayoutMethod.objects.filter(is_enabled=True))
    fee_rules = {m.code: {"fixed": float(m.fee_fixed), "percent": float(m.fee_percent), "min": float(m.fee_min),
                          "max": float(m.fee_max) if m.fee_max is not None else None,
                          "min_amount": float(m.min_amount),
                          "max_amount": float(m.max_amount) if m.max_amount is not None else None,
                          "text": m.fee_text(), "time": m.processing_time} for m in methods}
    return render(request, "home/WalletWithdraw.html", {
        "wallet": wallet, "form": form, "history": history,
        "min_withdrawal": min([m.min_amount for m in methods], default=MIN_WITHDRAWAL),
        "payout_methods": methods,
        "fee_rules_json": json.dumps(fee_rules),
    })



from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from .forms import AddressForm  # adjust import path to match your app
from accounts.models import Address


@login_required
def addresses(request):
    address_list = Address.objects.filter(user=request.user).order_by("-is_default", "address_type", "-id")
    return render(request, "home/Addresses.html", {"addresses": address_list})


@login_required
def address_detail(request, address_id):
    """Returns an address as JSON so the modal can be pre-filled for editing."""
    address = get_object_or_404(Address, id=address_id, user=request.user)
    return JsonResponse({
        "id": address.id,
        "address_type": address.address_type,
        "full_name": address.full_name,
        "phone": address.phone,
        "street_address": address.street_address,
        "city": address.city,
        "state": address.state or "",
        "country": address.country,
        "postal_code": address.postal_code,
        "is_default": address.is_default,
    })


@login_required
def address_save(request):
    """Handles both create (no address_id) and update (address_id present)."""
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Method not allowed"}, status=405)

    address_id = request.POST.get("address_id")
    instance = None
    if address_id:
        instance = get_object_or_404(Address, id=address_id, user=request.user)

    form = AddressForm(request.POST, instance=instance)
    if not form.is_valid():
        return JsonResponse({"success": False, "errors": form.errors}, status=400)

    address = form.save(commit=False)
    address.user = request.user

    if address.is_default:
        # Only one default per address type (billing / shipping)
        Address.objects.filter(
            user=request.user, address_type=address.address_type
        ).exclude(pk=address.pk).update(is_default=False)

    address.save()

    return JsonResponse({
        "success": True,
        "message": "Address updated" if address_id else "Address added",
    })


@login_required
def address_delete(request, address_id):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Method not allowed"}, status=405)

    address = get_object_or_404(Address, id=address_id, user=request.user)
    address.delete()
    return JsonResponse({"success": True, "message": "Address removed"})


@login_required
def address_set_default(request, address_id):
    if request.method != "POST":
        return JsonResponse({"success": False, "message": "Method not allowed"}, status=405)

    address = get_object_or_404(Address, id=address_id, user=request.user)
    Address.objects.filter(user=request.user, address_type=address.address_type).update(is_default=False)
    address.is_default = True
    address.save(update_fields=["is_default"])
    return JsonResponse({"success": True, "message": "Default address updated"})


from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from Web.models import SupportTicket, SupportTicketReply


@ratelimit(key="ip", rate="5/h", method="POST", block=True)
def Contact(request):

    data = {}
    error = None
    errors = {}

    if request.method == "POST":

        name = request.POST.get("name")
        email = request.POST.get("email")
        support_type = request.POST.get("support_type")
        subject = request.POST.get("subject")
        message = request.POST.get("message")
        attachment = request.FILES.get("attachment")
        attachment_error = None
        if attachment:
            from payments.validators import validate_attachment
            try:
                validate_attachment(attachment)
            except ValueError as exc:
                attachment_error = str(exc)
                attachment = None

        data = {
            "name": name,
            "email": email,
            "subject": subject,
            "message": message,
            "support_type": support_type,
        }

        from adminpanel import spam
        from adminpanel import validation as v
        values, errors = v.collect({
            "name": lambda: v.person_name(name),
            "email": lambda: v.email(email),
            "subject": lambda: v.text(subject, "Subject", min_len=3, max_len=200, max_links=0, single_line=True),
            "message": lambda: v.text(message, "Message", min_len=10, max_len=5000, max_links=3),
        })
        if support_type not in dict(SupportTicket.SUPPORT_CHOICES):
            errors["support_type"] = "Please choose a topic."
        if attachment_error:
            errors["attachment"] = attachment_error
        spam_error = spam.check(request, "contact")
        if spam_error:
            error = spam_error
        elif errors:
            error = "Please correct the highlighted fields."
        else:
            SupportTicket.objects.create(
                user=request.user if request.user.is_authenticated else None,
                name=values["name"],
                email=values["email"],
                support_type=support_type,
                subject=values["subject"],
                message=values["message"],
                attachment=attachment
            )
            messages.success(
                request,
                "Thanks — your message has been received. We'll get back to you shortly."
            )
            return redirect("home:Contact")

    return render(request, "home/Contact.html", {
        "error": error,
        "errors": errors,
        "data": data,
        "support_choices": SupportTicket.SUPPORT_CHOICES,
    })


@login_required
def ContactHistory(request):
    tickets = SupportTicket.objects.filter(user=request.user)
    return render(request, "home/ContactHistory.html", {"tickets": tickets})


@login_required
def TicketDetail(request, ticket_id):
    ticket = get_object_or_404(SupportTicket, id=ticket_id)

    if ticket.user_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("You don't have permission to view this ticket.")

    if request.method == "POST":
        reply_message = (request.POST.get("message") or "").strip()

        if reply_message:
            SupportTicketReply.objects.create(
                ticket=ticket,
                sender=request.user,
                is_staff_reply=request.user.is_staff,
                message=reply_message,
            )

            if request.user.is_staff:
                new_status = request.POST.get("status")
                if new_status in dict(SupportTicket.STATUS_CHOICES):
                    ticket.status = new_status
                    ticket.save(update_fields=["status"])

            messages.success(request, "Reply sent.")

        return redirect("home:TicketDetail", ticket_id=ticket.id)

    return render(request, "home/TicketDetail.html", {
        "ticket": ticket,
        "replies": ticket.replies.select_related("sender"),
    })







from django.core.paginator import Paginator
from django.db.models import Case, Count, ExpressionWrapper, F, FloatField, Q, Value, When
from django.shortcuts import render


PAGE_SIZE = 24

SORT_OPTIONS = {
    "discount": "Biggest Discount",
    "newest": "Newest",
    "price_asc": "Price: Low to High",
    "price_desc": "Price: High to Low",
    "popularity": "Best Selling",
}

SORT_FIELD_MAP = {
    "newest": "-created_at",
    "price_asc": "price",
    "price_desc": "-price",
    "popularity": "-sold",
}


def best_deals(request):
    category_ids = [c for c in request.GET.getlist("category") if c]
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()
    sort = request.GET.get("sort", "discount")
    if sort not in SORT_OPTIONS:
        sort = "discount"

    deals_qs = Product.objects.filter(status__in=["active", "featured"]).filter(
        Q(discount_percentage__gt=0) | Q(compare_at_price__gt=F("price"))
    )

    # Effective discount %, whichever source it comes from, so sorting/badges
    # work consistently regardless of which field a given product actually used.
    deals_qs = deals_qs.annotate(
        effective_discount=Case(
            When(discount_percentage__gt=0, then=F("discount_percentage")),
            When(
                compare_at_price__gt=F("price"),
                then=ExpressionWrapper(
                    (F("compare_at_price") - F("price")) * 100 / F("compare_at_price"),
                    output_field=FloatField(),
                ),
            ),
            default=Value(0),
            output_field=FloatField(),
        )
    )

    if category_ids:
        deals_qs = deals_qs.filter(category__id__in=category_ids)
    if min_price:
        try:
            deals_qs = deals_qs.filter(price__gte=float(min_price))
        except ValueError:
            pass
    if max_price:
        try:
            deals_qs = deals_qs.filter(price__lte=float(max_price))
        except ValueError:
            pass

    deals_qs = deals_qs.distinct()

    category_facets = (
        Category.objects.filter(products__in=deals_qs,is_active=True)
        .annotate(count=Count("products", filter=Q(products__in=deals_qs), distinct=True))
        .filter(count__gt=0)
        .order_by("name")
    )

    hero_deal = deals_qs.order_by("-effective_discount", "-sold").first()

    if sort in SORT_FIELD_MAP:
        deals_qs = deals_qs.order_by(SORT_FIELD_MAP[sort])
    else:
        deals_qs = deals_qs.order_by("-effective_discount", "-sold")

    deals_qs = deals_qs.select_related("brand").prefetch_related("images", Prefetch("category", queryset=Category.objects.filter(is_active=True, is_deleted=False)))

    paginator = Paginator(deals_qs, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "home/BestDeals.html", {
        "products": page_obj,
        "hero_deal": hero_deal,
        "sort": sort,
        "sort_options": SORT_OPTIONS,
        "category_facets": category_facets,
        "selected_category_ids": category_ids,
        "min_price": min_price,
        "max_price": max_price,
        "result_count": paginator.count,
    })



from django.db.models import Q
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from .models import BlogCategory, BlogPost, BTag  # adjust import path to match your app

PAGE_SIZE = 9


def blog_list(request):
    q = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "")
    tag_slug = request.GET.get("tag", "")

    posts = (BlogPost.objects.filter(status="published", is_deleted=False)
             .select_related("author", "category").prefetch_related("tags"))

    if q:
        posts = posts.filter(
            Q(title__icontains=q) | Q(excerpt__icontains=q) | Q(content__icontains=q)
        )
    if category_slug:
        posts = posts.filter(category__slug=category_slug)
    if tag_slug:
        posts = posts.filter(tags__slug=tag_slug)

    posts = posts.distinct().order_by("-published_at")

    featured_post = posts.first() if not q and not category_slug and not tag_slug else None
    grid_posts = posts.exclude(pk=featured_post.pk) if featured_post else posts

    paginator = Paginator(grid_posts, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    categories = BlogCategory.objects.filter(posts__status="published").distinct().order_by("name")
    recent_posts = BlogPost.objects.filter(status="published", is_deleted=False).order_by("-published_at")[:5]
    popular_tags = BTag.objects.filter(blog_posts__status="published").distinct().order_by("name")[:20]

    return render(request, "home/Blog.html", {
        "featured_post": featured_post,
        "posts": page_obj,
        "categories": categories,
        "recent_posts": recent_posts,
        "popular_tags": popular_tags,
        "query": q,
        "selected_category": category_slug,
        "selected_tag": tag_slug,
        "result_count": paginator.count,
    })


def blog_detail(request, slug):
    post = get_object_or_404(
        BlogPost.objects.select_related("author", "category").prefetch_related("tags"),
        slug=slug, status="published", is_deleted=False
    )

    # Naive view counter — fine for a low/medium traffic blog; move to a
    # session-based or async increment if this needs to resist refresh-spam.
    BlogPost.objects.filter(pk=post.pk).update(views=post.views + 1)

    related_posts = (
        BlogPost.objects.filter(status="published", is_deleted=False, category=post.category)
        .exclude(pk=post.pk)
        .order_by("-published_at")[:3]
    )
    if not related_posts and post.tags.exists():
        related_posts = (
            BlogPost.objects.filter(status="published", is_deleted=False, tags__in=post.tags.all())
            .exclude(pk=post.pk)
            .distinct()
            .order_by("-published_at")[:3]
        )

    recent_posts = (BlogPost.objects.filter(status="published", is_deleted=False).exclude(pk=post.pk)
                    .order_by("-published_at")[:5])
    story_products, story_categories = blog_shop_links(post)

    return render(request, "home/BlogDetail.html", {
        "post": post,
        "related_posts": related_posts,
        "recent_posts": recent_posts,
        "story_products": story_products,
        "story_categories": story_categories,
    })


def blog_shop_links(post, limit=4):
    """Products and categories a blog post links to ("Shop the story"): matched on the post's focus /
    related keywords and tags; best sellers when nothing matches, so every post links into the shop."""
    from storefront import seo_defaults
    words = []
    for w in seo_defaults.keyword_list(post) + [t.name for t in post.tags.all()]:
        w = " ".join(str(w).replace("-", " ").split()).lower()
        if len(w) >= 3 and w not in words:
            words.append(w)
    words = words[:8]
    live = Product.objects.filter(is_active=True, is_deleted=False, status="active")
    products = []
    if words:
        match = Q()
        for w in words:
            match |= Q(name__icontains=w) | Q(focus_keywords__icontains=w) | Q(tags__name__iexact=w)
        ids = list(live.filter(match).distinct().order_by("-sold", "-id").values_list("id", flat=True)[:limit])
        products = list(with_review_stats(live.filter(id__in=ids)).order_by("-sold", "-id")
                        .prefetch_related("images", active_promo_prefetch(timezone.now())))
    if len(products) < limit:
        products += list(with_review_stats(live.exclude(id__in=[p.id for p in products])).order_by("-sold", "-id")
                         .prefetch_related("images", active_promo_prefetch(timezone.now()))[:limit - len(products)])
    apply_promotion_info(products)
    for prd in products:
        prd.pricing = build_pricing(prd.price, prd.promotion)
    cats = Category.objects.filter(is_active=True, is_deleted=False)
    cat_list = []
    if words:
        match = Q()
        for w in words:
            match |= Q(name__icontains=w) | Q(focus_keyword__icontains=w)
        cat_list = list(cats.filter(match).order_by("name")[:6])
    if not cat_list:
        cat_list = list(cats.filter(parent__isnull=True).order_by("name")[:6])
    return products, cat_list

from django.db.models import Q, OuterRef, Subquery, Value, BooleanField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.views import APIView
from .serializer import NotificationSerializer
from django.http import JsonResponse
from django.db.models import Q, OuterRef, Subquery, Value, BooleanField
from django.db.models.functions import Coalesce
from django.utils import timezone

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.urls import reverse
@login_required
def user_notifications(request):

    # ==========================================
    # Fetch ONLY unread notifications
    # ==========================================

    recipients = (
        NotificationRecipient.objects
        .filter(
            user=request.user,
            is_read=False,
            notification__is_active=True,
        )
        .select_related(
            "notification",
            "notification__order",
            "notification__promotion",
        )
        .order_by("-notification__created_at")
    )

    # ==========================================
    # Build JSON
    # ==========================================

    data = []

    for recipient in recipients:

        notification = recipient.notification

        # ------------------------------------------
        # Order
        # ------------------------------------------

        order_url = ""
        order_number = ""

        if notification.order:

            order_number = notification.order.order_number

            order_url = request.build_absolute_uri(
                reverse(
                    "home:order-detail",
                    args=[notification.order.order_number]
                )
            )

        # ------------------------------------------
        # Promotion
        # ------------------------------------------

        promotion_url = ""

        if notification.promotion:

            promotion_url = request.build_absolute_uri(
                reverse("best-deals")
            )

        # ------------------------------------------
        # Notification data
        # ------------------------------------------

        data.append({

            # NotificationRecipient ID
            # Used when marking notification as read
            "id": recipient.id,

            # Notification ID
            "notification_id": notification.id,

            "title": notification.title,

            "message": notification.message,

            "notification_type": notification.notification_type,

            "notification_type_display":
                notification.get_notification_type_display(),

            # Always False because API only returns unread
            "is_read": recipient.is_read,

            "created_at":
                notification.created_at.isoformat()
                if notification.created_at
                else None,

            "created_at_display":
                notification.created_at.strftime(
                    "%b %d, %Y - %H:%M"
                )
                if notification.created_at
                else "",

            # Order
            "order_url": order_url,

            "order_number": order_number,

            # Promotion
            "promotion_url": promotion_url,
        })

    # ==========================================
    # Current unread count
    # ==========================================

    unread_count = (
        NotificationRecipient.objects
        .filter(
            user=request.user,
            is_read=False,
            notification__is_active=True,
        )
        .count()
    )

    # ==========================================
    # Response
    # ==========================================

    return JsonResponse({

        "success": True,

        "notifications": data,

        "unread_count": unread_count,

        "total_count": len(data),
    })

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST


PAGE_SIZE = 15


@login_required
def all_notifications(request):
    type_filter = request.GET.get("type", "")
    read_filter = request.GET.get("read", "")  # "unread" | "read" | ""

    recipients = (
        NotificationRecipient.objects
        .filter(user=request.user)
        .select_related("notification", "notification__order", "notification__promotion")
        .order_by("-notification__created_at")
    )

    if type_filter:
        recipients = recipients.filter(notification__notification_type=type_filter)
    if read_filter == "unread":
        recipients = recipients.filter(is_read=False)
    elif read_filter == "read":
        recipients = recipients.filter(is_read=True)

    paginator = Paginator(recipients, PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))

    unread_count = NotificationRecipient.objects.filter(user=request.user, is_read=False).count()

    return render(request, "home/Notifications.html", {
        "recipients": page_obj,
        "notification_types": Notification.NOTIFICATION_TYPES,
        "selected_type": type_filter,
        "selected_read": read_filter,
        "unread_count": unread_count,
        "result_count": paginator.count,
    })


@login_required
@require_POST
def mark_notification_read(request, recipient_id):
    recipient = get_object_or_404(NotificationRecipient, id=recipient_id, user=request.user)
    if not recipient.is_read:
        recipient.is_read = True
        recipient.seen_at = timezone.now()
        recipient.save(update_fields=["is_read", "seen_at"])
    return JsonResponse({"success": True})


@login_required
@require_POST
def mark_all_notifications_read(request):
    NotificationRecipient.objects.filter(user=request.user, is_read=False).update(
        is_read=True, seen_at=timezone.now()
    )
    return JsonResponse({"success": True})






from .serializer import TrackOrderThrottle,TrackOrderSerializer
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from django.views.generic import TemplateView
from rest_framework import status as drf_status  # was missing: unknown order numbers crashed with a 500
from rest_framework.response import Response

# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
@method_decorator(ratelimit(key="ip", rate="30/10m", block=True), name="dispatch")
class TrackOrderAPIView(APIView):
    """
    GET /api/track-order/?q=ORD-1A2B3C4D
    GET /api/track-order/ORD-1A2B3C4D/
    `q` can be the order number or the tracking number.
    """
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [TrackOrderThrottle]
 
    def get(self, request, number=None):
        number = (number or request.query_params.get("q") or "").strip()
 
        if not number or len(number) > 100:
            return Response(
                {"success": False, "message": "Enter an order number or tracking number."},
                status=drf_status.HTTP_400_BAD_REQUEST,
            )
 
        order = (
            Order.objects  # noqa: F821
            .filter(is_deleted=False)
            .filter(Q(order_number__iexact=number) | Q(tracking_number__iexact=number))
            .select_related("shipping_address")
            .prefetch_related("items__product__images", "items__variant")
            .first()
        )
 
        if not order:
            return Response(
                {"success": False, "message": "No order found with this order or tracking number."},
                status=drf_status.HTTP_404_NOT_FOUND,
            )
 
        return Response(track_payload(request, order))


def track_access(request, order):
    """"full" for the order's owner, else "limited" (see TrackOrderSerializer.to_representation).
    Owner = signed in to the account that placed it, or - for guest orders - the browser that
    placed it or that verified the phone number / e-mail used for it."""
    from Web import guest
    user = request.user
    if order.user_id:
        return "full" if (user.is_authenticated and order.user_id == user.pk) else "limited"
    return "full" if guest.owns_order(request, order) else "limited"


def track_payload(request, order):
    access = track_access(request, order)
    data = TrackOrderSerializer(order, context={"request": request, "access": access}).data
    out = {"success": True, "order": data}
    if access != "full":
        if order.user_id:
            out["notice"] = ("This order belongs to a different account. Sign in to that account to see its items "
                             "and details." if request.user.is_authenticated else
                             "Sign in to the account that placed this order to see its items, payment and "
                             "delivery address.")
            out["can_sign_in"] = not request.user.is_authenticated
        else:
            out["notice"] = ("Showing delivery progress only. To see the items, payment and address, confirm the "
                             "phone number or e-mail used for this order.")
            out["can_verify"] = True
    return out


def _digits(value):
    d = "".join(c for c in str(value or "") if c.isdigit())
    return d[-10:]          # 0300 1234567 / +92 300 1234567 / 923001234567 -> 3001234567


VERIFY_MAX_ATTEMPTS = 5     # per order per hour, on top of the per-IP limit


@method_decorator(ratelimit(key="ip", rate="10/15m", block=True), name="dispatch")
class TrackOrderVerifyAPIView(APIView):
    """POST {"q": order/tracking number, "contact": phone or e-mail} -> full details of a GUEST order.
    Orders of registered customers are only shown in full to that signed-in account."""
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [TrackOrderThrottle]

    def post(self, request):
        from django.core.cache import cache

        from adminpanel import spam
        from Web import guest
        problem = spam.check(request, "track_verify")
        if problem:
            return Response({"success": False, "message": problem}, status=drf_status.HTTP_400_BAD_REQUEST)
        number = str(request.data.get("q") or "").strip()[:100]
        contact = str(request.data.get("contact") or "").strip()[:254]
        if not number or not contact:
            return Response({"success": False, "message": "Enter the order number and your phone number or e-mail."},
                            status=drf_status.HTTP_400_BAD_REQUEST)
        order = (Order.objects.filter(is_deleted=False)  # noqa: F821
                 .filter(Q(order_number__iexact=number) | Q(tracking_number__iexact=number))
                 .select_related("shipping_address", "user")
                 .prefetch_related("items__product__images", "items__variant").first())
        fail = Response({"success": False, "message": "That doesn't match the details of this order."},
                        status=drf_status.HTTP_400_BAD_REQUEST)
        if order is None:
            return fail
        if order.user_id:
            return Response({"success": False, "message": "This order belongs to an account. Please sign in to "
                                                          "that account to see it."},
                            status=drf_status.HTTP_403_FORBIDDEN)
        key = f"track_verify_{order.pk}"
        tries = cache.get(key, 0)
        if tries >= VERIFY_MAX_ATTEMPTS:
            return Response({"success": False, "message": "Too many attempts for this order. Try again in an hour "
                                                          "or open the link in your order e-mail."},
                            status=drf_status.HTTP_429_TOO_MANY_REQUESTS)
        ok = False
        if "@" in contact:
            ok = bool(order.customer_email) and contact.lower() == order.customer_email.strip().lower()
        else:
            want = _digits(order.customer_phone)
            ok = len(want) >= 9 and _digits(contact) == want
        if not ok:
            cache.set(key, tries + 1, 3600)
            from accounts.error_logging import security_event
            security_event("track_verify_failed", request, severity="INFO", order=order.order_number)
            return fail
        cache.delete(key)
        guest.remember_order(request, order)       # now listed under "My Orders" on this browser
        return Response(track_payload(request, order))


class TrackOrderPageView(TemplateView):
    template_name = "orders/track_order.html"




# ---------------------------------------------------------------------------
# Change password (signed-in customers)
# ---------------------------------------------------------------------------
from django.contrib.auth import update_session_auth_hash  # noqa: E402
from django.contrib.auth.forms import PasswordChangeForm  # noqa: E402


@login_required
@ratelimit(key="user", rate="10/h", method="POST", block=True)
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    for f in form.fields.values():
        f.widget.attrs["class"] = "form-control"
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # stay signed in here, other sessions end
        from accounts.error_logging import security_event
        security_event("password_changed", request, user=user)
        messages.success(request, "Your password has been changed.")
        return redirect("home:user-profile")
    return render(request, "home/ChangePassword.html", {"form": form})


@login_required
def transaction_history(request):
    """Everything money-related for this customer: order payments, wallet movements, withdrawals."""
    from payments import history
    kind = request.GET.get("kind", "")
    if kind not in dict(history.KINDS):
        kind = ""
    rows = history.rows(user=request.user, kind=kind)
    wallet, _ = UserWallet.objects.get_or_create(user=request.user)
    return render(request, "home/Transactions.html", {
        "page": Paginator(rows, 20).get_page(request.GET.get("page")),
        "kinds": history.KINDS, "f_kind": kind, "totals": history.totals(user=request.user), "wallet": wallet,
    })



def best_deals_redirect(request):
    """Old /best-deals/ link -> product search showing deals (keeps any filters)."""
    from django.shortcuts import redirect
    from django.urls import reverse
    params = request.GET.copy()
    params["deals"] = "1"
    return redirect(f"{reverse('home:search-products')}?{params.urlencode()}")


def new_arrivals_redirect(request):
    from django.shortcuts import redirect
    from django.urls import reverse
    params = request.GET.copy()
    params["new"] = "1"
    params.setdefault("sort", "newest")
    return redirect(f"{reverse('home:search-products')}?{params.urlencode()}")
