from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.payments.models import Payment
from apps.users.models import Role
from apps.users.phone import normalize_phone

User = get_user_model()


class AttentionPaymentSerializer(serializers.ModelSerializer):
    """A payment a manager must look at: money to refund, or an amount that did not match."""

    order_reference = serializers.CharField(source="order.reference", read_only=True)
    order_status = serializers.CharField(source="order.status", read_only=True)
    student_name = serializers.CharField(source="order.student.full_name", read_only=True)
    student_email = serializers.CharField(source="order.student.email", read_only=True)
    student_phone = serializers.SerializerMethodField()
    kind = serializers.SerializerMethodField()
    reason = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id", "kind", "reason", "order", "order_reference", "order_status", "student_name",
            "student_email", "student_phone", "method", "amount", "status", "provider_receipt",
            "created_at", "completed_at",
        ]
        read_only_fields = fields

    def get_student_phone(self, obj):
        return obj.phone_number or obj.order.student.phone_number

    def get_kind(self, obj):
        return "REVIEW_NEEDED" if obj.failure_reason.startswith("REVIEW NEEDED") else "REFUND_REQUIRED"

    def get_reason(self, obj):
        if obj.failure_reason:
            return obj.failure_reason
        return "The order was cancelled after it was paid."


class ResolvePaymentSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=120, help_text="What you did, e.g. the M-Pesa reversal reference.")


class ManagedUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id", "email", "first_name", "last_name", "full_name", "phone_number", "student_number",
            "role", "is_active", "date_joined", "last_login",
        ]
        read_only_fields = fields


class CreateStaffSerializer(serializers.Serializer):
    """A manager creates a cafeteria staff account. The role is always STAFF."""

    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_phone_number(self, value):
        if not value:
            return ""
        try:
            return normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def create(self, validated_data):
        return User.objects.create_user(role=Role.STAFF, **validated_data)


class UpdateUserSerializer(serializers.Serializer):
    """What a manager may change on another person's account. MANAGER is never offered here."""

    is_active = serializers.BooleanField(required=False)
    role = serializers.ChoiceField(choices=[Role.STAFF, Role.STUDENT], required=False)
