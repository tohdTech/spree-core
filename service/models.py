
from django.contrib.auth import get_user_model

# services/models.py
from django.db import models, transaction
# from django.conf import settings
from django.utils import timezone

User = get_user_model()


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    name = models.CharField(max_length=255)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    previous_price = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    discount = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    # NOTE: integer quantity for arithmetic and safe comparisons
    quantity = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True)
    weight = models.CharField(max_length=50, blank=True)
    available = models.BooleanField(default=True)
    date_created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_created"]

    def __str__(self):
        return self.name

    def reserve_stock(self, qty):
        """
        A simple helper that decrements stock atomically.
        Use inside a transaction with SELECT ... FOR UPDATE to avoid races.
        Raises ValueError if insufficient stock.
        """
        if qty <= 0:
            raise ValueError("Quantity to reserve must be positive.")
        if self.quantity < qty:
            raise ValueError(f"Insufficient stock for product {self.id}.")
        self.quantity -= qty
        self.save(update_fields=["quantity"])


class Cart(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="carts")
    session_key = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    checked_out = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["session_key"]),
            models.Index(fields=["user"]),
        ]
        # allow multiple guest carts with different session keys; user can have multiple carts historically
        ordering = ["-updated_at"]

    def __str__(self):
        if self.user:
            return f"Cart(user={self.user})"
        return f"Cart(session={self.session_key})"

    def total(self):
        items = self.items.select_related("product")
        subtotal = sum(item.subtotal() for item in items)
        return subtotal

    def add_item(self, product, quantity=1):
        """
        Add product to cart or update existing quantity.
        This method does not reserve stock; stock validation will happen at checkout.
        """
        item, created = CartItem.objects.get_or_create(cart=self, product=product, defaults={"quantity": quantity})
        if not created:
            item.quantity = item.quantity + quantity
            item.save(update_fields=["quantity"])
        return item

    def clear(self):
        self.items.all().delete()


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ("cart", "product")

    def __str__(self):
        return f"{self.quantity} x {self.product.name}"

    def subtotal(self):
        return self.product.price * self.quantity


class DeliveryAddress(models.Model):
    """
    Allow multiple addresses per user.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="delivery_addresses")
    # full_name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=100, blank=True)
    telephone = models.CharField(max_length=50)
    landmark = models.CharField(max_length=255, blank=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]

    def __str__(self):
        return f"{self.user} — {self.address}, {self.city}"


class Order(models.Model):
    """
    Order lifecycle:
    CREATED -> AWAITING_PAYMENT -> PAID -> PROCESSING -> SHIPPED -> DELIVERED -> CANCELLED/RETURNED
    """
    STATUS_CHOICES = [
        ("CREATED", "Created"),                # created server-side, before payment started
        ("AWAITING_PAYMENT", "Awaiting Payment"),
        ("PAID", "Paid"),
        ("PROCESSING", "Processing"),
        ("SHIPPED", "Shipped"),
        ("DELIVERED", "Delivered"),
        ("CANCELLED", "Cancelled"),
        ("REFUNDED", "Refunded"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    delivery_address = models.ForeignKey(DeliveryAddress, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    total = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="CREATED", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # optional: store a human readable note or metadata
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.id} ({self.status})"

    @property
    def is_paid(self):
        return self.status in ("PAID", "PROCESSING", "SHIPPED", "DELIVERED")

    def mark_processing(self):
        if self.status not in ("PAID",):
            raise ValueError("Cannot move to PROCESSING unless PAID.")
        self.status = "PROCESSING"
        self.save(update_fields=["status", "updated_at"])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="order_items")
    # keep a nullable FK to product for reference, but snapshot all relevant fields
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    product_name = models.CharField(max_length=255, null=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=12, decimal_places=2, null=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} x {self.product_name} (Order #{self.order.id})"


class Payment(models.Model):
    STATUS_CHOICES = [
        ("INITIATED", "Initiated"),
        ("PENDING", "Pending"),
        ("PAID", "Paid"),
        ("FAILED", "Failed"),
    ]

    order = models.OneToOneField("Order", on_delete=models.CASCADE, related_name="payment")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=100, unique=True)
    provider = models.CharField(max_length=50, default="PAYSTACK")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="INITIATED")
    gateway_response = models.JSONField(null=True, blank=True)
    metadata = models.JSONField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def mark_success(self, gateway_response):
        """
        Marks the payment as successful and updates the related order.
        Safe to call multiple times (idempotent).
        """
        if self.status == "PAID":
            return  # Already marked

        self.status = "PAID"
        self.gateway_response = gateway_response
        self.paid_at = timezone.now()
        self.save(update_fields=["status", "gateway_response", "paid_at"])

        # Update order status to PAID (or PROCESSING)
        if self.order.status != "PAID":
            self.order.status = "PAID"
            self.order.save(update_fields=["status"])

    def __str__(self):
        return f"{self.provider} - {self.reference} ({self.status})"