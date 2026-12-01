from rest_framework import serializers

from apps.users.models import Role

from .models import Payment, PaymentMethod, PaymentStatus

FRIENDLY = {
    PaymentStatus.PENDING: "Check your phone and enter your M-Pesa PIN to finish paying.",
    PaymentStatus.SUCCESS: "Payment received. Thank you!",
    PaymentStatus.FAILED: "The payment did not go through. You can try again.",
    PaymentStatus.CANCELLED: "The payment request was cancelled. You can try again.",
    PaymentStatus.TIMEOUT: "We did not get a response from M-Pesa. You can try again.",
}
REFUND_MESSAGE = "We received your payment but could not use it for this order. The cafeteria will refund you."
REVIEW_MESSAGE = "We received a payment that did not match the order total. Please contact the cafeteria."


class PaymentRequestSerializer(serializers.Serializer):
    """What a student sends to pay. There is no amount here on purpose: the order decides the amount."""

    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    phone_number = serializers.CharField(required=False, allow_blank=True)


class PaymentSerializer(serializers.ModelSerializer):
    order_reference = serializers.CharField(source="order.reference", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    message = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id", "order", "order_reference", "method", "amount", "status", "status_label", "message",
            "phone_number", "provider_receipt", "created_at", "completed_at",
        ]
        read_only_fields = fields

    def get_message(self, obj):
        if obj.failure_reason.startswith("REFUND REQUIRED"):
            return REFUND_MESSAGE
        if obj.failure_reason.startswith("REVIEW NEEDED"):
            return REVIEW_MESSAGE
        return FRIENDLY.get(obj.status, "")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        # The technical reason is for managers only. Students get the friendly message above.
        if request is not None and request.user.is_authenticated and request.user.role == Role.MANAGER:
            data["failure_reason"] = instance.failure_reason
        return data
