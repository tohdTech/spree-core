# services/serializers.py
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import (
    Category, Product, Cart, CartItem, DeliveryAddress,
    Order, OrderItem, Payment
)

# =====================
# CATEGORY & PRODUCT
# =====================
class CategorySerializer(serializers.ModelSerializer):
    # include related products for grouping in frontend
    products = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "products"]

    def get_products(self, obj):
        # serialize only available products and keep ordering consistent
        qs = obj.products.filter(available=True).order_by('-date_created')
        # Use a lightweight product serializer to avoid recursive nesting
        return ProductListSerializer(qs, many=True, context=self.context).data


class ProductListSerializer(serializers.ModelSerializer):
    """Slim product representation used when embedding products inside a category."""
    image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "name", "price", "previous_price", "discount", "description", "image"]

    def get_image(self, obj):
        request = self.context.get("request")
        if obj.image and hasattr(obj.image, "url") and request:
            return request.build_absolute_uri(obj.image.url)
        return None


class ProductSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "category", "name", "price", "previous_price", "discount",
            "quantity", "description", "weight", "available", "date_created", "image"
        ]

    def get_image(self, obj):
        request = self.context.get("request")
        if obj.image and hasattr(obj.image, "url") and request:
            return request.build_absolute_uri(obj.image.url)
        return None


# =====================
# CART & CART ITEM
# =====================
class CartItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.filter(available=True),
        source="product",
        write_only=True,
        required=True
    )

    class Meta:
        model = CartItem
        fields = ["id", "product", "product_id", "quantity"]


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ["id", "user", "session_key", "items", "total"]
        read_only_fields = ["user", "session_key", "items"]

    def get_total(self, obj):
        return obj.total()


# =====================
# DELIVERY ADDRESS
# =====================
class DeliveryAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryAddress
        exclude = ["user", "created_at"]  # user set server-side

    def create(self, validated_data):
        user = self.context["request"].user
        if validated_data.get("is_default"):
            DeliveryAddress.objects.filter(user=user).update(is_default=False)
        return DeliveryAddress.objects.create(user=user, **validated_data)

    def update(self, instance, validated_data):
        user = self.context["request"].user
        if validated_data.get("is_default"):
            DeliveryAddress.objects.filter(user=user).update(is_default=False)
        return super().update(instance, validated_data)


# =====================
# CHECKOUT
# =====================
class CheckoutItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class CheckoutSerializer(serializers.Serializer):
    """
    Handles order creation from either a cart_id or direct list of items.
    Ensures email is always available for payment reference.
    """
    delivery_address_id = serializers.IntegerField(required=True)
    cart_id = serializers.IntegerField(required=False)
    items = CheckoutItemSerializer(many=True, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate_delivery_address_id(self, value):
        user = self.context["request"].user
        if not DeliveryAddress.objects.filter(id=value, user=user).exists():
            raise serializers.ValidationError("Invalid delivery address.")
        return value

    def validate(self, data):
        request = self.context["request"]
        user = request.user

        # resolve items
        items = []
        if data.get("cart_id"):
            try:
                cart = Cart.objects.get(id=data["cart_id"])
            except Cart.DoesNotExist:
                raise serializers.ValidationError("Cart not found.")
            for it in cart.items.select_related("product"):
                if not it.product.available:
                    raise serializers.ValidationError(f"Product {it.product.id} is unavailable.")
                if it.quantity > it.product.quantity:
                    raise serializers.ValidationError(f"Insufficient stock for {it.product.name}.")
                items.append({"product": it.product, "quantity": it.quantity})
            data["_cart_obj"] = cart
        elif data.get("items"):
            for it in data["items"]:
                try:
                    product = Product.objects.get(pk=it["product_id"], available=True)
                except Product.DoesNotExist:
                    raise serializers.ValidationError(f"Product {it['product_id']} not found.")
                if it["quantity"] > product.quantity:
                    raise serializers.ValidationError(f"Insufficient stock for {product.name}.")
                items.append({"product": product, "quantity": it["quantity"]})
        else:
            raise serializers.ValidationError("No cart or items provided for checkout.")

        if not items:
            raise serializers.ValidationError("No items to checkout.")
        data["_items_resolved"] = items

        # ensure email
        user_email = getattr(user, "email", "").strip() if user and user.is_authenticated else ""
        checkout_email = data.get("email", "").strip()
        if not user_email and not checkout_email:
            raise serializers.ValidationError({"email": "Email is required for order confirmation."})
        return data


# =====================
# ORDER & ORDER ITEM
# =====================
class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = ["id", "product_name", "unit_price", "quantity", "line_total"]


class OrderSerializer(serializers.ModelSerializer):
    order_items = OrderItemSerializer(many=True, read_only=True)
    delivery_address = DeliveryAddressSerializer(read_only=True)

    class Meta:
        model = Order
        fields = ["id", "user", "delivery_address", "total", "status", "created_at", "order_items"]
        read_only_fields = ["status", "created_at", "order_items", "total"]


# --- Admin Serializer (with user email & status update) ---
class OrderAdminSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    order_items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "user_email",
            "total",
            "status",
            "created_at",
            "updated_at",
            "order_items"
        ]


# --- User Serializer (no user_email, no status update) ---
class OrderUserSerializer(serializers.ModelSerializer):
    order_items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "total",
            "status",
            "created_at",
            "updated_at",
            "order_items"
        ]


# =====================
# PAYMENT
# =====================
class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ["id", "order", "amount", "provider", "reference", "status", "created_at", "paid_at"]
        read_only_fields = ["status", "created_at", "paid_at", "reference", "provider"]
