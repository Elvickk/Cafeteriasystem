"""
PaymentFacade: the one door every payment goes through.

The rest of the system (views, commands) never talks to M-Pesa or any provider directly. It asks
the facade, and the facade picks the right gateway and enforces the money rules:

  * the amount always comes from the order, never from the client
  * an order has at most one payment in progress
  * an order becomes PAID only when a provider confirms the money, never when a request is sent
  * a repeated callback changes nothing
  * money that arrives for an order that cannot use it is recorded and flagged "REFUND REQUIRED"
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.orders.models import Order, OrderStatus
from apps.orders.services import mark_as_paid
from core.db_retry import retry_on_deadlock

from .exceptions import (
    GatewayError,
    GatewayUnavailable,
    PaymentConflict,
    PaymentError,
    PaymentProviderError,
)
from .gateways import build_gateways
from .models import (
    Payment,
    PaymentMethod,
    PaymentStatus,
    PaymentTransaction,
    TransactionEvent,
    TransactionOutcome,
)

logger = logging.getLogger(__name__)

UNKNOWN_PAYMENT = "UNKNOWN_PAYMENT"
QUERY_AFTER_SECONDS = 90  # no callback yet? start asking Safaricom directly
GIVE_UP_AFTER_SECONDS = 180  # still nothing? mark the payment timed out


class PaymentFacade:
    def __init__(self, gateways=None):
        self._gateways = gateways if gateways is not None else build_gateways()

    # ------------------------------------------------------------------ helpers
    def _gateway(self, method, *, must_be_configured=True):
        gateway = self._gateways.get(method)
        if gateway is None:
            raise PaymentError("Choose a valid payment method.")
        if must_be_configured and not gateway.is_configured():
            raise GatewayUnavailable(f"{PaymentMethod(method).label} payments are not available right now.")
        return gateway

    # ------------------------------------------------------------------ 1. start a payment
    def initiate_payment(self, order, method, details=None):
        """
        Start paying for an order. Returns a PENDING payment.
        Note: this never marks the order as paid. Only a confirmation from the provider does that.
        """
        gateway = self._gateway(method)

        # Step 1, short transaction: check the order and record the attempt before any network call,
        # so a second click sees the pending payment and is refused.
        with transaction.atomic():
            locked = Order.objects.select_for_update().get(pk=order.pk)
            if locked.status != OrderStatus.PLACED:
                raise PaymentConflict("Only an unpaid order can be paid for.")
            if Payment.objects.filter(order=locked, status=PaymentStatus.PENDING).exists():
                raise PaymentConflict("A payment for this order is already in progress. Check your phone.")
            cleaned = gateway.validate_details(locked, details or {})
            payment = Payment.objects.create(
                order=locked,
                method=method,
                amount=locked.total_amount,  # always from the order, never from the client
                phone_number=cleaned.get("phone_number", ""),
            )

        # Step 2, outside any transaction: the slow network call to the provider.
        try:
            result = gateway.initiate(payment, cleaned)
        except GatewayError as exc:
            logger.warning("Payment %s could not be started: %s", payment.pk, exc)
            self._fail_new_payment(payment.pk, f"Could not reach the provider: {exc}")
            raise PaymentProviderError(exc.public_message)

        # Step 3: store what the provider said.
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
            accepted = result.accepted and bool(result.checkout_request_id)
            PaymentTransaction.objects.create(
                payment=payment,
                event_type=TransactionEvent.REQUEST,
                result_description=(result.message or "")[:255],
                raw_payload={"request": result.raw_request, "response": result.raw_response},
                outcome=TransactionOutcome.RECEIVED if accepted else TransactionOutcome.REJECTED,
            )
            if accepted:
                payment.checkout_request_id = result.checkout_request_id
                payment.merchant_request_id = result.merchant_request_id
                payment.save(update_fields=["checkout_request_id", "merchant_request_id", "updated_at"])
            else:
                payment.status = PaymentStatus.FAILED
                payment.failure_reason = (result.message or "The provider did not accept the request.")[:255]
                payment.completed_at = timezone.now()
                payment.save(update_fields=["status", "failure_reason", "completed_at", "updated_at"])
        if not accepted:
            raise PaymentProviderError("The payment request was not accepted. Check your phone number and try again.")
        return payment

    def _fail_new_payment(self, payment_id, reason):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment_id)
            if payment.status == PaymentStatus.PENDING:
                payment.status = PaymentStatus.FAILED
                payment.failure_reason = reason[:255]
                payment.completed_at = timezone.now()
                payment.save(update_fields=["status", "failure_reason", "completed_at", "updated_at"])
            PaymentTransaction.objects.create(
                payment=payment,
                event_type=TransactionEvent.REQUEST,
                result_description=reason[:255],
                raw_payload={"error": reason},
                outcome=TransactionOutcome.REJECTED,
            )

    # ------------------------------------------------------------------ 2. the provider's callback
    def handle_callback(self, method, payload):
        """
        Process a provider callback. Returns what happened: APPLIED, DUPLICATE_IGNORED, REJECTED
        or UNKNOWN_PAYMENT. It never raises for bad input, so the callback URL always answers calmly.
        """
        gateway = self._gateway(method, must_be_configured=False)  # parsing needs no keys
        try:
            result = gateway.parse_callback(payload)
        except GatewayError as exc:
            logger.warning("Ignored a malformed %s callback: %s", method, exc)
            return TransactionOutcome.REJECTED

        payment_id = (
            Payment.objects.filter(method=method, checkout_request_id=result.checkout_request_id)
            .values_list("pk", flat=True)
            .first()
        )
        if payment_id is None:
            logger.warning("Callback for an unknown checkout request: %s", result.checkout_request_id)
            return UNKNOWN_PAYMENT
        return self._apply_result(payment_id, result, TransactionEvent.CALLBACK)

    # ------------------------------------------------------------------ 3. asking the provider
    def check_status(self, payment):
        """Ask the provider about a pending payment and apply a final answer. Returns the fresh payment."""
        payment = Payment.objects.get(pk=payment.pk)
        if payment.status != PaymentStatus.PENDING or not payment.checkout_request_id:
            return payment
        gateway = self._gateways.get(payment.method)
        if gateway is None or not gateway.is_configured():
            return payment
        try:
            result = gateway.query_status(payment)
        except GatewayError as exc:
            logger.warning("Status check for payment %s failed: %s", payment.pk, exc)
            return payment
        if result.state != PaymentStatus.PENDING:
            self._apply_result(payment.pk, result, TransactionEvent.STATUS_QUERY)
        return Payment.objects.get(pk=payment.pk)

    def expire_pending(self, now=None):
        """
        Housekeeping for payments whose callback never came: ask the provider, and give up after
        a while. Run it every 30 seconds or so with: python manage.py expire_payments --loop 30
        """
        now = now or timezone.now()
        query_cutoff = now - timedelta(seconds=QUERY_AFTER_SECONDS)
        stale = list(
            Payment.objects.filter(status=PaymentStatus.PENDING, created_at__lt=query_cutoff)
            .values_list("pk", "created_at", "method")
        )
        timed_out = 0
        for pk, created_at, method in stale:
            payment = self.check_status(Payment.objects.get(pk=pk))
            # A card payment may take longer than a phone prompt, so each gateway can set its own limit.
            gateway = self._gateways.get(method)
            wait = getattr(gateway, "give_up_seconds", GIVE_UP_AFTER_SECONDS)
            if payment.status == PaymentStatus.PENDING and created_at < now - timedelta(seconds=wait):
                timed_out += self._time_out(pk)
        return {"checked": len(stale), "timed_out": timed_out}

    @retry_on_deadlock()
    def _time_out(self, payment_id):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment_id)
            if payment.status != PaymentStatus.PENDING:
                return 0
            reason = "No response from the provider in time."
            payment.status = PaymentStatus.TIMEOUT
            payment.failure_reason = reason
            payment.completed_at = timezone.now()
            payment.save(update_fields=["status", "failure_reason", "completed_at", "updated_at"])
            PaymentTransaction.objects.create(
                payment=payment,
                event_type=TransactionEvent.STATUS_QUERY,
                result_description=reason,
                outcome=TransactionOutcome.APPLIED,
            )
            return 1

    # ------------------------------------------------------------------ applying a provider's answer
    @retry_on_deadlock()
    def _apply_result(self, payment_id, result, event_type):
        """
        Apply a ProviderResult to a payment. Locks the order first, then the payment, always in that
        order, so two callbacks (or a callback and a payment start) can never deadlock or double-apply.
        """
        with transaction.atomic():
            order_id = Payment.objects.values_list("order_id", flat=True).get(pk=payment_id)
            order = Order.objects.select_for_update().get(pk=order_id)
            payment = Payment.objects.select_for_update().get(pk=payment_id)

            def log(outcome):
                PaymentTransaction.objects.create(
                    payment=payment,
                    event_type=event_type,
                    result_code=result.result_code,
                    result_description=(result.result_description or "")[:255],
                    raw_payload=result.raw or {},
                    outcome=outcome,
                )
                return outcome

            if result.state == PaymentStatus.SUCCESS:
                return self._apply_success(payment, order, result, log)
            return self._apply_failure(payment, result, log)

    @staticmethod
    def _receipt_is_free(receipt, payment):
        return not Payment.objects.filter(provider_receipt=receipt).exclude(pk=payment.pk).exists()

    def _apply_success(self, payment, order, result, log):
        # A repeat of a success we already applied changes nothing (it may only add a missing receipt).
        if payment.status == PaymentStatus.SUCCESS:
            if result.receipt and not payment.provider_receipt and self._receipt_is_free(result.receipt, payment):
                payment.provider_receipt = result.receipt
                payment.save(update_fields=["provider_receipt", "updated_at"])
                return log(TransactionOutcome.APPLIED)
            return log(TransactionOutcome.DUPLICATE_IGNORED)

        # The provider must report exactly the amount we asked for.
        if result.amount is not None and result.amount != payment.amount:
            payment.status = PaymentStatus.FAILED
            payment.failure_reason = (
                f"REVIEW NEEDED: the provider reported {result.amount} but {payment.amount} was expected."
            )
            payment.completed_at = timezone.now()
            if result.receipt and self._receipt_is_free(result.receipt, payment):
                payment.provider_receipt = result.receipt
            payment.save()
            return log(TransactionOutcome.REJECTED)

        # One M-Pesa receipt can confirm only one payment.
        if result.receipt and not self._receipt_is_free(result.receipt, payment):
            return log(TransactionOutcome.REJECTED)

        now = timezone.now()
        receipt = result.receipt or None

        if order.status == OrderStatus.PLACED:
            payment.status = PaymentStatus.SUCCESS
            payment.confirmed_order = order
            payment.provider_receipt = receipt
            payment.failure_reason = ""
            payment.completed_at = now
            payment.save()
            mark_as_paid(order.pk, note=f"{payment.get_method_display()} receipt {receipt}" if receipt else "Payment confirmed")
            return log(TransactionOutcome.APPLIED)

        if order.status == OrderStatus.CANCELLED and not Payment.objects.filter(confirmed_order=order).exists():
            # The money arrived, but the order was cancelled (for example it expired). Record it and flag a refund.
            payment.status = PaymentStatus.SUCCESS
            payment.confirmed_order = order
            payment.provider_receipt = receipt
            payment.failure_reason = "REFUND REQUIRED: the payment arrived after the order was cancelled."
            payment.completed_at = now
            payment.save()
            return log(TransactionOutcome.APPLIED)

        # The order is already paid by another payment: this one is a second payment for the same order.
        payment.provider_receipt = receipt
        payment.failure_reason = "REFUND REQUIRED: the order was already paid by another payment."
        payment.completed_at = payment.completed_at or now
        payment.save()
        return log(TransactionOutcome.REJECTED)

    def _apply_failure(self, payment, result, log):
        # A failure never undoes a success, and a repeated failure changes nothing.
        if payment.status != PaymentStatus.PENDING:
            return log(TransactionOutcome.DUPLICATE_IGNORED)
        if result.state in (PaymentStatus.CANCELLED, PaymentStatus.TIMEOUT):
            payment.status = result.state
        else:
            payment.status = PaymentStatus.FAILED
        payment.failure_reason = (result.result_description or "The payment did not go through.")[:255]
        payment.completed_at = timezone.now()
        payment.save(update_fields=["status", "failure_reason", "completed_at", "updated_at"])
        return log(TransactionOutcome.APPLIED)
