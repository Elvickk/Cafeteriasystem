import json
import logging
import secrets

from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.views import APIView

from apps.orders.models import Order
from apps.users.models import Role
from apps.users.permissions import IsStudent

from core import ratelimit

from . import conf
from .facade import PaymentFacade
from .gateways.card import signature_is_valid
from .models import Payment, PaymentMethod, PaymentStatus
from .serializers import PaymentRequestSerializer, PaymentSerializer

logger = logging.getLogger(__name__)

PAY_STARTS_PER_WINDOW = 10  # payment starts per student
PAY_WINDOW_SECONDS = 600  # ...in 10 minutes. Stops anyone using us to spam phones with M-Pesa prompts.


def get_facade():
    """One place that builds the facade, so tests can swap in a fake provider."""
    return PaymentFacade()


def visible_payments(user):
    """Students see their own payments. Managers see all. Staff see none (they work from orders)."""
    payments = Payment.objects.select_related("order").prefetch_related("transactions")
    if user.role == Role.STUDENT:
        return payments.filter(order__student=user)
    if user.role == Role.MANAGER:
        return payments
    return payments.none()


class PayForOrderView(APIView):
    """POST /api/orders/<id>/pay/  {"method": "MPESA", "phone_number": "0712345678"}"""

    permission_classes = [IsStudent]

    def post(self, request, pk):
        ratelimit.enforce(
            f"pay-user:{request.user.pk}", PAY_STARTS_PER_WINDOW, PAY_WINDOW_SECONDS,
            "Too many payment attempts.",
        )
        # Only the student's own orders exist as far as this view is concerned.
        order = get_object_or_404(Order.objects.filter(student=request.user), pk=pk)
        serializer = PaymentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data.get("phone_number") or request.user.phone_number
        payment = get_facade().initiate_payment(
            order, serializer.validated_data["method"], {"phone_number": phone}
        )
        return Response(PaymentSerializer(payment, context={"request": request}).data, status=status.HTTP_202_ACCEPTED)


class PaymentListView(generics.ListAPIView):
    """GET /api/payments/  Filters: ?status=SUCCESS and ?order=<id>"""

    permission_classes = [IsAuthenticated]
    serializer_class = PaymentSerializer

    def get_queryset(self):
        payments = visible_payments(self.request.user)
        wanted = self.request.query_params.get("status")
        if wanted:
            wanted = wanted.upper()
            if wanted not in PaymentStatus.values:
                raise ValidationError({"status": f"Choose one of: {', '.join(PaymentStatus.values)}."})
            payments = payments.filter(status=wanted)
        order_id = self.request.query_params.get("order")
        if order_id and order_id.isdigit():
            payments = payments.filter(order_id=int(order_id))
        return payments.order_by("-created_at")


class PaymentDetailView(generics.RetrieveAPIView):
    """GET /api/payments/<id>/"""

    permission_classes = [IsAuthenticated]
    serializer_class = PaymentSerializer

    def get_queryset(self):
        return visible_payments(self.request.user)


class MpesaCallbackView(APIView):
    """
    POST /api/payments/mpesa/callback/<secret>/  Safaricom sends the payment result here.

    Safaricom does not sign its callbacks, so the URL itself carries a long secret that only
    Safaricom and we know. A wrong secret gets a plain 404. The body is still never trusted:
    the facade matches it to a payment we created and checks the amount and receipt.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, secret):
        expected = conf.daraja_config().callback_secret
        if not expected or not secrets.compare_digest(secret.encode(), expected.encode()):
            raise Http404()
        try:
            outcome = get_facade().handle_callback(PaymentMethod.MPESA, request.data)
            logger.info("M-Pesa callback handled: %s", outcome)
        except Exception:  # noqa: BLE001 - always acknowledge; the status check recovers a missed payment
            logger.exception("M-Pesa callback could not be processed")
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


class PaymentVerifyView(APIView):
    """
    POST /api/payments/<id>/verify/  Ask the provider about this payment right now.

    The frontend calls it when the student comes back from the card page, so the order turns
    Paid straight away even if the webhook is slow. Safe to call repeatedly.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        payment = get_object_or_404(visible_payments(request.user), pk=pk)
        payment = get_facade().check_status(payment)
        return Response(PaymentSerializer(payment, context={"request": request}).data)


class CardWebhookView(APIView):
    """
    POST /api/payments/card/webhook/  Paystack tells us a card payment succeeded.

    Paystack signs every webhook, so a missing or wrong signature gets 401 and nothing happens.
    Even a correctly signed message is not trusted for the outcome: we only read the reference from
    it, then ask Paystack directly (verify) and apply that answer.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        raw = request.body  # must be read before request.data
        if not signature_is_valid(raw, request.headers.get("x-paystack-signature", "")):
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        try:
            event = json.loads(raw)
            reference = event["data"]["reference"] if event.get("event") == "charge.success" else None
        except (ValueError, KeyError, TypeError, AttributeError):
            reference = None
        if reference:
            payment = Payment.objects.filter(method=PaymentMethod.CARD, checkout_request_id=str(reference)).first()
            if payment is None:
                logger.warning("Card webhook for an unknown reference: %s", reference)
            else:
                try:
                    outcome = get_facade().check_status(payment)
                    logger.info("Card webhook handled: payment %s is now %s", payment.pk, outcome.status)
                except Exception:  # noqa: BLE001 - always acknowledge; the expiry job re-checks it
                    logger.exception("Card webhook could not be processed")
        return Response({"received": True})
