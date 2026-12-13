from itertools import product

from django.db import models
from django.conf import settings
from django.utils.text import slugify
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.utils import timezone

from .seo_fields import SeoExtra, SeoFields

# class Category(models.Model):
#     name = models.CharField(max_length=100, unique=True)
#     is_active = models.BooleanField(default=True)
#     is_deleted = models.BooleanField(default=False)
    
#     created_at = models.DateTimeField(auto_now_add=True)
#     created_by = models.ForeignKey(
#         settings.AUTH_USER_MODEL, 
#         on_delete=models.SET_NULL, 
#         null=True, 
#         related_name='categories'
#     )

#     def __str__(self):
#         return self.name

#     class Meta:
#         verbose_name_plural = "Categories"


def unique_slug(model, name, pk=None, field="slug", fallback="item"):
    """URL name from `name` (works for Urdu too); adds -2, -3... when it's taken."""
    from django.utils.text import slugify
    base = (slugify(name or "", allow_unicode=True) or fallback)[:110].strip("-") or fallback
    slug, n = base, 2
    qs = model._default_manager.all()
    if pk:
        qs = qs.exclude(pk=pk)
    while qs.filter(**{field: slug}).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug

class Category(SeoFields, models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True, blank=True, allow_unicode=True,
                            help_text="Used in the URL /category/<slug>/ (made from the name when empty)")
    parent = models.ForeignKey(
        'Category',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='children'
    )
    image = models.ImageField( upload_to="categories/", null=True, blank=True )
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='categories'
    )

    class Meta:
        verbose_name_plural = "Categories"
        unique_together = ('name', 'parent')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Category, self.name, self.pk, fallback="category")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        from django.urls import reverse
        return reverse("home:category-products", args=[self.slug])


class Attribute_Types(models.Model):
    input_type = models.CharField(max_length=100, help_text="e.g., dropdown, file, text")
    
    # Configuration Flags
    is_required = models.BooleanField(default=False)
    is_multiple = models.BooleanField(default=False, help_text="Can select more than one value?")
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)

    # Audit Fields
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='attributes_created'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='attributes_modified'
    )

    def __str__(self):
        return f"{self.name} ({self.get_input_type_display()})"

    class Meta:
        ordering = ['-created_at']




from django.db import models
from django.conf import settings

class ProductAttribute(models.Model):
    name = models.CharField(max_length=255, help_text="e.g., RAM Size, Fabric, or Voltage")
    
    # Links to the hierarchical Category model we built earlier
    # Many-to-Many allows one attribute to belong to multiple categories
    categories = models.ManyToManyField(
        'Category', 
        related_name='attributes',
        blank=True
    )

    # Links to the Input Type (dropdown, text, etc.)
    attribute_type = models.ForeignKey(
        'Attribute_Types', 
        on_delete=models.PROTECT, 
        related_name='product_attributes'
    )

    # Configuration
    is_required = models.BooleanField(default=False)
    is_multiple = models.BooleanField(default=False, help_text="Can user select multiple values?")
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)

    # Audit Trail
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='attributes_created_by'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='attributes_modified_by'
    )

    class Meta:
        verbose_name = "Product Attribute"
        verbose_name_plural = "Product Attributes"
        unique_together = ('name', 'attribute_type')

    def __str__(self):
        return f"{self.name} ({self.attribute_type.input_type})"

from django.db import models
from django.conf import settings

class Brand(SeoFields, models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True, allow_unicode=True,
                            help_text="Used in the URL /brand/<slug>/ (made from the name when empty)")
    # The logo field stores the file path
    logo = models.ImageField(upload_to='brands/logos/', blank=True, null=True)
    website = models.URLField(max_length=200, blank=True, null=True)
    
    categories = models.ManyToManyField(
        'Category', 
        related_name='brands',
        blank=True
    )

    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='brands_created'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='brands_modified'
    )

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Brand, self.name, self.pk, fallback="brand")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        from django.urls import reverse
        return reverse("home:brand-products", args=[self.slug])



from django.db import models
from django.conf import settings

class ShippingMethod(models.Model):
    # Choice definitions
    SHIPPING_TYPES = [
        ('flat', 'Flat Rate'),
        ('weight', 'Weight Based'),
        ('price', 'Price Based'),
        ('free', 'Free Shipping'),
    ]

    TAX_CLASSES = [
        ('standard', 'Standard'),
        ('reduced', 'Reduced'),
        ('zero', 'Zero Rate'),
    ]
    # Main Fields
    name = models.CharField(max_length=100, unique=True)
    estimated_delivery_time = models.CharField(
        max_length=50, 
        help_text="e.g. 3-5 Business Days"
    )
    
    shipping_type = models.CharField(
        max_length=20, 
        choices=SHIPPING_TYPES, 
        default='flat'
    )
    base_cost = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=0.00
    )
    tax_class = models.CharField(
        max_length=50, 
        choices=TAX_CLASSES, # Updated to use choices
        default='standard'
    )
    description = models.TextField(blank=True, null=True)

    # Configuration Flags
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)

    # Audit Trail
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='shipping_methods_created'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='shipping_methods_modified'
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Shipping Method"
        verbose_name_plural = "Shipping Methods"

    def __str__(self):
        return f"{self.name} ({self.get_shipping_type_display()})"

class ShippingZone(models.Model):
    # Basic Information
    name = models.CharField(max_length=150, unique=True, help_text="e.g. Domestic Zone")

    # Location Mapping
    country = models.CharField(max_length=100, help_text="e.g. USA, UK")
    state_region = models.CharField(max_length=100, blank=True, null=True, help_text="Optional State or Province")
    zip_codes = models.TextField(blank=True, null=True, help_text="Comma separated list of postal codes")

    # Methods Assignment
    shipping_methods = models.ManyToManyField(
        'ShippingMethod', 
        related_name='zones',
        blank=True,
        verbose_name="Shipping Methods"
    )
    shipping_providers = models.ManyToManyField(
        'ShippingProvider', 
        related_name='zones',
        blank=True,
        verbose_name="Shipping Providers"
    )

    # Status & Audit
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='zones_created')
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='zones_modified')

    def __str__(self):
        return self.name

class ShippingRule(models.Model):
    CONDITION_TYPES = [
        ('order_value', 'Order Value'),
        ('order_weight', 'Order Weight'),
        ('item_count', 'Item Count'),
    ]

    zone = models.ForeignKey(ShippingZone, on_delete=models.CASCADE, related_name='rules')
    shipping_method = models.ForeignKey('ShippingMethod', on_delete=models.CASCADE)
    
    condition_type = models.CharField(max_length=20, choices=CONDITION_TYPES, default='order_value')
    min_value = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, help_text="Min Order Value/Weight")
    max_value = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True, help_text="Max Order Value/Weight")
    
    shipping_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='rules_created')
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='rules_modified')

    def __str__(self):
        return f"Rule for {self.shipping_method.name} in {self.zone.name}"





class ShippingProvider(models.Model):
    RATE_TYPES = [
        ('api', 'Fetch from API'),
        ('flat', 'Flat Rate'),
        ('zone', 'Zone Based'),
    ]

    # Provider Details
    name = models.CharField(max_length=100, help_text="e.g. FedEx, DHL")
    provider_code = models.CharField(max_length=50, unique=True, help_text="Unique identifier")
    
    # API Credentials
    api_key = models.CharField(max_length=255, blank=True, null=True)
    api_secret = models.CharField(max_length=255, blank=True, null=True)
    account_number = models.CharField(max_length=100, blank=True, null=True)
    api_endpoint = models.URLField(max_length=255, blank=True, null=True)

    # Shipping Services (Stored as Boolean flags)
    has_standard_delivery = models.BooleanField(default=True)
    has_express_delivery = models.BooleanField(default=False)
    has_overnight_delivery = models.BooleanField(default=False)

    # Rate Calculation Settings
    rate_type = models.CharField(max_length=10, choices=RATE_TYPES, default='api')
    markup_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00, help_text="Optional markup %")
    min_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    # Tracking & Label
    enable_tracking = models.BooleanField(default=True)
    auto_generate_label = models.BooleanField(default=False)

    # Standard Audit Fields
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='providers_created'
    )
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='providers_modified'
    )

    class Meta:
        verbose_name = "Shipping Provider"
        verbose_name_plural = "Shipping Providers"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.provider_code})"



class BaseAuditModel(models.Model):
    is_active = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="%(class)s_created")
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="%(class)s_modified")

    class Meta:
        abstract = True

class TaxCategory(BaseAuditModel):
    name = models.CharField(max_length=100)
    percentage = models.DecimalField( max_digits=5,  decimal_places=2 )
    def __str__(self):
        return f"{self.name} ({self.percentage}%)"

from django.db import models


class Warehouse(BaseAuditModel):
    name = models.CharField(max_length=150)
    location = models.CharField(max_length=255, blank=True)
    def __str__(self):
        return self.name

from django.db import models


class InventorySettings(models.Model):

    INVENTORY_METHOD_CHOICES = ( ('dont_track', 'Don’t Track Inventory'), ('track', 'Track Inventory'), ('track_by_attributes', 'Track By Product Attributes'), )
    LOW_STOCK_ACTIVITY_CHOICES = ( ('nothing', 'Nothing'), ('disable_buy', 'Disable Buy Button'), ('unpublish', 'Unpublish Product'), )
    BACKORDER_CHOICES = ( ('no_backorder', 'No Backorder'), ('allow_below_0', 'Allow Qty Below 0'), ('allow_below_0_notify', 'Allow Below 0 And Notify Customer'),)

    product = models.OneToOneField( 'Product', on_delete=models.CASCADE, related_name='inventory')
    inventory_method = models.CharField( max_length=30, choices=INVENTORY_METHOD_CHOICES, default='dont_track')

    # Shared fields
    warehouse = models.ForeignKey( Warehouse, on_delete=models.SET_NULL, null=True, blank=True)
    min_cart_qty = models.PositiveIntegerField(default=1)
    max_cart_qty = models.PositiveIntegerField(null=True, blank=True)
    allowed_quantities = models.CharField( max_length=255, blank=True, help_text="Example: 1,2,5,10")
    not_returnable = models.BooleanField(default=False)
    product_availability_range = models.CharField( max_length=100, blank=True)
    # ========== METHOD: TRACK INVENTORY ==========
    stock_quantity = models.IntegerField(null=True, blank=True)
    low_stock_quantity = models.IntegerField(null=True, blank=True)
    backorders = models.CharField( max_length=30, choices=BACKORDER_CHOICES, default='no_backorder')

    multiple_warehouses = models.BooleanField(default=False)
    display_availability = models.BooleanField(default=True)
    display_stock_quantity = models.BooleanField(default=False)
    minimum_stock_qty = models.PositiveIntegerField(null=True, blank=True)
    low_stock_activity = models.CharField( max_length=20, choices=LOW_STOCK_ACTIVITY_CHOICES, default='nothing')
    notify_qty_below = models.PositiveIntegerField(null=True, blank=True)
    allow_back_in_stock_subscriptions = models.BooleanField(default=False)

    def __str__(self):
        return f"Inventory for {self.product_id} - {self.inventory_method}"

from django.db.models import Sum

class Product(SeoExtra, BaseAuditModel):
    def validate_video_size(value):
        filesize = value.size
        if filesize > 50 * 1024 * 1024: # 20MB limit
            raise ValidationError("Maximum video size is 50MB")
    STATUS_CHOICES = [('active', 'Active'), ('inactive', 'Inactive'), ('featured', 'Featured')]
    STOCK_STATUS_CHOICES = [('in_stock', 'In Stock'), ('low_stock', 'Low Stock'), ('out_of_stock', 'Out Of Stock')]
    
    # Details
    name = models.CharField(max_length=255,blank=True)
    sku = models.CharField(max_length=100, unique=True)
    category = models.ManyToManyField(Category, related_name="products")
    brand = models.ForeignKey('Brand', on_delete=models.SET_NULL, null=True,blank=True)
    description = models.TextField(blank=True)
    brief_description = models.TextField(blank=True)
    
    # Pricing
    price = models.DecimalField(max_digits=12, decimal_places=2)
    old_price = models.DecimalField( max_digits=10, decimal_places=2, null=True, blank=True)
    original_price = models.DecimalField( max_digits=10, decimal_places=2, null=True, blank=True)
    other_product_cost = models.DecimalField( max_digits=10, decimal_places=2, null=True, blank=True)
    compare_at_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    compare_at = models.PositiveIntegerField(default=0)
    discount_percentage = models.PositiveIntegerField(default=0)
    bulk_discount_rules = models.TextField(blank=True, help_text="JSON or text based rules")
    
    # Shipping
    
    shipping_enabled = models.BooleanField(default=True)
    ship_separately = models.BooleanField(default=False)
    shipping_charges = models.DecimalField( max_digits=10, decimal_places=2, default=0.00)
    additional_shipping_charges = models.DecimalField( max_digits=10, decimal_places=2, default=0.00)


    weight = models.DecimalField(max_digits=10, decimal_places=2, default=0) # kg
    length = models.DecimalField(max_digits=10, decimal_places=2, default=0) # cm
    width = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    height = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shipping_class = models.CharField(max_length=50, default='standard')
    free_shipping = models.BooleanField(default=False)
    handling_time = models.IntegerField(default=1)
    
    # SEO
    meta_title = models.CharField(max_length=255, blank=True)
    meta_description = models.TextField(blank=True)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    focus_keywords = models.CharField(max_length=255, blank=True)
    
    tags = models.ManyToManyField('Tag', blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    stock_status = models.CharField(max_length=20, choices=STOCK_STATUS_CHOICES, default='in_stock')
    stock_quantity = models.PositiveIntegerField(default=0)
    video = models.FileField(upload_to='products/videos/', validators=[validate_video_size], null=True, blank=True)

    show_on_home_page = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)
    visible_individually = models.BooleanField(default=True)

    # Product type
    PRODUCT_TYPE_CHOICES = (
        ('1', 'Simple'),
        ('2', 'Grouped'),
    )
    product_type = models.CharField( max_length=20, choices=PRODUCT_TYPE_CHOICES, default='1')
    available_start_date = models.DateField(null=True, blank=True)
    available_end_date = models.DateField(null=True, blank=True)
    allow_customer_reviews = models.BooleanField(default=True)
    customer_can_see_stock = models.BooleanField(default=True)
    mark_as_new = models.BooleanField(default=False)
    available_for_preorder = models.BooleanField(default=False)
    disable_buy_button = models.BooleanField(default=False)
    disable_wishlist_button = models.BooleanField(default=False)
    admin_comment = models.TextField(blank=True)

    tax_exempt = models.BooleanField(default=False)
    tax_category = models.ForeignKey( TaxCategory, on_delete=models.SET_NULL, null=True, blank=True)
    
    sold = models.PositiveIntegerField(default=0)
    rating_count = models.PositiveIntegerField(default=0)
    star_count = models.PositiveIntegerField(default=0)

    qoute = models.CharField( max_length=200, null=True, blank=True)

    size_chart = models.ForeignKey('SizeChart', on_delete=models.SET_NULL, null=True, blank=True, related_name='products')

    class Meta:
        indexes = [
            # every shop listing filters on these three
            models.Index(fields=["is_deleted", "is_active", "status"], name="product_public_idx"),
            models.Index(fields=["-sold"], name="product_sold_idx"),            # best sellers
            models.Index(fields=["-created_at"], name="product_created_idx"),   # new arrivals
        ]

    def get_price_for_promotion(self, promotion):
        return promotion.get_discounted_price(self.price)

    # ------------------------------------------------------------------
    # Simple vs Grouped
    #   Simple  -> exactly ONE default variant, created/kept in sync
    #              automatically from the product's own price / stock.
    #   Grouped -> two or more real variants managed by the admin.
    # Old rows may still hold the words 'simple' / 'grouped', so both
    # spellings are accepted everywhere.
    # ------------------------------------------------------------------
    DEFAULT_VARIANT_NAME = 'Default'
    _SIMPLE_VALUES = ('1', 'simple')

    @property
    def is_simple(self):
        return str(self.product_type) in self._SIMPLE_VALUES

    @property
    def is_grouped(self):
        return not self.is_simple

    @property
    def default_variant(self):
        """The one variant a simple product owns (None if not created yet)."""
        return self.variants.filter(is_active=True, is_deleted=False).order_by('id').first()

    def _default_variant_sku(self, exclude_pk=None):
        base = (self.sku or f'P{self.pk}')[:100]
        sku, n = base, 1
        taken = ProductVariant.objects.filter(is_deleted=False)
        if exclude_pk:
            taken = taken.exclude(pk=exclude_pk)
        while taken.filter(sku=sku).exists():
            suffix = f'-{self.pk}-{n}'
            sku = f'{base[:100 - len(suffix)]}{suffix}'
            n += 1
        return sku

    def sync_default_variant(self):
        """
        Make sure a simple product has exactly one active variant that mirrors the
        product's price and stock. Safe to call any number of times.
        Extra variants (should not exist on a simple product) are deactivated, not
        deleted, so old cart / order rows that point at them keep working.
        """
        if not self.pk or not self.is_simple:
            return None

        variants = list(self.variants.order_by('id'))
        active = [v for v in variants if v.is_active]
        variant = active[0] if active else (variants[0] if variants else None)

        if variant is None:
            variant = ProductVariant(
                product=self,
                name=self.DEFAULT_VARIANT_NAME,
                sku=self._default_variant_sku(),
                created_by=self.created_by,
            )
        variant.is_active = True
        variant.price = self.price
        variant.stock_quantity = self.stock_quantity
        variant.save()

        self.variants.exclude(pk=variant.pk).filter(is_active=True, is_deleted=False).update(is_active=False)
        return variant

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)
        update_fields = kwargs.get('update_fields')
        if self.is_simple and (
            update_fields is None
            or {'price', 'stock_quantity', 'sku', 'product_type'} & set(update_fields)
        ):
            self.sync_default_variant()
    def sync_stock_from_variants(self):
        """Variable products: product stock = sum of active variants' stock."""
        if self.is_simple:
            return  # simple products are handled by ProductVariant.save() below
        total = self.variants.filter(is_active=True, is_deleted=False).aggregate(t=Sum('stock_quantity'))['t'] or 0
        if self.stock_quantity != total:
            # .update() avoids triggering Product.save() side effects
            Product.objects.filter(pk=self.pk).update(stock_quantity=total)
            self.stock_quantity = total
VARIANT_NAME_SEP = ' / '   # variant name = option values joined by this (must match the view)
from django.dispatch import receiver
from django.db.models.signals import post_delete

class ProductVariant(BaseAuditModel):
    product = models.ForeignKey(Product, related_name='variants', on_delete=models.CASCADE)
    name = models.CharField(max_length=255, help_text="e.g., Color: Red, Size: XL")
    sku = models.CharField(max_length=100, unique=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0)
    # Variant can have a specific image assigned
    #image = models.ForeignKey('ProductImage',related_name="variant_image", on_delete=models.CASCADE, null=True, blank=True)
    image = models.ForeignKey(
        'ProductImage', related_name="variant_image",
        on_delete=models.SET_NULL, null=True, blank=True,   # was CASCADE, see note below
    )
    images = models.ManyToManyField('ProductImage', related_name='variant_gallery', blank=True)
    option_ids = models.TextField(
        blank=True, default='',
        help_text="Comma separated ProductVariantOption ids this variant combines, e.g. 1,2",
    )
    # REMOVE variant_ids and get_variant_ids from this class

    def get_option_ids(self):
        return [int(i) for i in self.option_ids.split(',') if i.strip().isdigit()]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        product = self.product
        if product.is_simple:
            # existing behaviour: push default variant price/stock up to the product
            if self.is_active:
                Product.objects.filter(
                    pk=self.product_id, product_type__in=Product._SIMPLE_VALUES
                ).exclude(
                    price=self.price, stock_quantity=self.stock_quantity
                ).update(price=self.price, stock_quantity=self.stock_quantity)
        else:
            # variable product: total = sum of variants (also runs when a variant is deactivated)
            product.sync_stock_from_variants()

def refresh_option_links(product):
    """Recompute ProductVariant.option_ids and ProductVariantOption.variant_ids for a product.
    A variant is linked only when its name really is a combination of the product's current
    options (one part per option, each part one of that option's values); other variants get ''.
    Uses queryset.update(), so no save() overrides / audit fields are touched."""
    options = list(ProductVariantOption.objects.filter(product=product, is_deleted=False).order_by('id'))
    variants = list(ProductVariant.objects.filter(product=product, is_deleted=False, is_active=True).order_by('id'))

    label_lists = [o.get_options_list() for o in options]
    all_option_ids = ','.join(str(o.pk) for o in options)
 
    linked = []
    for v in variants:
        parts = v.name.split(VARIANT_NAME_SEP)
        ok = (bool(options) and len(parts) == len(options)
              and all(p in labels for p, labels in zip(parts, label_lists)))
        wanted = all_option_ids if ok else ''
        if v.option_ids != wanted:
            ProductVariant.objects.filter(pk=v.pk).update(option_ids=wanted)
        if ok:
            linked.append(str(v.pk))
 
    wanted_variants = ','.join(linked)
    for o in options:
        if o.variant_ids != wanted_variants:
            ProductVariantOption.objects.filter(pk=o.pk).update(variant_ids=wanted_variants)
 
 
# keep the links correct when a variant is deleted anywhere (replace your existing receiver)
@receiver(post_delete, sender=ProductVariant)
def sync_product_stock_on_variant_delete(sender, instance, **kwargs):
    try:
        product = instance.product
        product.sync_stock_from_variants()
        refresh_option_links(product)
    except Product.DoesNotExist:
        pass  # product itself is being deleted (cascade)
 
from django.utils import timezone

def soft_delete_variants(product, variant_ids, user):
    ProductVariant.objects.filter(product=product, pk__in=variant_ids).update(
        is_deleted=True,is_active=False, modified_at=timezone.now(), modified_by=user)
    product.sync_stock_from_variants()
    refresh_option_links(product)

def soft_delete_options(product, user):
    ProductVariantOption.objects.filter(product=product).update(
        is_deleted=True, is_active=False, modified_at=timezone.now(), modified_by=user)
from django.db.models.signals import post_delete
from django.dispatch import receiver
@receiver(post_delete, sender=ProductVariant)
def sync_product_stock_on_variant_delete(sender, instance, **kwargs):
    try:
        instance.product.sync_stock_from_variants()
    except Product.DoesNotExist:
        pass  # product itself is being deleted (cascade)

class ProductVariantOption(BaseAuditModel):
    product = models.ForeignKey( Product, on_delete=models.CASCADE, related_name="variant_options")
    option_name = models.CharField( max_length=100, help_text="e.g. Color, Size" )
    option = models.CharField( max_length=100, help_text="Comma separated values e.g. Red,Blue,Green" )
    is_custom_ui = models.BooleanField(default=False)

    value = models.CharField(max_length=255, null=True, blank=True)
    variant_ids = models.TextField(
        blank=True, default='',
        help_text="Comma separated ProductVariant ids that use this option, e.g. 5,6,7,8",
    )

    def get_variant_ids(self):
        return [int(i) for i in self.variant_ids.split(',') if i.strip().isdigit()]
    def get_options_list(self):
        return [opt.strip() for opt in self.option.split(",") if opt.strip()]
    def get_values_list(self):
        return [v.strip() for v in self.value.split(",")] if self.value else []

    @property
    def is_color(self):
        return "colo" in self.option_name.lower()  # matches color / colour

    def get_color_at(self, index):
        values = self.get_values_list()
        return values[index] if index < len(values) and values[index] else ""

    def set_color_at(self, index, code):
        values = self.get_values_list()
        values += [""] * (len(self.get_options_list()) - len(values))  # pad so positions stay aligned
        values[index] = code.lower()
        self.value = ",".join(values)
    def __str__(self):
        return f"{self.option_name} - {self.product.name}"

class ProductVariantInventory(BaseAuditModel):
    MOVEMENT_TYPE = (
        ('add', 'Stock Added'),
        ('remove', 'Stock Removed'),
        ('adjust', 'Stock Adjustment'),
    )
    variant = models.ForeignKey( 'ProductVariant', related_name="inventory_logs", on_delete=models.CASCADE )
    movement_type = models.CharField( max_length=20, choices=MOVEMENT_TYPE, default='add' )
    quantity = models.IntegerField()
    old_price = models.DecimalField( max_digits=12, decimal_places=2, null=True, blank=True )
    new_price = models.DecimalField( max_digits=12, decimal_places=2, null=True, blank=True )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    def save(self, *args, **kwargs):
        variant = self.variant
        if self.new_price:
            variant.price = self.new_price
        variant.stock_quantity = variant.stock_quantity + self.quantity
        variant.save()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.variant.sku} - {self.quantity}"
class ProductImage(BaseAuditModel):
    product = models.ForeignKey(Product, related_name='images', on_delete=models.CASCADE, null=True)
    image = models.ImageField(upload_to='products/%Y/%m/')
    is_primary = models.BooleanField(default=False)
    alt_text = models.CharField(max_length=255, blank=True)
class SizeChart(BaseAuditModel):
    name = models.CharField(max_length=150, unique=True)
    description = models.CharField(max_length=255, blank=True, help_text="e.g. All measurements in inches")
    # ["Size", "Chest", "Waist", "Length"]
    columns = models.JSONField(default=list)
    # [["S", "36", "30", "27"], ["M", "38", "32", "28"]]
    rows = models.JSONField(default=list)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.columns:
            raise ValidationError("Add at least one column.")
        if any(not str(c).strip() for c in self.columns):
            raise ValidationError("Column names cannot be empty.")
        if len({str(c).strip().lower() for c in self.columns}) != len(self.columns):
            raise ValidationError("Column names must be unique.")
        for r in self.rows:
            if len(r) != len(self.columns):
                raise ValidationError("Every row must have a value for every column.")
class ProductReview(BaseAuditModel):
    product = models.ForeignKey(Product, related_name='reviews', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveIntegerField(choices=[(i, str(i)) for i in range(1, 6)])
    comment = models.TextField()
# models.py
class ProductQuestion(BaseAuditModel):
    product = models.ForeignKey(Product, related_name='questions', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    question = models.TextField()
    answer = models.TextField(blank=True, null=True)
    answered_at = models.DateTimeField(blank=True, null=True)
    answered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        blank=True, null=True, related_name='answered_questions'
    )
    # Tracks which staff members have viewed this question — read/unread
    # is per-staff-user rather than a single global flag, since multiple
    # admins may monitor the same queue independently.
    read_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name='read_questions', blank=True
    )

    class Meta:
        ordering = ['-created_at']


class Promotion(BaseAuditModel):
    DISCOUNT_TYPES = [
        ('percentage', 'Percentage (%)'),
        # ('fixed', 'Fixed Amount'),
        # ('buy_x_get_y', 'Buy X Get Y'),
        # ('free_delivery', 'Free Delivery'),
    ]

    # Basic Info
    name = models.CharField(max_length=255, help_text="e.g. Summer Sale 2026")
    description = models.TextField(blank=True, null=True)
    promo_code = models.CharField(max_length=50, unique=True, blank=True, null=True)

    mobile_image = models.ImageField(upload_to='promotions/mobile/', null=True, blank=True)
    web_image = models.ImageField(upload_to='promotions/web/', null=True, blank=True)
    banner_image = models.ImageField(upload_to='promotions/banner/', null=True, blank=True)
    show_on_home = models.BooleanField(default=True)
    

    # Discount Logic
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPES, default='percentage')
    discount_value = models.DecimalField(blank=True,null=True,max_digits=10, decimal_places=2, help_text="Enter percentage or flat amount")
    compare_at_price = models.PositiveIntegerField(blank=True,null=True,help_text="Enter compare at price")
    discounted_price = models.PositiveIntegerField(blank=True,null=True,help_text="Enter discounted price")
    compare_at = models.PositiveIntegerField(default=0)

    # Scheduling
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()

    products = models.ManyToManyField('Product', related_name='promotions', blank=True)
    categories = models.ManyToManyField('Category', related_name='promotions', blank=True)

    # Standard Audit Fields
    # is_active = models.BooleanField(default=True)
    # is_deleted = models.BooleanField(default=False)
    # created_at = models.DateTimeField(auto_now_add=True)
    # modified_at = models.DateTimeField(auto_now=True)
    # created_by = models.ForeignKey(
    #     settings.AUTH_USER_MODEL, 
    #     on_delete=models.SET_NULL, 
    #     null=True, 
    #     related_name='promotions_created'
    # )
    # modified_by = models.ForeignKey(
    #     settings.AUTH_USER_MODEL, 
    #     on_delete=models.SET_NULL, 
    #     null=True, 
    #     related_name='promotions_modified'
    # )

    class Meta:
        ordering = ['-start_date']

    def __str__(self):
        return self.name


    def get_off_price(self, price):
        now = timezone.now()

        if self.end_date < now:
            return price

        if self.discount_type == 'percentage' and self.discount_value:
            return (price * self.discount_value / 100)

        if self.discount_type == 'fixed' and self.discount_value:
            return  self.discounted_price
    def get_discounted_price(self, price):
        now = timezone.now()

        if self.end_date < now:
            return price

        if self.discount_type == 'percentage' and self.discount_value:
            return price - (price * self.discount_value / 100)

        if self.discount_type == 'fixed' and self.discount_value:
            return  self.discounted_price

        return price
    def create_promotion_notification(self):
        from Web.models import Notification, NotificationRecipient
        from django.contrib.auth import get_user_model

        User = get_user_model()
        users = User.objects.filter(is_active=True)

        notification = Notification.objects.create(
            title="New Promotion Available ",
            message=f"A new promotion '{self.name}' is now available.",
            notification_type="promotion",
            is_general=True,
            is_active=True,
            promotion=self
        )

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)

        if is_new:
            self.create_promotion_notification()
    @property
    def is_currently_running(self):
        now = timezone.now()
        return self.is_active and self.start_date <= now <= self.end_date

# Add this before your Product model
class Tag(BaseAuditModel):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            from django.utils.text import slugify
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

from accounts.models import User

class Wishlist(BaseAuditModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="wishlists")
    product = models.ForeignKey("Product", on_delete=models.CASCADE, related_name="wishlisted_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "product")  # Prevent duplicate wishlist

    def __str__(self):
        return f"{self.user.full_name} - {self.product.name}"




from django.db import models


class Picture(BaseAuditModel):
    PICTURE_TYPES = [
        ('banner', 'Banner'),
        ('slider', 'Slider'),
        ('thumbnail', 'Thumbnail'),
        ('gallery', 'Gallery'),
    ]
    picture_type = models.CharField(max_length=20, choices=PICTURE_TYPES, default='banner')
    picture = models.ImageField(upload_to='pictures/', verbose_name="Image")
    alt = models.CharField(max_length=255, blank=True, null=True, verbose_name="Alt Text")
    is_active = models.BooleanField(default=True, verbose_name="Is Active")
    title = models.CharField(max_length=200, blank=True, null=True, verbose_name="Title")
    description = models.TextField(blank=True, null=True, verbose_name="Description")
 
    # ---- NEW: slide text ----
    eyebrow = models.CharField(max_length=100, blank=True, null=True, verbose_name="Eyebrow (small text above title)")
    button_text = models.CharField(max_length=50, blank=True, null=True, verbose_name="Button Text")
    button_link = models.CharField(max_length=255, blank=True, null=True, verbose_name="Button Link",
                                   help_text="URL or path, e.g. /shop/")
    sort_order = models.PositiveIntegerField(default=0, verbose_name="Sort Order",
                                             help_text="Lower numbers show first")
 
    class Meta:
        verbose_name = "Picture"
        verbose_name_plural = "Pictures"
        ordering = ['sort_order', '-created_at']
 
    def __str__(self):
        return f"{self.picture_type} - {self.title or 'No Title'}"
 