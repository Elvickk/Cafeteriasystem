"""
Payments app: payment attempts and a log of everything the payment providers tell us.
Money rules are enforced by the database itself, not only by Python code.
"""
from django.db import models
from django.db.models import Q

from apps.users.models import phone_validator


class PaymentMethod(models.TextChoices):
    MPESA = "MPESA", "M-Pesa"
    CARD = "CARD", "Card"


class PaymentStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    SUCCESS = "SUCCESS", "Success"
    FAILED = "FAILED", "Failed"
    CANCELLED = "CANCELLED", "Cancelled by the payer"
    TIMEOUT = "TIMEOUT", "Timed out"


class Payment(models.Model):
    """One attempt to pay for an order. A retry after a failure is a new Payment row."""

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="payments")
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    phone_number = models.CharField(max_length=12, blank=True, validators=[phone_validator])

    # Identifiers from Safaricom. A callback is matched to its payment by checkout_request_id.
    merchant_request_id = models.CharField(max_length=100, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    # The M-Pesa receipt (for example NLJ7RT61SV). Empty until the payment succeeds, then unique.
    provider_receipt = models.CharField(max_length=50, unique=True, null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    # Set only when this payment succeeds. Because it is one-to-one, an order can never have
    # two successful payments: the database refuses the second one.
    confirmed_order = models.OneToOneField(
        "orders.Order", on_delete=models.PROTECT, null=True, blank=True, editable=False,
        related_name="confirmed_payment",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
            # SUCCESS exactly when confirmed_order is set.
            models.CheckConstraint(
                condition=(
                    Q(status="SUCCESS", confirmed_order__isnull=False)
                    | (~Q(status="SUCCESS") & Q(confirmed_order__isnull=True))
                ),
                name="success_if_and_only_if_confirmed_order",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["order", "status"]),
        ]

    def __str__(self):
        return f"Payment {self.pk} for {self.order.reference} ({self.status})"


class TransactionEvent(models.TextChoices):
    REQUEST = "REQUEST", "Request sent to provider"
    CALLBACK = "CALLBACK", "Callback received"
    STATUS_QUERY = "STATUS_QUERY", "Status check"


class TransactionOutcome(models.TextChoices):
    RECEIVED = "RECEIVED", "Received"
    APPLIED = "APPLIED", "Applied to the payment"
    DUPLICATE_IGNORED = "DUPLICATE_IGNORED", "Duplicate, ignored"
    REJECTED = "REJECTED", "Rejected"


class PaymentTransaction(models.Model):
    """Append-only log: every request we send and every message we get back."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="transactions")
    event_type = models.CharField(max_length=15, choices=TransactionEvent.choices)
    result_code = models.IntegerField(null=True, blank=True)
    result_description = models.CharField(max_length=255, blank=True)
    # The provider's message as received. Never put card numbers here: the card flow never sees them.
    raw_payload = models.JSONField(default=dict, blank=True)
    outcome = models.CharField(max_length=20, choices=TransactionOutcome.choices, default=TransactionOutcome.RECEIVED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["payment", "created_at"])]

    def __str__(self):
        return f"{self.event_type} for payment {self.payment_id} ({self.outcome})"