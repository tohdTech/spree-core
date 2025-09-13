# services/payments.py
import hashlib
import hmac
import json
import requests
from django.conf import settings
from django.urls import reverse

PAYSTACK_BASE = getattr(settings, "PAYSTACK_BASE_URL", "https://api.paystack.co")
PAYSTACK_SECRET_KEY = settings.PAYSTACK_SECRET_KEY  # required in your settings
PAYSTACK_INIT_URL = f"{PAYSTACK_BASE}/transaction/initialize"
PAYSTACK_VERIFY_URL = f"{PAYSTACK_BASE}/transaction/verify/"

def generate_reference(prefix="order"):
    import uuid
    return f"{prefix}_{uuid.uuid4().hex[:24]}"

def initialize_paystack_transaction(email: str, amount: int, reference: str, callback_url: str, metadata: dict = None):
    """
    amount: integer in kobo (if NGN). If using decimal, multiply by 100 before passing.
    Returns Paystack response (dict) or raises requests.HTTPError on network error.
    """
    headers = {
        "Authorization": f"Bearer {PAYSTACK_SECRET_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "email": email,
        "amount": amount,
        "reference": reference,
        "callback_url": callback_url,
        "metadata": metadata or {},
    }
    resp = requests.post(PAYSTACK_INIT_URL, headers=headers, json=payload, timeout=15)
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        # Log the error response for debugging
        try:
            print("Paystack error response:", resp.json())
        except Exception:
            print("Paystack error response (non-JSON):", resp.text)
        raise
    return resp.json()

def verify_paystack_signature(request):
    """
    Validate webhook signature from Paystack. Paystack uses x-paystack-signature header
    where signature is HMAC_SHA512(secret, request_body)
    """
    signature = request.headers.get("x-paystack-signature") or request.META.get("HTTP_X_PAYSTACK_SIGNATURE")
    if not signature:
        return False
    computed = hmac.new(PAYSTACK_SECRET_KEY.encode(), msg=request.body, digestmod=hashlib.sha512).hexdigest()
    return hmac.compare_digest(computed, signature)

def verify_transaction_with_paystack(reference):
    """
    Optionally verify transaction by calling Paystack verify endpoint.
    Returns transaction data if success or raises requests.HTTPError.
    """
    headers = {"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"}
    resp = requests.get(f"{PAYSTACK_VERIFY_URL}{reference}", headers=headers, timeout=15)
    resp.raise_for_status()
    return resp.json()
