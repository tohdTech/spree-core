from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from .serializers import OrderSerializer, DeliveryAddressSerializer
from .models import Order, DeliveryAddress
# User: List their orders
class UserOrderListView(generics.ListAPIView):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Order.objects.filter(user=self.request.user).order_by('-created_at')

# Admin: List all delivery addresses
class AdminDeliveryAddressListView(generics.ListAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = DeliveryAddress.objects.all().order_by('-created_at')

# Admin: Update order status
class AdminOrderStatusUpdateView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def patch(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        status_val = request.data.get('status')
        if not status_val:
            return Response({'error': 'Status is required.'}, status=status.HTTP_400_BAD_REQUEST)
        order.status = status_val
        order.save(update_fields=['status'])
        return Response({'message': 'Order status updated.'}, status=status.HTTP_200_OK)

# Payment callback: redirect to orders page after successful payment
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

@method_decorator(csrf_exempt, name='dispatch')
class PaystackCallbackView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        # This endpoint is hit by Paystack after payment
        # You may want to verify the payment here, then redirect
        # For now, just redirect to orders page (frontend route)
        return redirect('/orders')  # Adjust to your frontend orders page route
from django.contrib.auth import get_user_model
# services/views.py
from decimal import Decimal
import logging
import requests

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.dispatch import receiver
from django.contrib.auth.signals import user_logged_in

from rest_framework import generics, status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Prefetch

from .models import (
    Product, Cart, CartItem, DeliveryAddress,
    Order, OrderItem, Payment
)
from .serializers import (
    ProductSerializer, CartSerializer, CartItemSerializer,
    DeliveryAddressSerializer, CheckoutSerializer, OrderSerializer
)
from .cart import get_or_create_cart_for_request, merge_session_cart_into_user
from .payments import (
    generate_reference, initialize_paystack_transaction,
    verify_paystack_signature, verify_transaction_with_paystack
)

logger = logging.getLogger(__name__)


# -------------------------
# Product endpoints
# -------------------------
class ProductListView(generics.ListAPIView):
    queryset = Product.objects.filter(available=True)
    serializer_class = ProductSerializer
    permission_classes = [permissions.AllowAny]


class ProductDetailView(generics.RetrieveAPIView):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    permission_classes = [permissions.AllowAny]


# -------------------------
# Category endpoints
# -------------------------
class CategoryListView(generics.ListAPIView):
    queryset = Product.objects.none()  # replaced in get_queryset to avoid import-time query
    serializer_class = None
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        from .models import Category, Product
        # prefetch only available products to reduce db hits
        return Category.objects.prefetch_related(
            Prefetch('products', queryset=Product.objects.filter(available=True).order_by('-date_created'))
        ).all().order_by('name')

    def get_serializer_class(self):
        from .serializers import CategorySerializer
        return CategorySerializer


class CategoryDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        from .models import Category, Product
        return Category.objects.prefetch_related(
            Prefetch('products', queryset=Product.objects.filter(available=True).order_by('-date_created'))
        ).all()

    def get_serializer_class(self):
        from .serializers import CategorySerializer
        return CategorySerializer


# -------------------------
# Cart endpoints (guest + auth)
# -------------------------
class CartView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cart, _ = get_or_create_cart_for_request(request)
        serializer = CartSerializer(cart, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class AddToCartView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        product_id = request.data.get("product_id")
        try:
            qty = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "quantity must be an integer"}, status=status.HTTP_400_BAD_REQUEST)

        if qty <= 0:
            return Response({"detail": "Quantity must be positive."}, status=status.HTTP_400_BAD_REQUEST)

        product = get_object_or_404(Product, id=product_id, available=True)
        cart, _ = get_or_create_cart_for_request(request)
        cart.add_item(product, quantity=qty)
        return Response({"detail": "Added to cart."}, status=status.HTTP_200_OK)


class UpdateCartItemView(APIView):
    permission_classes = [permissions.AllowAny]

    def patch(self, request, item_id):
        cart, _ = get_or_create_cart_for_request(request)
        try:
            item = cart.items.get(id=item_id)
        except CartItem.DoesNotExist:
            return Response({"detail": "CartItem not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            qty = int(request.data.get("quantity", item.quantity))
        except (TypeError, ValueError):
            return Response({"detail": "quantity must be an integer"}, status=status.HTTP_400_BAD_REQUEST)

        if qty <= 0:
            item.delete()
            return Response({"detail": "Item removed."}, status=status.HTTP_200_OK)

        item.quantity = qty
        item.save(update_fields=["quantity"])
        return Response({"detail": "Quantity updated."}, status=status.HTTP_200_OK)


class RemoveCartItemView(APIView):
    permission_classes = [permissions.AllowAny]

    def delete(self, request, item_id):
        cart, _ = get_or_create_cart_for_request(request)
        cart.items.filter(id=item_id).delete()
        return Response({"detail": "Item removed."}, status=status.HTTP_200_OK)


class ClearCartView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        cart, _ = get_or_create_cart_for_request(request)
        cart.clear()
        return Response({"detail": "Cart cleared."}, status=status.HTTP_200_OK)


# -------------------------
# Delivery addresses
# -------------------------
class DeliveryListCreateView(generics.ListCreateAPIView):
    serializer_class = DeliveryAddressSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DeliveryAddress.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


# -------------------------
# Checkout -> create Order + Payment -> init Paystack
# -------------------------
class CheckoutInitView(APIView):
    """
    - Requires authenticated user (guests must login before calling this).
    - Validates cart or items via CheckoutSerializer.
    - Creates Order (AWAITING_PAYMENT) and Payment (INITIATED),
      then initializes Paystack transaction and returns authorization_url & reference.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CheckoutSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        user = request.user
        # Always fetch the latest user email from the DB
        User = get_user_model()
        db_user = User.objects.filter(pk=user.pk).first()
        user_email = (db_user.email.strip() if db_user and db_user.email and db_user.email.strip() else serializer.validated_data.get('email', '').strip()) or None
        items = serializer.validated_data["_items_resolved"]  # list of dicts {"product": Product obj, "quantity": int}
        delivery_id = serializer.validated_data["delivery_address_id"]
        delivery = get_object_or_404(DeliveryAddress, id=delivery_id, user=user)

        # compute total server-side
        total = Decimal("0.00")
        for it in items:
            total += Decimal(it["product"].price) * it["quantity"]

        with transaction.atomic():
            order = Order.objects.create(
                user=user,
                delivery_address=delivery,
                total=total,
                status="AWAITING_PAYMENT"
            )

            # snapshot order items
            for it in items:
                prod = it["product"]
                qty = int(it["quantity"])
                OrderItem.objects.create(
                    order=order,
                    product=prod,
                    product_name=prod.name,
                    unit_price=prod.price,
                    quantity=qty,
                    line_total=(Decimal(prod.price) * qty)
                )

            # create Payment
            reference = generate_reference(prefix=f"ord{order.id}")
            payment = Payment.objects.create(
                order=order,
                amount=order.total,
                reference=reference,
                provider="PAYSTACK",
                status="INITIATED"
            )

        # initialize Paystack transaction
        # Paystack expects amount in kobo for NGN — multiply by 100
        amount_kobo = int((order.total * 100).quantize(Decimal("1")))

        # build callback URL (user-facing redirect)
        callback_path = reverse("services:paystack_callback")
        callback_url = settings.SITE_BASE_URL.rstrip("/") + callback_path

        try:
            if not user_email:
                raise ValueError("A valid email address is required for payment initialization.")
            resp = initialize_paystack_transaction(
                email=user_email,
                amount=amount_kobo,
                reference=payment.reference,
                callback_url=callback_url,
                metadata={"order_id": order.id}
            )
        except Exception as exc:
            # mark payment failed and keep order for audit
            payment.status = "FAILED"
            payment.gateway_response = {"error": str(exc)}
            payment.save(update_fields=["status", "gateway_response"])
            logger.exception("Paystack initialization failed for order %s", order.id)
            # Return user-friendly error and proper status
            return Response({"error": "Payment initialization failed. Please ensure a valid email address is provided and try again."}, status=status.HTTP_400_BAD_REQUEST)

        data = resp.get("data", {})
        payment.metadata = data
        payment.status = "PENDING"
        payment.save(update_fields=["metadata", "status"])

        return Response({
            "authorization_url": data.get("authorization_url"),
            "access_code": data.get("access_code"),
            "reference": payment.reference,
            "order_id": order.id
        }, status=status.HTTP_200_OK)


# -------------------------
# Paystack browser callback (user redirect after payment)
# -------------------------
class PaystackCallbackView(APIView):
    """
    Redirect handler. Verifies transaction with Paystack and updates payment.
    Webhook is the final source of truth; callback attempts immediate verification
    so user sees faster feedback.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        reference = request.GET.get("reference")
        if not reference:
            return Response({"detail": "Missing reference"}, status=status.HTTP_400_BAD_REQUEST)

        # verify with Paystack verify endpoint (use official base URL)
        try:
            resp = verify_transaction_with_paystack(reference)
        except Exception as exc:
            logger.exception("Error verifying transaction via Paystack for reference %s: %s", reference, exc)
            # Redirect user to a friendly error page (adjust front-end routes accordingly)
            return redirect(settings.SITE_BASE_URL.rstrip("/") + "/payments/failed/")

        data = resp.get("data") or {}
        # If Paystack reports success, finalize locally (idempotent)
        if data.get("status") and data.get("status").lower() == "success":
            try:
                payment = Payment.objects.select_related("order").get(reference=reference)
            except Payment.DoesNotExist:
                # Unknown local payment — log and redirect to success page (to avoid confusing the user)
                logger.warning("Callback: Payment record not found for reference %s", reference)
                return redirect(settings.SITE_BASE_URL.rstrip("/") + "/payments/success/")

            # call model-level finalizer (must be idempotent)
            try:
                payment.mark_success(gateway_response=data)
            except Exception as exc:
                logger.exception("Error during payment.finalize for reference %s: %s", reference, exc)
                # Still redirect to success page — webhook or manual ops can reconcile
                return redirect(settings.SITE_BASE_URL.rstrip("/") + "/payments/success/")

            # Clear cart(s) now that payment succeeded
            try:
                # clear authenticated user's carts (all) — safe for single-seller app
                if payment.order.user_id:
                    Cart.objects.filter(user=payment.order.user).delete()
            except Exception:
                logger.exception("Failed to clear cart for user after payment success: %s", payment.order.user_id)

            return redirect(settings.SITE_BASE_URL.rstrip("/") + "/payments/success/")
        else:
            # Not success — go to failure page
            return redirect(settings.SITE_BASE_URL.rstrip("/") + "/payments/failed/")


# -------------------------
# Paystack webhook (server-to-server)
# -------------------------
class PaystackWebhookView(APIView):
    """
    The webhook should be configured in Paystack dashboard to point to this endpoint.
    This handler:
      - verifies the signature using PAYSTACK_SECRET_KEY
      - loads the event payload, finds the Payment object by reference
      - idempotently marks payment success or failure using Payment.mark_success()
    """
    permission_classes = [permissions.AllowAny]  # signature is validated manually

    def post(self, request):
        # verify signature header first
        try:
            valid = verify_paystack_signature(request)
        except Exception as exc:
            logger.exception("Error verifying paystack signature: %s", exc)
            return Response({"detail": "Invalid signature"}, status=status.HTTP_400_BAD_REQUEST)

        if not valid:
            return Response({"detail": "Invalid signature"}, status=status.HTTP_400_BAD_REQUEST)

        event = request.data or {}
        data = event.get("data", {}) or {}
        reference = data.get("reference")
        event_type = event.get("event", "")

        if not reference:
            logger.warning("Webhook without reference: %s", event)
            return Response({"detail": "No reference provided"}, status=status.HTTP_400_BAD_REQUEST)

        # locate payment
        try:
            payment = Payment.objects.select_related("order").get(reference=reference)
        except Payment.DoesNotExist:
            logger.warning("Webhook: payment not found for reference %s", reference)
            # If we don't know this payment, return 200 to avoid retries from Paystack
            return Response({"detail": "payment not found"}, status=status.HTTP_200_OK)

        # handle success events (Paystack may use 'charge.success' or transaction.status)
        status_str = data.get("status") or ""
        if status_str.lower() == "success" or event_type.endswith("success"):
            try:
                payment.mark_success(gateway_response=data)
            except Exception as exc:
                logger.exception("Error finalizing payment %s via webhook: %s", reference, exc)
                # Return 200 so Paystack doesn't keep retrying; handle via ops/alerts
                return Response({"detail": "error finalizing"}, status=status.HTTP_200_OK)

            # Clear cart(s) now that payment succeeded
            try:
                if payment.order.user_id:
                    Cart.objects.filter(user=payment.order.user).delete()
            except Exception:
                logger.exception("Failed to clear cart for user after webhook payment success: %s", payment.order.user_id)

            return Response({"detail": "payment finalized"}, status=status.HTTP_200_OK)
        else:
            # mark as failed if not already failed
            if payment.status != "FAILED":
                payment.status = "FAILED"
                payment.gateway_response = data
                payment.save(update_fields=["status", "gateway_response"])
            return Response({"detail": "payment marked failed"}, status=status.HTTP_200_OK)


# -------------------------
# Orders endpoints
# -------------------------
class OrderListView(generics.ListAPIView):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Order.objects.filter(user=self.request.user).order_by("-created_at")


class OrderDetailView(generics.RetrieveAPIView):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Order.objects.filter(user=self.request.user)


# -------------------------
# Helpful: merge guest cart into user cart on login
# -------------------------
@receiver(user_logged_in)
def _merge_cart_on_login(sender, user, request, **kwargs):
    """
    If the user had a session cart, merge it into their user cart after login.
    This uses merge_session_cart_into_user() from services/cart.py
    """
    try:
        merge_session_cart_into_user(request, user)
    except Exception:
        logger.exception("Failed to merge session cart into user cart for user %s", getattr(user, "id", None))
