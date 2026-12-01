"""
MpesaService: the Safaricom Daraja "M-Pesa Express" (STK Push) gateway.

What happens, in order:
  1. We ask Daraja for an access token (cached for almost an hour).
  2. We send an STK Push. The student's phone shows a prompt asking for their M-Pesa PIN.
  3. Safaricom later POSTs the result to our callback URL.
  4. If the callback never arrives, we can ask Daraja directly with the STK Push Query.

All keys come from environment variables (see conf.py). Nothing secret appears in code or logs.
"""
import base64
import logging
from decimal import Decimal, InvalidOperation

import requests
from django.core.cache import cache
from django.utils import timezone

from apps.users.phone import normalize_phone

from .. import conf
from ..exceptions import GatewayError, PaymentError
from ..models import PaymentMethod, PaymentStatus
from .base import BasePaymentGateway, InitiationResult, ProviderResult

logger = logging.getLogger(__name__)

TOKEN_CACHE_KEY = "daraja-access-token"
TIMEOUT = (5, 30)  # seconds to connect, seconds to wait for a reply


def _number(value):
    """Daraja wants numbers for shortcodes and phone numbers."""
    text = str(value)
    return int(text) if text.isdigit() else text


class MpesaService(BasePaymentGateway):
    method = PaymentMethod.MPESA

    def __init__(self, session=None):
        # `session` is anything with get() and post(). Tests pass a fake so no real request is made.
        self.session = session or requests

    def is_configured(self):
        return conf.daraja_config().is_complete

    # ----------------------------------------------------------------- the payer's details
    def validate_details(self, order, details):
        try:
            phone = normalize_phone((details or {}).get("phone_number"))
        except ValueError as exc:
            raise PaymentError(str(exc))
        return {"phone_number": phone}

    # ----------------------------------------------------------------- talking to Daraja
    @staticmethod
    def _json(response):
        try:
            data = response.json()
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _get_token(self, force=False):
        if not force:
            token = cache.get(TOKEN_CACHE_KEY)
            if token:
                return token
        cfg = conf.daraja_config()
        try:
            response = self.session.get(
                f"{cfg.base_url}/oauth/v1/generate",
                params={"grant_type": "client_credentials"},
                auth=(cfg.consumer_key, cfg.consumer_secret),
                timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            raise GatewayError(f"Could not reach Daraja for a token: {exc.__class__.__name__}")
        data = self._json(response)
        token = data.get("access_token")
        if response.status_code != 200 or not token:
            raise GatewayError(f"Daraja refused the token request (HTTP {response.status_code}).")
        try:
            lifetime = int(data.get("expires_in", 3599))
        except (TypeError, ValueError):
            lifetime = 3599
        cache.set(TOKEN_CACHE_KEY, token, max(lifetime - 120, 60))
        return token

    def _post(self, path, body):
        cfg = conf.daraja_config()
        response = None
        for attempt in (1, 2):
            token = self._get_token(force=(attempt == 2))
            try:
                response = self.session.post(
                    f"{cfg.base_url}{path}",
                    json=body,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    timeout=TIMEOUT,
                )
            except requests.RequestException as exc:
                raise GatewayError(f"Could not reach Daraja: {exc.__class__.__name__}")
            if response.status_code == 401 and attempt == 1:
                cache.delete(TOKEN_CACHE_KEY)  # the token was rejected: get a fresh one and try once more
                continue
            break
        return response

    @staticmethod
    def _password(cfg):
        timestamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
        raw = f"{cfg.shortcode}{cfg.passkey}{timestamp}".encode()
        return base64.b64encode(raw).decode(), timestamp

    @staticmethod
    def _state_for(code):
        if code == 0:
            return PaymentStatus.SUCCESS
        if code == 1032:  # the customer cancelled the prompt
            return PaymentStatus.CANCELLED
        if code == 1037:  # the customer's phone could not be reached
            return PaymentStatus.TIMEOUT
        return PaymentStatus.FAILED

    # ----------------------------------------------------------------- the gateway interface
    def initiate(self, payment, details):
        cfg = conf.daraja_config()
        phone = _number(details["phone_number"])
        password, timestamp = self._password(cfg)
        suffix = payment.order.reference.split("-")[-1]
        body = {
            "BusinessShortCode": _number(cfg.shortcode),
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": cfg.transaction_type,
            "Amount": int(payment.amount),  # whole shillings only
            "PartyA": phone,
            "PartyB": _number(cfg.shortcode),
            "PhoneNumber": phone,
            "CallBackURL": cfg.callback_url,
            "AccountReference": f"CAF-{suffix}"[:12],  # Daraja allows 12 characters
            "TransactionDesc": "Cafeteria"[:13],  # and 13 here
        }
        response = self._post("/mpesa/stkpush/v1/processrequest", body)
        data = self._json(response)

        # What we keep in our logs: no password, and the secret part of the callback URL hidden.
        logged = {k: v for k, v in body.items() if k != "Password"}
        logged["CallBackURL"] = f"{cfg.callback_base_url.rstrip('/')}/api/payments/mpesa/callback/<hidden>/"

        accepted = (
            response.status_code == 200
            and str(data.get("ResponseCode")) == "0"
            and bool(data.get("CheckoutRequestID"))
        )
        message = ""
        if not accepted:
            message = str(
                data.get("errorMessage") or data.get("ResponseDescription") or f"HTTP {response.status_code}"
            )
        return InitiationResult(
            accepted=accepted,
            checkout_request_id=str(data.get("CheckoutRequestID", "")),
            merchant_request_id=str(data.get("MerchantRequestID", "")),
            message=message,
            raw_request=logged,
            raw_response=data,
        )

    def parse_callback(self, payload):
        try:
            callback = payload["Body"]["stkCallback"]
            if not isinstance(callback, dict):
                raise TypeError("stkCallback is not an object")
            checkout_id = str(callback["CheckoutRequestID"])
            code = int(callback["ResultCode"])
        except (KeyError, TypeError, ValueError):
            raise GatewayError("Malformed M-Pesa callback.")

        items = {}
        metadata = callback.get("CallbackMetadata")
        if isinstance(metadata, dict):
            for item in metadata.get("Item") or []:
                if isinstance(item, dict) and "Name" in item:
                    items[item["Name"]] = item.get("Value")

        receipt = str(items.get("MpesaReceiptNumber") or "")
        amount = None
        if items.get("Amount") is not None:
            try:
                amount = Decimal(str(items["Amount"]))
            except InvalidOperation:
                raise GatewayError("M-Pesa callback has an unreadable amount.")

        state = self._state_for(code)
        if state == PaymentStatus.SUCCESS and (not receipt or amount is None):
            # A real success always carries a receipt and an amount. Without them we cannot verify it.
            raise GatewayError("M-Pesa success callback without a receipt or an amount.")

        return ProviderResult(
            checkout_request_id=checkout_id,
            state=state,
            result_code=code,
            result_description=str(callback.get("ResultDesc", "")),
            receipt=receipt,
            amount=amount,
            phone_number=str(items.get("PhoneNumber") or ""),
            raw=payload if isinstance(payload, dict) else {},
        )

    def query_status(self, payment):
        cfg = conf.daraja_config()
        password, timestamp = self._password(cfg)
        body = {
            "BusinessShortCode": _number(cfg.shortcode),
            "Password": password,
            "Timestamp": timestamp,
            "CheckoutRequestID": payment.checkout_request_id,
        }
        response = self._post("/mpesa/stkpushquery/v1/query", body)
        data = self._json(response)
        try:
            code = int(data["ResultCode"])
        except (KeyError, TypeError, ValueError):
            # Still being processed, or Daraja returned an error. Either way: we do not know yet.
            return ProviderResult(
                checkout_request_id=payment.checkout_request_id, state=PaymentStatus.PENDING, raw=data
            )
        return ProviderResult(
            checkout_request_id=payment.checkout_request_id,
            state=self._state_for(code),
            result_code=code,
            result_description=str(data.get("ResultDesc", "")),
            raw=data,
        )
