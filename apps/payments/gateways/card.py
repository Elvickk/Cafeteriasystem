"""
Card payments slot. Card payments are built in Phase 10. Until a provider is set up, this gateway
reports honestly that it is not available. It never pretends to take a payment.
"""
from ..exceptions import GatewayError, GatewayUnavailable
from ..models import PaymentMethod
from .base import BasePaymentGateway

NOT_READY = "Card payments are not available yet. Please pay with M-Pesa."


class CardPaymentService(BasePaymentGateway):
    method = PaymentMethod.CARD

    def is_configured(self):
        return False

    def validate_details(self, order, details):
        raise GatewayUnavailable(NOT_READY)

    def initiate(self, payment, details):
        raise GatewayUnavailable(NOT_READY)

    def parse_callback(self, payload):
        raise GatewayError("Card payments are not set up yet.")

    def query_status(self, payment):
        raise GatewayError("Card payments are not set up yet.")
