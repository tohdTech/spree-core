# services/cart.py
import uuid
from django.db import transaction
from .models import Cart, CartItem, Product
from django.utils import timezone

SESSION_CART_KEY = "cart_session_key"

def get_or_create_cart_for_request(request):

    user = request.user
    if user.is_authenticated:
        cart = Cart.objects.filter(user=user, checked_out=False).order_by('-updated_at').first()
        if cart:
            return cart, False
        cart = Cart.objects.create(user=user, checked_out=False, updated_at=timezone.now())
        return cart, True

    session = request.session
    session_key = session.get(SESSION_CART_KEY)
    if not session_key:
        session_key = str(uuid.uuid4())
        session[SESSION_CART_KEY] = session_key
        session.modified = True
    cart = Cart.objects.filter(session_key=session_key, user=None, checked_out=False).first()
    if cart:
        return cart, False
    cart = Cart.objects.create(session_key=session_key, checked_out=False)
    return cart, True

def merge_session_cart_into_user(request, user):

    session = request.session
    session_key = session.get(SESSION_CART_KEY)
    if not session_key:
        return None

    guest_cart = Cart.objects.filter(session_key=session_key, user__isnull=True).first()
    if not guest_cart:
        return None

    user_cart = Cart.objects.filter(user=user).order_by('-updated_at').first()
    if not user_cart:
        user_cart = Cart.objects.create(user=user)


    # merge items
    with transaction.atomic():
        for item in guest_cart.items.select_related("product"):
            existing, created = CartItem.objects.get_or_create(
                cart=user_cart, product=item.product,
                defaults={"quantity": item.quantity}
            )
            if not created:
                existing.quantity += item.quantity
                existing.save(update_fields=["quantity"])
        # delete guest cart
        guest_cart.delete()
    # remove session key
    try:
        del session[SESSION_CART_KEY]
        session.modified = True
    except KeyError:
        pass
    return user_cart

def checkout_cart(cart):
    cart.checked_out = True
    cart.clear()