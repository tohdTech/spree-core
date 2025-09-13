# services/urls.py
from django.urls import path
from .views import (
    ProductListView, ProductDetailView,
    CategoryListView, CategoryDetailView,
    CartView, AddToCartView, UpdateCartItemView, RemoveCartItemView, ClearCartView,
    DeliveryListCreateView,
    CheckoutInitView, PaystackCallbackView, PaystackWebhookView,
    OrderListView, OrderDetailView
)
from .api_analytics import admin_analytics

app_name = "services"
urlpatterns = [
    path("products/", ProductListView.as_view(), name="product_list"),
    path("products/<int:pk>/", ProductDetailView.as_view(), name="product_detail"),

    path("cart/", CartView.as_view(), name="cart"),
    path("cart/add/", AddToCartView.as_view(), name="cart_add"),
    path("cart/item/<int:item_id>/", UpdateCartItemView.as_view(), name="cart_item_update"),
    path("cart/item/<int:item_id>/remove/", RemoveCartItemView.as_view(), name="cart_item_remove"),
    path("cart/clear/", ClearCartView.as_view(), name="cart_clear"),

    path("delivery/", DeliveryListCreateView.as_view(), name="delivery_list_create"),

    path("checkout/init/", CheckoutInitView.as_view(), name="checkout_init"),
    path("paystack/callback/", PaystackCallbackView.as_view(), name="paystack_callback"),
    path("webhooks/paystack/", PaystackWebhookView.as_view(), name="paystack_webhook"),

    path("orders/", OrderListView.as_view(), name="orders_list"),
    path("orders/<int:pk>/", OrderDetailView.as_view(), name="order_detail"),

    # Public category endpoints for frontend
    path("categories/", CategoryListView.as_view(), name="category_list"),
    path("categories/<int:pk>/", CategoryDetailView.as_view(), name="category_detail"),

    # Admin analytics endpoint for dashboard
    path("analytics/", admin_analytics, name="admin-analytics"),
]
