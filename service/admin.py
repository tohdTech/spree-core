from django.contrib import admin
from django.utils import timezone
from django.http import HttpResponse
import csv
from service.models import Category, DeliveryAddress, Cart, CartItem, Order, OrderItem, Product, Payment


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'price', 'available', 'quantity', 'date_created')
    search_fields = ('name', 'category__name')
    list_filter = ('available', 'category')


@admin.register(DeliveryAddress)
class DeliveryAddressAdmin(admin.ModelAdmin):
    list_display = ('user', 'address', 'city', 'region', 'district')
    search_fields = ('user__username', 'address', 'city', 'region', 'district')


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'created_at')
    search_fields = ('user__username',)
    actions = ['checkout_cart']

    readonly_fields = ('created_at',)

    def checkout_cart(self, request, queryset):
        for cart in queryset:
            if not cart.user:
                continue  # Only checkout for authenticated users
            order = Order.objects.create(
                user=cart.user,
                total=cart.total(),
                status="CREATED",
                created_at=timezone.now(),
            )
            for item in cart.items.select_related('product'):
                OrderItem.objects.create(
                    order=order,
                    product=item.product,
                    product_name=item.product.name,
                    unit_price=item.product.price,
                    quantity=item.quantity,
                    line_total=item.product.price * item.quantity,
                )
            cart.clear()
        self.message_user(request, "Selected carts have been checked out and orders created.")

    checkout_cart.short_description = "Checkout selected carts (create orders)"

    def export_carts_csv(self, request, queryset):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="carts.csv"'
        writer = csv.writer(response)
        writer.writerow(['ID', 'User', 'Created At'])
        for cart in queryset:
            writer.writerow([cart.id, cart.user, cart.created_at])
        return response
    export_carts_csv.short_description = "Export selected carts as CSV"

    actions = ['checkout_cart', 'export_carts_csv']


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user_email', 'total_price', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('user__username', 'user__email')
    def user_email(self, obj):
        if obj.user:
            return obj.user.email
        return ""
    user_email.short_description = 'User Email'
    user_email.admin_order_field = 'user__email'
    inlines = [OrderItemInline]

    readonly_fields = ('created_at',)
    actions = ['mark_as_shipped', 'export_orders_csv']

    def mark_as_shipped(self, request, queryset):
        updated = queryset.update(status='shipped')
        self.message_user(request, f"{updated} orders marked as shipped.")
    mark_as_shipped.short_description = "Mark selected orders as shipped"

    def export_orders_csv(self, request, queryset):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="orders.csv"'
        writer = csv.writer(response)
        writer.writerow(['ID', 'User', 'Status', 'Total', 'Created At'])
        for order in queryset:
            writer.writerow([order.id, order.user, order.status, order.total_price(order), order.created_at])
        return response
    export_orders_csv.short_description = "Export selected orders as CSV"


    def total_price(self, obj):
        """Calculate the total price for display in the admin."""
        return sum(item.line_total for item in obj.order_items.all())

    total_price.short_description = 'Total Price'
    total_price.admin_order_field = 'total'


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ('order', 'product_name', 'unit_price', 'quantity', 'line_total')
    search_fields = ('product_name', 'order__id')


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('order', 'amount', 'provider', 'status', 'reference', 'paid_at', 'created_at', 'is_verified')
    search_fields = ('order__id', 'reference', 'provider')
    list_filter = ('status', 'provider', 'created_at')
    readonly_fields = ('created_at', 'paid_at', 'reference')
    actions = ['mark_as_verified', 'export_payments_csv']

    def is_verified(self, obj):
        return obj.status == 'verified'
    is_verified.boolean = True
    is_verified.short_description = 'Verified?'

    def mark_as_verified(self, request, queryset):
        updated = queryset.update(status='verified')
        self.message_user(request, f"{updated} payments marked as verified.")
    mark_as_verified.short_description = "Mark selected payments as verified"

    def export_payments_csv(self, request, queryset):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="payments.csv"'
        writer = csv.writer(response)
        writer.writerow(['Order', 'Amount', 'Provider', 'Status', 'Reference', 'Paid At', 'Created At'])
        for payment in queryset:
            writer.writerow([payment.order, payment.amount, payment.provider, payment.status, payment.reference, payment.paid_at, payment.created_at])
        return response
    export_payments_csv.short_description = "Export selected payments as CSV"


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('cart', 'product', 'quantity')
    search_fields = ('cart__user__username', 'product__name')
    list_filter = ('cart', 'product')
    readonly_fields = ('cart',)
