from django.contrib.auth.decorators import user_passes_test as _upt
from django.views.decorators.http import require_POST

# Admin-panel pages: logged in AND staff. (Was login_required only, which let
# any registered customer edit products, variants, images and promotions.)
from django.db.models import Count, Q  # noqa: E402
staff_required = _upt(lambda u: u.is_authenticated and u.is_active and u.is_staff, login_url="login")

from itertools import product
from xml.parsers.expat import errors

from django.shortcuts import render
from rest_framework import viewsets, status, permissions, parsers, filters
from rest_framework.response import Response
from rest_framework.exceptions import APIException, ValidationError
import traceback
import json
from .models import Category, ProductAttribute, Attribute_Types, Brand, Product, Promotion, SizeChart,TaxCategory,ProductReview,Wishlist, refresh_option_links, soft_delete_options, soft_delete_variants
from accounts.models import ErrorLog

from .serializers import OrderSerializer,AdminOrderRequestUpdateSerializer,CategorySerializer, ProductAttributeSerializer,AttributeTypesSerializer,BrandSerializer, ProductSerializer, PromotionSerializer
from django_filters.rest_framework import DjangoFilterBackend

from rest_framework import generics
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from Web.models import Order
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect

from rest_framework.permissions import BasePermission
from accounts.error_logging import log_error, security_event

class IsSuperUser(BasePermission):
    """Name kept for compatibility: now means "staff whose role allows this
    URL + method" (see accounts/rbac.py ADMIN_RULES). Superusers pass."""
    def has_permission(self, request, view):
        from accounts import rbac
        return rbac.allowed(request.user, request.path, request.method)



from rest_framework.parsers import MultiPartParser, FormParser
class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    permission_classes = [IsSuperUser]
    parser_classes = (MultiPartParser, FormParser)
   
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            log_validation_error(self, request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def get_queryset(self):
        queryset = (Category.objects.filter(is_deleted=False)
                    .select_related("parent", "created_by")
                    .annotate(active_children=Count("children", filter=Q(children__is_deleted=False)))
                    .order_by("name"))
        if self.action != "list":
            return queryset  # retrieve / update / delete by id
        parent_id = self.request.query_params.get('parent')
        if parent_id == 'null':
            return queryset.filter(parent__isnull=True)
        if parent_id:
            if not str(parent_id).isdigit():
                return queryset.none()
            return queryset.filter(parent_id=parent_id)
        return queryset

    def perform_create(self, serializer):
        # Automatically set the created_by field to the logged-in user
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        # Soft delete the category and everything under it (is_deleted=True, is_active=False)
        from products.soft_delete import soft_delete
        soft_delete(instance, self.request.user)



class ProductAttributeViewSet(viewsets.ModelViewSet):
    serializer_class = ProductAttributeSerializer
    permission_classes = [IsSuperUser]

   
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            log_validation_error(self, request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)
    def destroy(self, request, *args, **kwargs):
        try:
            instance = self.get_object()
            self.perform_destroy(instance)
            return Response(status=status.HTTP_204_NO_CONTENT)

        except Exception as exc:
            log_error(request, exc, 500)
            self.log_exception(
                request,
                exc,
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            raise

   

    def get_queryset(self):
        return ProductAttribute.objects.filter(is_deleted=False).select_related('attribute_type').prefetch_related('categories')

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        from products.soft_delete import soft_delete
        soft_delete(instance, self.request.user)          # is_deleted=True, is_active=False

class BrandViewSet(viewsets.ModelViewSet):
    serializer_class = BrandSerializer
    permission_classes = [IsSuperUser]
    # parser_classes = (parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser)
   
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            log_validation_error(self, request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)
    def destroy(self, request, *args, **kwargs):
        try:
            instance = self.get_object()
            self.perform_destroy(instance)
            return Response(status=status.HTTP_204_NO_CONTENT)

        except Exception as exc:
            log_error(request, exc, 500)
            self.log_exception(
                request,
                exc,
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            raise

    def get_queryset(self):
        return Brand.objects.filter(is_deleted=False).prefetch_related('categories')

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        from products.soft_delete import soft_delete
        soft_delete(instance, self.request.user)          # is_deleted=True, is_active=False


# Changes vs. your current ProductViewSet:
#   1. Inherits ErrorLoggingMixin -> gives you log_validation_error() and
#      log_exception() (both already referenced in your code but weren't
#      defined anywhere).
#   2. create()/update()/partial_update() now wrap the DB-touching part in
#      try/except IntegrityError/Exception, so a bad insert on Product OR
#      any nested table (ProductVariant, ProductVariantOption, Promotion,
#      ProductImage) gets logged with the field+table name and returned
#      to the frontend, instead of an unhandled 500.

# from django.db import IntegrityError, transaction
# from rest_framework import status, viewsets, filters
# from rest_framework.exceptions import ValidationError as DRFValidationError
# from rest_framework.response import Response
# from django_filters.rest_framework import DjangoFilterBackend

# from .error_logging_mixin import ErrorLoggingMixin  # adjust import path as needed


# class ProductViewSet(ErrorLoggingMixin, viewsets.ModelViewSet):
#     serializer_class = ProductSerializer
#     permission_classes = [IsSuperUser]
#     filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
#     filterset_fields = ['category', 'status', 'stock_status', 'free_shipping']
#     search_fields = ['name', 'sku', 'description']
#     ordering_fields = ['price', 'created_at']

#     def get_queryset(self):
#         return Product.objects.filter(is_deleted=False) \
#             .prefetch_related('variants', 'images', 'promotions') \
#             .order_by('-id')

#     def create(self, request, *args, **kwargs):
#         serializer = self.get_serializer(data=request.data)

#         if not serializer.is_valid():
#             log_validation_error(self, request, serializer.errors)
#             return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

#         try:
#             with transaction.atomic():
#                 self.perform_create(serializer)
#         except DRFValidationError as exc:
#             log_validation_error(self, request, exc.detail)
#             return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
#         except IntegrityError as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')
#         except Exception as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')

#         headers = self.get_success_headers(serializer.data)
#         return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

#     def update(self, request, *args, **kwargs):
#         instance = self.get_object()
#         serializer = self.get_serializer(instance, data=request.data)

#         if not serializer.is_valid():
#             log_validation_error(self, request, serializer.errors)
#             return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

#         try:
#             with transaction.atomic():
#                 self.perform_update(serializer)
#         except DRFValidationError as exc:
#             log_validation_error(self, request, exc.detail)
#             return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
#         except IntegrityError as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')
#         except Exception as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')

#         return Response(serializer.data)

#     def partial_update(self, request, *args, **kwargs):
#         instance = self.get_object()
#         serializer = self.get_serializer(instance, data=request.data, partial=True)

#         if not serializer.is_valid():
#             log_validation_error(self, request, serializer.errors)
#             return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

#         try:
#             with transaction.atomic():
#                 self.perform_update(serializer)
#         except DRFValidationError as exc:
#             log_validation_error(self, request, exc.detail)
#             return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
#         except IntegrityError as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')
#         except Exception as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')

#         return Response(serializer.data)

#     def destroy(self, request, *args, **kwargs):
#         try:
#             instance = self.get_object()
#             instance.is_deleted = True  # soft delete, matches your original behavior
#             instance.save()
#             return Response(status=status.HTTP_204_NO_CONTENT)
#         except Exception as exc:
#             return self.handle_db_exception(request, exc, table_name='Product')

#     def retrieve(self, request, *args, **kwargs):
#         instance = self.get_object()
#         serializer = self.get_serializer(instance)
#         return Response(serializer.data)

#     def perform_create(self, serializer):
#         serializer.save(created_by=self.request.user)

#     def perform_update(self, serializer):
#         serializer.save(modified_by=self.request.user)


# # log_validation_error was called in your original code but never defined
# # anywhere in the files you shared. ErrorLoggingMixin now provides it as
# # self.log_validation_error(...) — this free function keeps your exact
# # original call signature (log_validation_error(self, request, errors))
# # working without touching every call site.
# def log_validation_error(view, request, errors):
#     view.log_validation_error(request, errors)


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [IsSuperUser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'status','stock_status', 'free_shipping']
    search_fields = ['name', 'sku', 'description']
    ordering_fields = ['price', 'created_at']

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)
    def destroy(self, request, *args, **kwargs):
        try:
            instance = self.get_object()
            self.perform_destroy(instance)
            return Response(status=status.HTTP_204_NO_CONTENT)

        except Exception as exc:
            log_error(request, exc, 500)
            self.log_exception(
                request,
                exc,
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            raise
    def get_queryset(self):
        # return Product.objects.filter(is_deleted=False).prefetch_related('variants', 'images', 'promotions')
        return Product.objects.filter(is_deleted=False)\
            .prefetch_related('variants', 'images', 'promotions')\
            .order_by('-id')

    def retrieve(self, request, *args, **kwargs):
        print("kwargs =", kwargs)
        print("pk =", kwargs.get("pk"))
        queryset = self.get_queryset()
        print("Exists =", queryset.filter(pk=kwargs.get("pk")).exists())
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        # Soft delete: hidden everywhere (is_deleted=True, is_active=False); orders keep the product
        from products.soft_delete import soft_delete
        soft_delete(self.get_object(), request.user)
        security_event("product_deleted", request, severity="INFO", product=kwargs.get("pk"))
        return Response(status=status.HTTP_204_NO_CONTENT)

class PromotionViewSet(viewsets.ModelViewSet):
    serializer_class = PromotionSerializer
    permission_classes = [IsSuperUser]
    
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)

        if not serializer.is_valid():
            log_validation_error(self,request, serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_update(serializer)
        return Response(serializer.data)
    def destroy(self, request, *args, **kwargs):
        try:
            instance = self.get_object()
            self.perform_destroy(instance)
            return Response(status=status.HTTP_204_NO_CONTENT)

        except Exception as exc:
            log_error(request, exc, 500)
            self.log_exception(
                request,
                exc,
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            raise
    def get_queryset(self):
        return Promotion.objects.filter(is_deleted=False)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        # Soft delete implementation
        instance = self.get_object()
        instance.is_deleted = True
        instance.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


def log_validation_error(self, request, errors):
    # Goes through the central logger: request data is sanitised (no files,
    # passwords masked) so logging itself can't crash the request.
    from accounts.error_logging import log_error
    log_error(request, status_code=status.HTTP_400_BAD_REQUEST,
              message=f"Validation error: {errors}", severity="WARNING", once=False)


def log_exception(self, request, exc, status_code):
    from accounts.error_logging import log_error
    log_error(request, exc, status_code)

class AttributeTypesViewSet(viewsets.ModelViewSet):
    serializer_class = AttributeTypesSerializer
    permission_classes = [IsSuperUser]
    
    def get_queryset(self):
        return Attribute_Types.objects.filter(is_deleted=False)
@staff_required
def categories(request):
    from storefront import seo
    from storefront.models import SeoSettings
    s = SeoSettings.get()
    return render(request, "categories/categories.html", {"seo_preview": {
        "title": s.category_title_template, "description": s.category_description_template,
        "site_name": s.site_name, "suffix": s.title_suffix, "default_description": s.default_description,
        "site": seo.site_url()}})

@staff_required
def attributes(request):
    return render(request, "Other/attributes.html")
@staff_required
def brands(request):
    return render(request, "Other/brands.html")

@staff_required
def addProduct(request, product_id =None):
    tax_categories = TaxCategory.objects.filter(is_active=True, is_deleted=False)
    context = { 'tax_categories': tax_categories }
    return render(request, "products/addProduct.html",context)

@staff_required
def editProduct(request):
    return render(request, "products/addProduct.html")
@staff_required
def editProduct(request, id=None):
    return render(request, "products/addProduct.html", {
        "product_id": id
    })

@staff_required
def products(request):
 
    product_qs = Product.objects.filter(is_deleted=False).order_by('-id')
 
    search = request.GET.get('search', '').strip()
    category = request.GET.get('category')
    stock_status = request.GET.get('stock_status')
    status = request.GET.get('status')
 
    if search:
        product_qs = product_qs.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    if category:
        product_qs = product_qs.filter(category__id=category)
    if stock_status:
        product_qs = product_qs.filter(stock_status=stock_status)
    if status:
        product_qs = product_qs.filter(status=status)
 
    context = {
        'products': product_qs.distinct(),
        'categories': Category.objects.filter(is_deleted=False, is_active=True),
        'filters': {
            'search': search, 'category': category,
            'stock_status': stock_status, 'status': status,
        },
    }
    return render(request, 'products/products.html', context)
 

@staff_required
def ProductPreview(request):
    return render(request, "products/ProductPreview.html")

@staff_required
def orders(request):
    return render(request, "orders/Orders.html")

@staff_required
def OrdersByStatus(request, status):
    return render(request, "orders/OrdersByStatus.html",{"status":status})


# views.py

from rest_framework import generics, permissions
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from .serializers import OrderSerializer
from Web.models import OrderSeenLog
from django.db.models import Exists, OuterRef


class OrdersListAPIView(generics.ListAPIView):
    serializer_class = OrderSerializer
    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [IsSuperUser]
    def get_queryset(self):
        user = self.request.user
        seen_log = OrderSeenLog.objects.filter( order=OuterRef('pk'), user=user )
        qs = (Order.objects.filter(is_deleted=False).annotate(is_seen=Exists(seen_log)).order_by("-created_at"))

        status_filter = self.request.GET.get("status")
        payment_filter = self.request.GET.get("payment")
        date_from = self.request.GET.get("from")
        date_to = self.request.GET.get("to")
        search = self.request.GET.get("search")
        print("status_filter ",payment_filter)
        if status_filter and status_filter.lower() != "all":
            qs = qs.filter(status__iexact=status_filter)

        if payment_filter and payment_filter.lower() != "all":
            qs = qs.filter(payment_status__iexact=payment_filter)

        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)

        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        if search:
            qs = qs.filter(order_number__icontains=search)

        return qs

# class OrdersListAPIView(generics.ListCreateAPIView):
#     serializer_class = OrderSerializer
#     authentication_classes = [SessionAuthentication, TokenAuthentication]
#     permission_classes = [permissions.IsAuthenticated]

#     def get_queryset(self):
#         qs = Order.objects.all().order_by("-created_at")

#         # Optional filters
#         status_filter = self.request.data.get("status")
#         payment_filter = self.request.data.get("payment")
#         date_from = self.request.data.get("from")
#         date_to = self.request.data.get("to")
#         search = self.request.data.get("search")

#         if status_filter and status_filter.lower() != "all":
#             qs = qs.filter(status__iexact=status_filter)
#         if payment_filter and payment_filter.lower() != "all":
#             qs = qs.filter(payment_method__iexact=payment_filter)
#         if date_from:
#             qs = qs.filter(created_at__date__gte=date_from)
#         if date_to:
#             qs = qs.filter(created_at__date__lte=date_to)
#         if search:
#             qs = qs.filter(
#                 id__icontains=search
#             )  # or filter by customer name if needed

#         return qs

from rest_framework.generics import RetrieveAPIView, UpdateAPIView
from rest_framework.permissions import IsAuthenticated
from Web.models import Order,OrderSeenLog
from .serializers import OrderDetailSerializer
from django.utils import timezone


class OrderDetailAPIView(RetrieveAPIView):
    queryset = Order.objects.select_related(
        "user",
        "shipping_address",
        "billing_address"
    ).prefetch_related(
        "items",
        "items__product",
        "items__variant",
        "requests",
    )
    serializer_class = OrderDetailSerializer
    permission_classes = [IsSuperUser]

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        order = self.get_object()
        user = request.user
        log, created = OrderSeenLog.objects.get_or_create(
            order=order,
            user=user,
            defaults={
                "is_seen_by_admin": True,
                "created_at": timezone.now()
            }
        )

        # If log exists but not marked as seen, update it
        if not created and not log.is_seen_by_admin:
            log.is_seen_by_admin = True
            log.save(update_fields=["is_seen_by_admin"])

        return response

class OrderUpdateStatusAPIView(UpdateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderDetailSerializer
    permission_classes = [IsSuperUser]

    def patch(self, request, *args, **kwargs):
        order = self.get_object()

        old_status = order.status

        order.status = request.data.get(
            "status",
            order.status
        )

        order.payment_status = request.data.get(
            "payment_status",
            order.payment_status
        )

        # Convert empty tracking number to NULL
        if "tracking_number" in request.data:
            tracking_number = (
                request.data.get("tracking_number") or ""
            ).strip()

            order.tracking_number = (
                tracking_number if tracking_number else None
            )

        order.save()

        # Create notification only when status actually changes
        if order.status != old_status:
            message_text = (
                f"Your Order #{order.order_number} status "
                f"has been changed to {order.status}"
            )

            notification = Notification.objects.create(
                title=f"Order has been {order.status}",
                message=message_text,
                notification_type="order_status",
                is_general=False,
                is_active=True,
                order=order
            )

            NotificationRecipient.objects.create(
                notification=notification,
                user=order.user,
                is_read=False
            )

        return Response({
            "message": "Order updated successfully"
        })
# views.py
from Web.models import SupportTicket

@staff_required
def support_ticket_list_view(request):
    tickets = SupportTicket.objects.all().order_by("-created_at")
    return render(request, "Other/support_ticket_list.html", {"tickets": tickets})





from django.db import transaction
from rest_framework.permissions import IsAdminUser
from rest_framework.generics import UpdateAPIView
from Web.models import OrderRequest,OrderRequestComment,UserWalletTransaction,UserWallet,Notification,NotificationRecipient

from django.db import transaction

class AdminOrderRequestUpdateAPIView(UpdateAPIView):
    queryset = OrderRequest.objects.select_related("order", "order__user")
    serializer_class = AdminOrderRequestUpdateSerializer
    permission_classes = [IsSuperUser]
    
    @transaction.atomic
    def perform_update(self, serializer):

        instance = serializer.save()
        comment_text = serializer.validated_data.get("comment", "")

        # ✅ Save Status History
        OrderRequestComment.objects.create(
            request=instance,
            user=self.request.user,
            status=instance.status,
            is_admin=True,
            comment=comment_text
        )

        order = instance.order
        user = order.user
        # Only apply business logic when approved
        if instance.status != "approved":

            # 🔔 Notify User (Rejected Case)
            notification = Notification.objects.create(
                title="Order Request Rejected",
                message=f"Your {instance.request_type} request for Order #{order.order_number} was rejected.",
                notification_type="order_request",
                is_general=False,
                is_active=True,
                order=order
            )

            NotificationRecipient.objects.create(
                notification=notification,
                user=order.user,
                is_read=False
            )
            return


        # ================= CANCEL =================
        if instance.request_type == "cancel":
            order.status = "cancelled"
            order.save()
            message_text = f"Your cancel request for Order #{order.order_number} has been approved."

        # ================= RETURN =================
        elif instance.request_type == "return":

            # Prevent double refund
            if UserWalletTransaction.objects.filter(order=order).exists():
                return

            order.status = "returned"
            order.save()


            wallet, _ = UserWallet.objects.get_or_create(user=user)

            wallet.balance += order.total_amount
            wallet.save()

            UserWalletTransaction.objects.create(
                user=user,
                wallet=wallet,
                transaction_type="credit",
                amount=order.total_amount,
                description=f"Refund for Order #{order.order_number}",
                order=order
            )
            message_text = (
                f"Your return request for Order #{order.order_number} "
                f"has been approved. Amount refunded to wallet."
            )
        notification = Notification.objects.create(
            title="Order Request Approved",
            message=message_text,
            notification_type="order_request",
            is_general=False,
            is_active=True,
            order=order
        )

        NotificationRecipient.objects.create(
            notification=notification,
            user=order.user,
            is_read=False
        )

from rest_framework.generics import ListAPIView
from .serializers import AdminProductReviewSerializer
class AdminReviewListAPIView(ListAPIView):
    queryset = ProductReview.objects.select_related("product", "user")
    serializer_class = AdminProductReviewSerializer
    permission_classes = [IsSuperUser]


class AdminReviewUpdateAPIView(UpdateAPIView):
    queryset = ProductReview.objects.all()
    serializer_class = AdminProductReviewSerializer
    permission_classes = [IsSuperUser]
@staff_required
def admin_reviews_page(request):
    return render(request, "products/admin_reviews.html")

from django.db.models import Count

@staff_required
def wishlist_page(request):
    wishlist_items = (Wishlist.objects
                      .filter(user=request.user)
                      .select_related("product")
                      .values("product__id", "product__name", "product__price", "product__images")
                      .annotate(quantity=Count("product"))
                      .order_by("product__name"))

    # Calculate subtotal for each item
    for item in wishlist_items:
        item['subtotal'] = item['product__price'] * item['quantity']

    # Total price
    total_price = sum(item['subtotal'] for item in wishlist_items)

    return render(request, "products/wishlist.html", {
        "wishlist_items": wishlist_items,
        "total_price": total_price,
    })


from .serializers import PromotionsSerializer

class PromotionsViewSet(viewsets.ModelViewSet):
    queryset = Promotion.objects.all()
    serializer_class = PromotionsSerializer
    permission_classes = [IsSuperUser]



@staff_required
def promotions_page(request):
    return render(request, "promotions/promotions.html")
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST


@staff_required
def toggle_promotion_status(request, promo_id):
    if not request.user.is_staff:
        return HttpResponseForbidden("Staff only.")

    promo = get_object_or_404(Promotion, id=promo_id)
    promo.is_active = not promo.is_active
    promo.save(update_fields=["is_active"])

    return JsonResponse({
        "success": True,
        "is_active": promo.is_active,
    })
@staff_required
def inventory_page(request):
    return render(request, "Inventory/Inventory.html")

from .models import ProductVariantInventory
from .serializers import ProductVariantInventorySerializer

class VariantInventoryViewSet(viewsets.ModelViewSet):

    queryset = ProductVariantInventory.objects.select_related(
        "variant",
        "variant__product"
    )

    serializer_class = ProductVariantInventorySerializer
    permission_classes = [IsSuperUser]


    def create(self, request, *args, **kwargs):

        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        self.perform_create(serializer)

        return Response(serializer.data, status=201)


    def partial_update(self, request, *args, **kwargs):

        instance = self.get_object()

        serializer = self.get_serializer(
            instance,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        self.perform_update(serializer)

        return Response(serializer.data)



from rest_framework import viewsets, permissions
from .models import ProductVariant
from .serializers import ProductVariant2Serializer


class ProductVariantViewSet(viewsets.ModelViewSet):

    queryset = ProductVariant.objects.select_related('product')
    serializer_class = ProductVariant2Serializer
    permission_classes = [IsSuperUser]


    def create(self, request, *args, **kwargs):

        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        self.perform_create(serializer)

        return Response(serializer.data, status=201)


    def partial_update(self, request, *args, **kwargs):

        instance = self.get_object()

        serializer = self.get_serializer(
            instance,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        self.perform_update(serializer)

        return Response(serializer.data)


from .models import Picture
from .serializers import PictureSerializer
class PictureViewSet(viewsets.ModelViewSet):
    serializer_class = PictureSerializer
    permission_classes = [IsSuperUser]
 
    def get_queryset(self):
        qs = Picture.objects.all().order_by('sort_order', '-created_at')
 
        picture_type = self.request.query_params.get('picture_type')
        is_active = self.request.query_params.get('is_active')
 
        if picture_type:
            qs = qs.filter(picture_type=picture_type)
        if is_active in ('true', '1'):
            qs = qs.filter(is_active=True)
        return qs

@staff_required
def picture_page(request):
    return render(request, "Other/pictures.html")



# views.py
@staff_required
def wish_to_buy_admin(request):
    return render(request, "Other/wish_to_buy.html")

# views.py
from django.http import JsonResponse
from Web.models import WishToBuy
@staff_required
def wish_to_buy_list(request):
    data = []

    queryset = WishToBuy.objects.select_related("user", "product", "variant").order_by("-created_at")

    for obj in queryset:
        data.append({
            "id": obj.id,
            "user": obj.user.full_name,
            "product": obj.product.name if obj.product else "",
            "variant": str(obj.variant.name) if obj.variant else "-",
            "date": obj.created_at.strftime("%Y-%m-%d %H:%M"),
        })

    return JsonResponse(data, safe=False)


from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from UserPanel.forms import WithdrawalForm
from Web.models import UserWallet, WithdrawalRequest
from UserPanel.services import (create_withdrawal, approve_withdrawal,
                       reject_withdrawal, MIN_WITHDRAWAL)

# ---------- ADMIN SIDE ----------
@staff_member_required
def admin_withdrawal_list(request):
    status = request.GET.get("status", "pending")
    qs = WithdrawalRequest.objects.select_related("user", "processed_by")
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    from payments.models import PayoutMethod
    methods = {m.code: m for m in PayoutMethod.objects.all()}
    for w in page:
        pm = methods.get(w.method)
        w.automatic = bool(pm and pm.automatic)
        w.provider_label = pm.get_provider_display() if pm and pm.automatic else "Manual transfer"
    return render(request, "Other/withdrawal_list.html", {
        "withdrawals": page, "selected_status": status,
        "status_choices": WithdrawalRequest.STATUS,
    })
@staff_member_required
def admin_withdrawal_history(request, pk):
    w = get_object_or_404(
        WithdrawalRequest.objects.select_related("user", "wallet"), pk=pk)

    txns = (w.wallet.transactions
            .select_related("order")
            .order_by("-created_at")[:50])

    return JsonResponse({
        "user": w.user.email,
        "balance": str(w.wallet.balance),
        "transactions": [{
            "type": t.transaction_type,
            "amount": str(t.amount),
            "description": t.description or "",
            "order": t.order.order_number if t.order else "",
            "date": timezone.localtime(t.created_at).strftime("%b %d, %Y %H:%M"),
        } for t in txns],
    })

@staff_member_required
@require_POST
def admin_withdrawal_approve(request, pk):
    ok, msg = approve_withdrawal(pk, request.user, reference=request.POST.get("reference", ""),
                                 note=request.POST.get("note", ""))
    (messages.success if ok else messages.error)(request, msg)
    return redirect("admin-withdrawals")


@staff_member_required
@require_POST
def admin_withdrawal_reject(request, pk):
    ok, msg = reject_withdrawal(pk, request.user, request.POST.get("note", ""))
    (messages.success if ok else messages.error)(request, msg)
    return redirect("admin-withdrawals")

import json
 
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.db import transaction
from django.db.models import Q
 
from .models import Product, Category, ProductVariant, ProductVariantOption, ProductImage, Promotion, Tag
from .forms import (
    ProductForm, ProductVariantForm, ProductImageForm, PromotionForm, SizeChartForm, TagAddForm,
)
 
 
# ---------------------------------------------------------------------------
# Product list
# ---------------------------------------------------------------------------
@staff_required
def product_list(request):
    products = Product.objects.filter(is_deleted=False).order_by('-id')
 
    search = request.GET.get('search', '').strip()
    category = request.GET.get('category')
    stock_status = request.GET.get('stock_status')
    status = request.GET.get('status')
 
    if search:
        products = products.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    if category:
        products = products.filter(category__id=category)
    if stock_status:
        products = products.filter(stock_status=stock_status)
    if status:
        products = products.filter(status=status)
 
    context = {
        'products': products.distinct(),
        'categories': Category.objects.filter(is_deleted=False, is_active=True),
        'filters': {
            'search': search, 'category': category,
            'stock_status': stock_status, 'status': status,
        },
    }
    return render(request, 'products/products.html', context)
 
 
# ---------------------------------------------------------------------------
# Product add / edit (core fields only)
# ---------------------------------------------------------------------------
@staff_required
def product_form_view(request, pk=None):
    product = get_object_or_404(Product, pk=pk, is_deleted=False) if pk else None
 
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            instance = form.save(commit=False)
            if product is None:
                instance.created_by = request.user
            else:
                instance.modified_by = request.user
            instance.save()
            form.save_m2m()
            messages.success(request, f"Product '{instance.name}' saved successfully.")
            return redirect('product_edit', pk=instance.pk)
        messages.error(request, "Please fix the errors highlighted below.")
    else:
        form = ProductForm(instance=product)
 
    context = {
        'form': form,
        'product': product,
        'variants': (product.variants.filter(is_deleted=False, is_active=True).order_by('id')
                     if product else []),
        'variant_options': (product.variant_options.filter(is_deleted=False).order_by('id')
                            if product else []),
    }
    return render(request, 'products/product_form.html', context)
 
from django.http import JsonResponse
from django.template.loader import render_to_string

@staff_required
def size_chart_form_view(request, pk=None):
    chart = get_object_or_404(SizeChart, pk=pk, is_deleted=False) if pk else None
    form = SizeChartForm(request.POST or None, instance=chart)

    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        if chart is None:
            obj.created_by = request.user
        else:
            obj.modified_by = request.user
        obj.save()
        return JsonResponse({'success': True, 'size_chart': {'id': obj.pk, 'name': obj.name}})

    html = render_to_string('products/partials/size_chart_form.html',
                            {'form': form, 'chart': chart}, request=request)
    return JsonResponse({'success': False, 'html': html})
# ---------------------------------------------------------------------------
# Shared helper: modal add/edit views all follow the same GET/POST shape:
#   GET  -> return {"html": "<form partial>"}                (to fill the modal)
#   POST (invalid) -> return {"success": false, "html": "..."} (re-render with errors)
#   POST (valid)   -> return {"success": true, "message": "..."} (JS closes + reloads)
# ---------------------------------------------------------------------------
 
@staff_required
def variant_add_modal(request, product_id):
    """Returns the multi-variant builder partial (option groups -> generated
    combination table). Saving happens via variant_bulk_create, not here."""
    product = get_object_or_404(Product, pk=product_id)
    if product.is_simple:
        return JsonResponse(
            {'html': '<div class="alert alert-info m-3">A simple product has a single default variant, '
                     'which is created automatically. Variants cannot be added.</div>'}
        )
    html = render_to_string(
        'products/partials/variant_form.html',
        {'product': product, 'mode': 'add'}, request=request,
    )
    return JsonResponse({'html': html})
 
 
@staff_required
def variant_edit_modal(request, product_id, variant_id):
    product = get_object_or_404(Product, pk=product_id)
    variant = get_object_or_404(ProductVariant, pk=variant_id, product=product, is_deleted=False)
 
    if request.method == 'POST':
        form = ProductVariantForm(request.POST, instance=variant, product=product)
        if form.is_valid():
            instance = form.save(commit=False)
            instance.product = product
            instance.modified_by = request.user
            # primary image = first selected (keeps the old FK in sync)
            selected = form.cleaned_data['images']
            instance.image = selected.first()
            instance.save()
            form.save_m2m()                                   # saves the `images` M2M
            form.save_color_codes(user=request.user)
            product.sync_stock_from_variants()
            return JsonResponse({'success': True, 'message': 'Variant saved successfully.'})
        html = render_to_string(
            'products/partials/variant_form.html',
            {'form': form, 'product': product, 'variant': variant, 'mode': 'edit'}, request=request,
        )
        return JsonResponse({'success': False, 'html': html})
 
    form = ProductVariantForm(instance=variant, product=product)
    html = render_to_string(
        'products/partials/variant_form.html',
        {'form': form, 'product': product, 'variant': variant, 'mode': 'edit'}, request=request,
    )
    return JsonResponse({'html': html})

@staff_required
@require_POST
def variant_delete(request, product_id, variant_id):
    variant = get_object_or_404(ProductVariant, pk=variant_id, product_id=product_id, is_deleted=False)
    if variant.product.is_simple:
        messages.error(request, "A simple product's default variant cannot be deleted.")
        return redirect('product_edit', pk=product_id)
    ProductVariant.objects.filter(product_id=product_id, pk=variant_id).update(
                        is_deleted=True,is_active=False, modified_at=timezone.now(), modified_by=request.user)
    messages.success(request, "Variant deleted.")
    return redirect('product_edit', pk=product_id)

import json
from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render

# from .models import Product, ProductVariant, ProductImage, ProductVariantOption
# If VARIANT_NAME_SEP already exists in your models, import it instead of redefining.
# It MUST match the separator the add builder uses (combo.join(' / ')).
VARIANT_NAME_SEP = ' / '

BULK_EDIT_TEMPLATE = 'products/partials/variant_bulk_edit_form.html'   # adjust to your templates path


def _option_groups(product):
    """Rebuild the option groups ("Color": Red,Blue ...) from the ProductVariantOption rows.
    The add view stores ONE row per value (option=value, value=color code), so rows are
    grouped by option_name, in creation order. Comma-separated rows are handled too."""
    groups = OrderedDict()
    for opt in ProductVariantOption.objects.filter(product=product, is_deleted=False).order_by('id'):
        group = groups.setdefault(opt.option_name, {'name': opt.option_name, 'options': [], 'colors': []})
        labels = opt.get_options_list()
        colors = opt.get_values_list()
        for i, label in enumerate(labels):
            group['options'].append(label)
            group['colors'].append(colors[i] if i < len(colors) else '')
    result = []
    for g in groups.values():
        # only colour groups carry colour codes
        if 'color' not in g['name'].lower() or not any(g['colors']):
            g['colors'] = []
        result.append(g)
    return result


def _variant_rows(product):
    rows = []
    qs = (ProductVariant.objects
            .filter(product=product, is_deleted=False, is_active=True)
            .select_related('image').order_by('id'))    
    for v in qs:
        image_url = ''
        if v.image_id and v.image and v.image.image:
            image_url = v.image.image.url
        rows.append({
            'id': v.pk,
            'name': v.name,
            'sku': v.sku,
            'price': str(v.price),
            'stock': v.stock_quantity,
            'image_url': image_url,
        })
    return rows

from django.template.loader import render_to_string

@staff_required
def variant_bulk_edit_modal(request, product_id):
    """GET  -> renders the bulk-edit form (option inputs + variants table) for the modal.
    POST -> saves everything (updates, creates, deletes, option definitions) atomically."""
    product = get_object_or_404(Product, pk=product_id)

    if product.is_simple:
        msg = 'A simple product has one default variant. Variants cannot be bulk edited.'
        if request.method == 'POST':
            return JsonResponse({'success': False, 'message': msg})
        return HttpResponse(f'<div class="alert alert-warning mb-0">{msg}</div>')

    if request.method != 'POST':
        html = render_to_string(BULK_EDIT_TEMPLATE, {
            'product': product,
            'initial_options_json': json.dumps(_option_groups(product)),
            'initial_variants_json': json.dumps(_variant_rows(product)),
        }, request=request)
        return JsonResponse({'success': True, 'html': html})

    # ------------------------------ POST ------------------------------
    try:
        variants_data = json.loads(request.POST.get('variants') or '[]')
        raw_options = request.POST.get('options')
        options_data = json.loads(raw_options) if raw_options else None
        deleted_ids = [int(i) for i in json.loads(request.POST.get('deleted_ids') or '[]')]
    except (json.JSONDecodeError, TypeError, ValueError):
        return JsonResponse({'success': False, 'message': 'Variant data was malformed. Please try again.'})

    if not variants_data:
        return JsonResponse({'success': False, 'message': 'There are no variants to save.'})

    # ---- Validate every row up front: save everything or nothing ----
    errors = []
    seen_skus = set()
    row_ids = []
    for index, variant_data in enumerate(variants_data, start=1):
        try:
            vid = int(variant_data['id']) if variant_data.get('id') not in (None, '') else None
        except (TypeError, ValueError):
            vid = None
            errors.append(f"Row {index}: invalid variant id.")
        row_ids.append(vid)

        sku = (variant_data.get('sku') or '').strip()
        if not sku:
            errors.append(f"Row {index}: SKU is required.")
        elif sku in seen_skus:
            errors.append(f"Row {index}: SKU '{sku}' is duplicated in this batch.")
        elif ProductVariant.objects.filter(sku=sku).exclude(pk=vid).exists():
            errors.append(f"Row {index}: SKU '{sku}' already exists.")
        seen_skus.add(sku)

        price = variant_data.get('price')
        if price in (None, ''):
            errors.append(f"Row {index}: Price is required.")
        else:
            try:
                Decimal(str(price))
            except InvalidOperation:
                errors.append(f"Row {index}: Price is not a valid number.")

    submitted_ids = {i for i in row_ids if i is not None}
    existing = {v.pk: v for v in ProductVariant.objects.filter(
        product=product, pk__in=submitted_ids, is_deleted=False)}
    for index, vid in enumerate(row_ids, start=1):
        if vid is not None and vid not in existing:
            errors.append(f"Row {index}: variant no longer exists for this product. Reload and try again.")

    if errors:
        return JsonResponse({'success': False, 'message': ' '.join(errors)})

    deleted_ids = [i for i in deleted_ids if i not in submitted_ids]
    created = updated = 0

    try:
        with transaction.atomic():
            # 1) variants whose option values were removed
            if deleted_ids:
                soft_delete_variants(product, deleted_ids, request.user)

            # 2) update existing + create new
            for index, variant_data in enumerate(variants_data):
                vid = row_ids[index]
                if vid is not None:
                    variant = existing[vid]
                    variant.name = variant_data.get('name', '')
                    variant.sku = variant_data.get('sku').strip()
                    variant.price = variant_data.get('price') or 0
                    variant.stock_quantity = variant_data.get('stock_quantity') or 0
                    if hasattr(variant, 'updated_by'):
                        variant.updated_by = request.user
                    updated += 1
                else:
                    variant = ProductVariant(
                        product=product,
                        name=variant_data.get('name', ''),
                        sku=variant_data.get('sku').strip(),
                        price=variant_data.get('price') or 0,
                        stock_quantity=variant_data.get('stock_quantity') or 0,
                        created_by=request.user,
                    )
                    created += 1

                image_file = request.FILES.get(f'variants[{index}][image]')
                if image_file:
                    variant.image = ProductImage.objects.create(
                        product=product, image=image_file, created_by=request.user,
                    )
                variant.save()
                

            # 3) replace the option definitions (only when the client sent them)
            if options_data is not None:
                soft_delete_options(product, request.user)      # was .delete()
                for item in options_data:
                    option_name = item.get('option_name')
                    option_values = item.get('option', [])
                    color_values = item.get('value', [])
                    if not option_name or not option_values:
                        continue
                    for i, value in enumerate(option_values):
                        color_code = (color_values[i] if option_name.lower() == 'color'
                                      and i < len(color_values) else None)
                        ProductVariantOption.objects.create(
                            product=product,
                            option_name=option_name,
                            option=value,
                            value=color_code,
                            created_by=request.user,
                        )

            product.sync_stock_from_variants()
            refresh_option_links(product)
    except ProtectedError:
        return JsonResponse({
            'success': False,
            'message': 'Some removed variants are referenced by other records (e.g. orders) and cannot be deleted.',
        })

    return JsonResponse({
        'success': True,
        'message': f'{updated} updated, {created} created, {len(deleted_ids)} deleted.',
    })
 
@staff_required
def variant_bulk_create(request, product_id):
    """Saves every row generated by the variant-combination builder (name/options ->
    cartesian product table) in one go, plus the ProductVariantOption definitions
    they were built from. Mirrors the old DRF create() logic, minus DRF."""
    product = get_object_or_404(Product, pk=product_id)
 
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'Invalid request method.'}, status=405)

    if product.is_simple:
        return JsonResponse({
            'success': False,
            'message': 'A simple product has one default variant (created automatically). Variants cannot be added.',
        })
 
    raw_variants = request.POST.get('variants')
    raw_options = request.POST.get('options')
    print(" raw_variants ",raw_variants)
    print("raw_options ",raw_options)
    if not raw_variants:
        return JsonResponse({
            'success': False,
            'message': 'No variants were generated. Add at least one variant option and click "Add Variant" first.',
        })
 
    try:
        variants_data = json.loads(raw_variants)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({'success': False, 'message': 'Variant data was malformed. Please try again.'})
 
    if not variants_data:
        return JsonResponse({
            'success': False,
            'message': 'No variants were generated. Add at least one variant option and click "Add Variant" first.',
        })
 
    options_data = []
    if raw_options:
        try:
            options_data = json.loads(raw_options)
        except (json.JSONDecodeError, TypeError):
            return JsonResponse({'success': False, 'message': 'Variant option data was malformed. Please try again.'})
 
    # ---- Validate every row up front so we either save everything or nothing ----
    errors = []
    seen_skus = set()
    for index, variant_data in enumerate(variants_data, start=1):
        sku = (variant_data.get('sku') or '').strip()
        price = variant_data.get('price')
 
        if not sku:
            errors.append(f"Row {index}: SKU is required.")
        elif sku in seen_skus:
            errors.append(f"Row {index}: SKU '{sku}' is duplicated in this batch.")
        elif ProductVariant.objects.filter(sku=sku, is_deleted=False).exclude(pk=vid).exists():
            errors.append(f"Row {index}: SKU '{sku}' already exists.")
        seen_skus.add(sku)
 
        if price in (None, ''):
            errors.append(f"Row {index}: Price is required.")
 
    if errors:
        return JsonResponse({'success': False, 'message': ' '.join(errors)})
 
    with transaction.atomic():
        created_variants = []
        for index, variant_data in enumerate(variants_data):
            variant = ProductVariant.objects.create(
                product=product,
                name=variant_data.get('name', ''),
                sku=variant_data.get('sku'),
                price=variant_data.get('price') or 0,
                stock_quantity=variant_data.get('stock_quantity') or 0,
                created_by=request.user,
            )
            image_file = request.FILES.get(f'variants[{index}][image]')
            if image_file:
                product_image = ProductImage.objects.create(
                    product=product, image=image_file, created_by=request.user,
                )
                variant.image = product_image
                variant.save()
            created_variants.append(variant)
            product.sync_stock_from_variants()
 
        for item in options_data:
            option_name = item.get('option_name')
            option_values = item.get('option', [])
            color_values = item.get('value', [])
            if not option_name or not option_values:
                continue
            for i, value in enumerate(option_values):
                color_code = color_values[i] if option_name.lower() == 'color' and i < len(color_values) else None
                ProductVariantOption.objects.create(
                    product=product,
                    option_name=option_name,
                    option=value,
                    value=color_code,
                    created_by=request.user,
                )
 
    return JsonResponse({
        'success': True,
        'message': f'{len(created_variants)} variant(s) created successfully.',
    })
@staff_required
def image_modal(request, product_id):
    product = get_object_or_404(
        Product,
        pk=product_id
    )

    if request.method == "POST":

        form = ProductImageForm(
            request.POST,
            request.FILES
        )

        # Get ALL uploaded images
        images = request.FILES.getlist("image")

        if not images:

            return JsonResponse({
                "success": False,
                "message": "Please select at least one image."
            }, status=400)


        if form.is_valid():

            uploaded_images = []

        
            for index, image in enumerate(images):

                instance = ProductImage()

                instance.product = product
                instance.image = image
                instance.alt_text = form.cleaned_data.get(
                    "alt_text",
                    ""
                )
                instance.created_by = request.user

                if (
                    form.cleaned_data.get("is_primary")
                    and index == 0
                ):

                    instance.is_primary = True

                else:

                    instance.is_primary = False

                instance.save()

                uploaded_images.append(
                    instance.id
                )


            return JsonResponse({

                "success": True,

                "message":
                    f"{len(uploaded_images)} image(s) uploaded successfully.",

                "image_ids":
                    uploaded_images

            })


        html = render_to_string(

            "products/partials/image_form.html",

            {
                "form": form,
                "product": product,
            },

            request=request,
        )


        return JsonResponse({

            "success": False,

            "message":
                "Please correct the errors below.",

            "html":
                html

        }, status=400)

    form = ProductImageForm()


    html = render_to_string(

        "products/partials/image_form.html",

        {
            "form": form,
            "product": product,
        },

        request=request,
    )


    return JsonResponse({

        "success": True,

        "html": html

    })


 
@staff_required
@require_POST
def image_delete(request, product_id, image_id):
    image = get_object_or_404(ProductImage, pk=image_id, product_id=product_id)
    image.delete()
    messages.success(request, "Image removed.")
    return redirect('product_edit', pk=product_id)
 
@staff_required
def promotion_modal(request, product_id, promotion_id=None):

    product = get_object_or_404(
        Product,
        pk=product_id
    )

    promotion = (
        get_object_or_404(
            Promotion,
            pk=promotion_id,
            products=product
        )
        if promotion_id
        else None
    )

    if request.method == "POST":

        form = PromotionForm(
            request.POST,
            instance=promotion
        )

        if form.is_valid():

            instance = form.save(commit=False)

            if promotion is None:
                instance.created_by = request.user

            instance.modified_by = request.user

            instance.save()

            instance.products.add(product)

            return JsonResponse({
                "success": True,
                "message": "Promotion saved successfully.",
                "promotion_id": instance.id
            })

        html = render_to_string(
            "products/partials/promotion_form.html",
            {
                "form": form,
                "product": product,
                "promotion": promotion
            },
            request=request
        )

        return JsonResponse(
            {
                "success": False,
                "message": "Please correct the errors below.",
                "html": html
            },
            status=400
        )

    form = PromotionForm(
        instance=promotion
    )

    html = render_to_string(
        "products/partials/promotion_form.html",
        {
            "form": form,
            "product": product,
            "promotion": promotion
        },
        request=request
    )

    return JsonResponse({
        "success": True,
        "html": html
    })
 
@staff_required
@require_POST
def promotion_delete(request, product_id, promotion_id):
    promotion = get_object_or_404(Promotion, pk=promotion_id, products__id=product_id)
    promotion.products.remove(product_id)
    messages.success(request, "Promotion removed from this product.")
    return redirect('product_edit', pk=product_id)
 
@staff_required
def tag_modal(request, product_id):

    product = get_object_or_404(
        Product,
        pk=product_id
    )

    if request.method == "POST":

        form = TagAddForm(request.POST)

        if form.is_valid():

            name = form.cleaned_data["tag_name"].strip()

            tag, created = Tag.objects.get_or_create(
                name=name
            )

            product.tags.add(tag)

            return JsonResponse({
                "success": True,
                "message": f"Tag '{name}' added successfully.",
                "tag_id": tag.id,
                "tag_name": tag.name
            })

        html = render_to_string(
            "products/partials/tag_form.html",
            {
                "form": form,
                "product": product
            },
            request=request
        )

        return JsonResponse(
            {
                "success": False,
                "message": "Please correct the errors.",
                "html": html
            },
            status=400
        )

    form = TagAddForm()

    html = render_to_string(
        "products/partials/tag_form.html",
        {
            "form": form,
            "product": product
        },
        request=request
    )

    return JsonResponse({
        "success": True,
        "html": html
    })
 
@staff_required
@require_POST
def tag_remove(request, product_id, tag_id):
    product = get_object_or_404(Product, pk=product_id)
    product.tags.remove(tag_id)
    messages.success(request, "Tag removed.")
    return redirect('product_edit', pk=product_id)

from rest_framework import parsers, permissions, viewsets

from UserPanel.models import BlogCategory, BlogPost
from .serializers import BlogCategorySerializer, BlogPostSerializer


class IsAdminOrStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        from accounts import rbac
        return rbac.allowed(request.user, request.path, request.method)


class BlogCategoryViewSet(viewsets.ModelViewSet):
    queryset = BlogCategory.objects.all().order_by("name")
    serializer_class = BlogCategorySerializer
    permission_classes = [IsAdminOrStaff]


class BlogPostViewSet(viewsets.ModelViewSet):
    queryset = (
        BlogPost.objects.all()
        .select_related("category", "author")
        .prefetch_related("tags")
        .order_by("-created_at")
    )
    serializer_class = BlogPostSerializer
    permission_classes = [IsAdminOrStaff]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]


def Blog_post(request):
    return render(request, "Other/BlogPostsAdmin.html")



import json
 
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Max
 
from UserPanel.models import DEFAULT_TOPBAR_ITEMS, TopbarItem
from UserPanel.forms import TopbarItemForm  

manager_required = user_passes_test(
    lambda u: u.is_active and u.is_staff,
    login_url="login",
)
 
 
# ---------------------------------------------------------------------------
# Public side: makes the bar available to EVERY page
# ---------------------------------------------------------------------------
def topbar_context(request):
    """Context processor: {{ topbar_left }} and {{ topbar_right }} in every template."""
    items = list(TopbarItem.objects.filter(is_active=True))   # already ordered by side, order
    return {
        "topbar_left": [i for i in items if i.side == "left"],
        "topbar_right": [i for i in items if i.side == "right"],
    }
 
 
# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _item_dict(i):
    return {
        "id": i.id,
        "side": i.side,
        "kind": i.kind,
        "label": i.label,
        "icon": i.icon,
        "href": i.href,
        "open_in_new_tab": i.open_in_new_tab,
        "visible_from": i.visible_from,
        "is_active": i.is_active,
    }
 
 
def _json_body(request):
    try:
        data = json.loads(request.body or "{}")
        return data if isinstance(data, dict) else None
    except ValueError:
        return None
 
 
def _bad_request(message="Invalid request."):
    return JsonResponse({"success": False, "message": message}, status=400)
 
 
# ---------------------------------------------------------------------------
# Editor
# ---------------------------------------------------------------------------
@manager_required
def topbar_manage(request):
    items = list(TopbarItem.objects.all())          # includes hidden (inactive) items
    left = [i for i in items if i.side == "left"]
    right = [i for i in items if i.side == "right"]
 
    return render(request, "topbar/manage_topbar.html", {
        "columns": [
            ("left", "Left side", left),
            ("right", "Right side", right),
        ],
        "has_items": bool(items),
        "items_json": [_item_dict(i) for i in items],
        "sides": TopbarItem.SIDE_CHOICES,
        "kinds": TopbarItem.KIND_CHOICES,
        "visibilities": TopbarItem.VISIBLE_CHOICES,
    })
 
 
@manager_required
@require_POST
def topbar_save(request):
    """Create (no id) or update (id) an item."""
    data = _json_body(request)
    if data is None:
        return _bad_request()
 
    instance = None
    if data.get("id"):
        instance = get_object_or_404(TopbarItem, pk=data["id"])
 
    form = TopbarItemForm(data, instance=instance)
    if not form.is_valid():
        return JsonResponse(
            {
                "success": False,
                "errors": {
                    field: [str(e) for e in errs] for field, errs in form.errors.items()
                },
            },
            status=400,
        )
 
    item = form.save(commit=False)
    if instance is None:                            # new items go to the end of their side
        last = TopbarItem.objects.filter(side=item.side).aggregate(m=Max("order"))["m"]
        item.order = 0 if last is None else last + 1
    item.save()
 
    return JsonResponse({"success": True, "item": _item_dict(item)})
 
 
@manager_required
@require_POST
def topbar_delete(request, pk):
    get_object_or_404(TopbarItem, pk=pk).delete()
    return JsonResponse({"success": True})
 
 
@manager_required
@require_POST
def topbar_toggle(request, pk):
    item = get_object_or_404(TopbarItem, pk=pk)
    item.is_active = not item.is_active
    item.save(update_fields=["is_active", "updated_at"])
    return JsonResponse({"success": True, "is_active": item.is_active})
 
 
@manager_required
@require_POST
def topbar_reorder(request):
    """Body: {"left": [ids in order], "right": [ids in order]}. Moving an id to the other list moves the item."""
    data = _json_body(request)
    if data is None:
        return _bad_request()
 
    try:
        columns = {
            side: [int(pk) for pk in data.get(side, [])]
            for side in ("left", "right")
        }
    except (TypeError, ValueError):
        return _bad_request()
 
    with transaction.atomic():
        for side, ids in columns.items():
            for position, pk in enumerate(ids):
                TopbarItem.objects.filter(pk=pk).update(side=side, order=position)
 
    return JsonResponse({"success": True})
 
 
@manager_required
@require_POST
def topbar_seed(request):
    """One click: create the bar exactly as it was before it became editable."""
    if TopbarItem.objects.exists():
        return _bad_request("The topbar already has items.")
 
    counters = {"left": 0, "right": 0}
    rows = []
    for spec in DEFAULT_TOPBAR_ITEMS:
        rows.append(TopbarItem(order=counters[spec["side"]], **spec))
        counters[spec["side"]] += 1
    TopbarItem.objects.bulk_create(rows)
 
    return JsonResponse({"success": True})
 
 


@require_POST
def admin_order_delete(request, pk):
    """Admin > Orders > Delete: soft delete (is_deleted=True, is_active=False).
    Stock is not changed: cancel the order first if its items should go back on sale."""
    from django.http import JsonResponse

    from products.soft_delete import soft_delete
    order = get_object_or_404(Order, pk=pk, is_deleted=False)
    soft_delete(order, request.user)
    security_event("order_deleted", request, severity="WARNING", order=order.order_number)
    return JsonResponse({"success": True})
