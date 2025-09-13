from rest_framework.routers import DefaultRouter
from .api_admin_views import ProductAdminViewSet, OrderViewSet, PaymentAdminViewSet, CategoryAdminViewSet, DeliveryAddressAdminViewSet

router = DefaultRouter()
router.register(r'products', ProductAdminViewSet, basename='admin-products')
router.register(r'orders', OrderViewSet, basename='admin-orders')
router.register(r'payments', PaymentAdminViewSet, basename='admin-payments')
router.register(r'categories', CategoryAdminViewSet, basename='admin-categories')
router.register(r'addresses', DeliveryAddressAdminViewSet, basename='admin-addresses')

urlpatterns = router.urls
