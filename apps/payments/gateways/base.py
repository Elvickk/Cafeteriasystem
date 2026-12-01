"""
The common shape every payment provider must follow. The PaymentFacade talks only to this
interface, so adding a provider never changes the facade or the views.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class InitiationResult:
    """What the provider said when we asked it to start a payment."""

    accepted: bool
    checkout_request_id: str = ""
    merchant_request_id: str = ""
    message: str = ""  # technical reason when refused; for staff and logs, not for students
    raw_request: dict = field(default_factory=dict)  # never contains passwords or secrets
    raw_response: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderResult:
    """
    What a provider tells us about a payment, from a callback or from a status check.
    state is one of the PaymentStatus values: SUCCESS, FAILED, CANCELLED, TIMEOUT or PENDING.
    """

    checkout_request_id: str
    state: str
    result_code: int | None = None
    result_description: str = ""
    receipt: str = ""
    amount: Decimal | None = None
    phone_number: str = ""
    raw: dict = field(default_factory=dict)


class BasePaymentGateway(ABC):
    """One payment provider (M-Pesa, card, ...)."""

    method: str  # a PaymentMethod value

    @abstractmethod
    def is_configured(self) -> bool:
        """True when the provider's keys are present and it can be used."""

    @abstractmethod
    def validate_details(self, order, details: dict) -> dict:
        """Check and clean what the payer supplied (for M-Pesa, the phone number)."""

    @abstractmethod
    def initiate(self, payment, details: dict) -> InitiationResult:
        """Ask the provider to start collecting the money."""

    @abstractmethod
    def parse_callback(self, payload) -> ProviderResult:
        """Turn the provider's callback into a ProviderResult. Raise GatewayError if it is malformed."""

    @abstractmethod
    def query_status(self, payment) -> ProviderResult:
        """Ask the provider what happened to a payment. Return state PENDING if it cannot say yet."""
