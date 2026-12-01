"""Payment errors. API errors become replies automatically; GatewayError stays inside the server."""
from rest_framework import status
from rest_framework.exceptions import APIException


class PaymentError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The payment could not be processed."
    default_code = "payment_error"


class PaymentConflict(PaymentError):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This payment cannot be started right now."
    default_code = "payment_conflict"


class GatewayUnavailable(PaymentError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "This payment method is not available right now."
    default_code = "gateway_unavailable"


class PaymentProviderError(PaymentError):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "The payment provider did not accept the request. Please try again."
    default_code = "provider_error"


class GatewayError(Exception):
    """A problem talking to a payment provider. The technical message is for our logs only."""

    def __init__(self, message, public_message="The payment provider could not be reached. Please try again."):
        super().__init__(message)
        self.public_message = public_message
