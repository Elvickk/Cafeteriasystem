from ..models import PaymentMethod
from .card import CardPaymentService
from .mpesa import MpesaService


def build_gateways():
    """The providers the facade can use, by payment method."""
    return {
        PaymentMethod.MPESA: MpesaService(),
        PaymentMethod.CARD: CardPaymentService(),
    }
