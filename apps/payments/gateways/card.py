"""
CardPaymentService: card payments through Paystack's hosted checkout page.

What happens, in order:
  1. We ask Paystack to start a transaction (amount in KES cents, the student's email, a unique reference).
  2. Paystack gives us a checkout address. The student is sent there and types their card on
     Paystack's page. Card numbers NEVER reach our server, so we never store or log them.
  3. Paystack tells us the result with a signed webhook, and the browser returns to our site.
  4. Whatever the webhook says, we confirm by asking Paystack directly (the verify call) before
     we give the student anything. We also use that call when no webhook ever arrives.

The secret key comes from the environment (.env). It is never in the code, a log or a stored payload.
"""
import hashlib
import hmac
import json
import logging
import secrets
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import requests

from .. import conf
from ..exceptions import GatewayError, PaymentError
from ..models import PaymentMethod, PaymentStatus
from .base import BasePaymentGateway, InitiationResult, ProviderResult

logger = logging.getLogger(__name__)

TIMEOUT = (5, 30)  # seconds to connect, seconds to wait for a reply
RECEIPT_PREFIX = "PAYSTACK-"


def to_subunit(amount):
    """KES 350 -> 35000. Paystack counts in cents."""
    return int((Decimal(amount) * 100).to_integral_value())


def signature_is_valid(raw_body, signature):
    """Paystack signs each webhook: HMAC-SHA512 of the raw body, using our secret key."""
    key = conf.paystack_config().secret_key
    if not key or not signature:
        return False
    expected = hmac.new(key.encode(), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, str(signature).strip().lower())


class CardPaymentService(BasePaymentGateway):
    method = PaymentMethod.CARD
    give_up_seconds = 600  # a student may take a few minutes on the card page

    def __init__(self, session=None):
        # `session` is anything with get() and post(). Tests pass a fake so no real request is made.
        self.session = session or requests

    def is_configured(self):
        return conf.paystack_config().is_complete

    # ----------------------------------------------------------------- the payer's details
    def validate_details(self, order, details):
        email = (order.student.email or "").strip()
        if not email:
            raise PaymentError("Your account needs an email address to pay by card.")
        return {"email": email}

    # ----------------------------------------------------------------- talking to Paystack
    @staticmethod
    def _json(response):
        try:
            data = response.json()
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _headers(self):
        return {"Authorization": f"Bearer {conf.paystack_config().secret_key}", "Content-Type": "application/json"}

    def initiate(self, payment, details):
        cfg = conf.paystack_config()
        reference = f"cafe-{payment.pk}-{secrets.token_hex(6)}"  # unique, letters/digits/dash only
        body = {
            "email": details["email"],
            "amount": str(to_subunit(payment.amount)),
            "currency": cfg.currency,
            "reference": reference,
            "channels": ["card"],
            "metadata": json.dumps({"payment_id": payment.pk, "order": payment.order.reference}),
        }
        if cfg.return_url:
            body["callback_url"] = cfg.return_url
        try:
            response = self.session.post(
                f"{cfg.base_url}/transaction/initialize", json=body, headers=self._headers(), timeout=TIMEOUT
            )
        except requests.RequestException as exc:
            raise GatewayError(f"Could not reach Paystack: {exc.__class__.__name__}")

        data = self._json(response)
        if response.status_code in (401, 403):
            raise GatewayError("Paystack refused our secret key. Check PAYSTACK_SECRET_KEY.")
        if response.status_code >= 500:
            raise GatewayError(f"Paystack had a problem (HTTP {response.status_code}).")

        info = data.get("data") if isinstance(data.get("data"), dict) else {}
        url = info.get("authorization_url", "")
        accepted = response.status_code == 200 and data.get("status") is True and bool(url)
        safe_request = {k: v for k, v in body.items() if k != "email"}  # keep the student's email out of the log
        return InitiationResult(
            accepted=accepted,
            checkout_request_id=info.get("reference", reference) if accepted else "",
            merchant_request_id=info.get("access_code", "") if accepted else "",
            message="" if accepted else str(data.get("message", "Paystack did not accept the request."))[:255],
            raw_request=safe_request,
            raw_response={"authorization_url": url, "reference": info.get("reference", ""), "message": data.get("message", "")},
        )

    # ----------------------------------------------------------------- reading results
    @staticmethod
    def _result_from_data(data, expected_reference=None):
        """Turn Paystack's transaction data into a ProviderResult (used by verify and by the webhook)."""
        if not isinstance(data, dict) or not data.get("reference"):
            raise GatewayError("Malformed Paystack transaction.")
        reference = str(data["reference"])
        if expected_reference and reference != expected_reference:
            raise GatewayError("Paystack answered about a different reference.")
        status = str(data.get("status", "")).lower()
        description = str(data.get("gateway_response", ""))[:255]
        safe_raw = {
            "reference": reference, "status": status, "gateway_response": description,
            "amount": data.get("amount"), "currency": data.get("currency"), "id": data.get("id"),
        }

        if status == "success":
            try:
                amount = Decimal(str(data["amount"])) / 100
                receipt = f"{RECEIPT_PREFIX}{int(data['id'])}"
            except (KeyError, InvalidOperation, ValueError, TypeError):
                raise GatewayError("Paystack success without a usable amount or id.")
            if str(data.get("currency", "")).upper() != conf.paystack_config().currency:
                raise GatewayError("Paystack reported a different currency than we asked for.")
            return ProviderResult(reference, PaymentStatus.SUCCESS, None, description, receipt, amount, "", safe_raw)
        if status in ("failed", "reversed"):
            return ProviderResult(reference, PaymentStatus.FAILED, None, description or "The card payment failed.", raw=safe_raw)
        # abandoned, ongoing, pending, queued...: the student may still be on the card page.
        return ProviderResult(reference, PaymentStatus.PENDING, None, description, raw=safe_raw)

    def parse_callback(self, payload):
        if not isinstance(payload, dict) or payload.get("event") != "charge.success":
            raise GatewayError("Not a successful-charge event.")
        return self._result_from_data(payload.get("data"))

    def query_status(self, payment):
        reference = payment.checkout_request_id
        try:
            response = self.session.get(
                f"{conf.paystack_config().base_url}/transaction/verify/{quote(reference, safe='')}",
                headers=self._headers(), timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            raise GatewayError(f"Could not reach Paystack: {exc.__class__.__name__}")
        if response.status_code == 404:  # Paystack does not know it yet
            return ProviderResult(reference, PaymentStatus.PENDING)
        if response.status_code != 200:
            raise GatewayError(f"Paystack verify failed (HTTP {response.status_code}).")
        return self._result_from_data(self._json(response).get("data"), expected_reference=reference)
