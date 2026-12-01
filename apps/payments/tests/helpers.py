"""Builders shared by the payment tests. Nothing here ever talks to the real Safaricom."""
from apps.payments.gateways.mpesa import MpesaService
from apps.payments.gateways.base import InitiationResult, ProviderResult
from apps.payments.exceptions import GatewayError
from apps.payments.models import PaymentStatus

SECRET = "a-long-random-callback-secret-1234567890"

DARAJA_ENV = {
    "DARAJA_ENVIRONMENT": "sandbox",
    "DARAJA_CONSUMER_KEY": "key",
    "DARAJA_CONSUMER_SECRET": "secret",
    "DARAJA_SHORTCODE": "174379",
    "DARAJA_PASSKEY": "passkey",
    "DARAJA_CALLBACK_BASE_URL": "https://abc.ngrok-free.app",
    "DARAJA_CALLBACK_SECRET": SECRET,
}
BLANK_DARAJA_ENV = {name: "" for name in DARAJA_ENV}


class FakeMpesa(MpesaService):
    """
    The real M-Pesa parsing and rules, but no network. A test decides what the "provider" says
    by changing accept, fail_with and query_state.
    """

    def __init__(self):
        super().__init__()
        self.initiated = []
        self.accept = True
        self.fail_with = None
        self.query_state = PaymentStatus.PENDING

    def is_configured(self):
        return True

    def initiate(self, payment, details):
        self.initiated.append(payment.pk)
        if self.fail_with:
            raise GatewayError(self.fail_with)
        if not self.accept:
            return InitiationResult(
                accepted=False,
                message="Bad Request - Invalid PhoneNumber",
                raw_response={"errorCode": "400.002.02"},
            )
        return InitiationResult(
            accepted=True,
            checkout_request_id=f"ws_CO_{payment.pk:06d}",
            merchant_request_id=f"mr-{payment.pk}",
            raw_request={"Amount": int(payment.amount)},
            raw_response={"ResponseCode": "0"},
        )

    def query_status(self, payment):
        return ProviderResult(
            checkout_request_id=payment.checkout_request_id,
            state=self.query_state,
            result_code=None,
            raw={"query": "fake"},
        )


def mpesa_callback(checkout_id, code=0, amount=350, receipt="NLJ7RT61SV", description=None):
    """A callback shaped exactly like the ones Safaricom sends."""
    callback = {
        "MerchantRequestID": "mr-1",
        "CheckoutRequestID": checkout_id,
        "ResultCode": code,
        "ResultDesc": description or ("The service request is processed successfully." if code == 0 else "Request failed"),
    }
    if code == 0:
        callback["CallbackMetadata"] = {
            "Item": [
                {"Name": "Amount", "Value": amount},
                {"Name": "MpesaReceiptNumber", "Value": receipt},
                {"Name": "TransactionDate", "Value": 20261201101500},
                {"Name": "PhoneNumber", "Value": 254712345678},
            ]
        }
    return {"Body": {"stkCallback": callback}}
