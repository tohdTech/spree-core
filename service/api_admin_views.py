
from rest_framework import viewsets, permissions
from .models import Product, Order, Payment, Category, DeliveryAddress
from .serializers import ProductSerializer, PaymentSerializer, CategorySerializer, DeliveryAddressSerializer, OrderAdminSerializer, OrderUserSerializer

# Custom permission: Admins can do everything, users only see their own orders
class IsAdminOrOwner(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user.is_staff:
            return True
        return obj.user == request.user

class ProductAdminViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAdminUser]

# --- Main Order ViewSet for both admin and user ---
class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.all().select_related("user").prefetch_related("order_items")
    permission_classes = [IsAdminOrOwner]

    def get_serializer_class(self):
        if self.request.user.is_staff:
            return OrderAdminSerializer
        return OrderUserSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return Order.objects.all()
        return Order.objects.filter(user=user)

    def perform_update(self, serializer):
        # Only admins can change status
        if not self.request.user.is_staff:
            serializer.validated_data.pop("status", None)
        serializer.save()

class PaymentAdminViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.all()
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAdminUser]

class CategoryAdminViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.IsAdminUser]

class DeliveryAddressAdminViewSet(viewsets.ModelViewSet):
    queryset = DeliveryAddress.objects.all()
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAdminUser]
