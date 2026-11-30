"""Serializers turn JSON from the frontend into checked data, and users into JSON."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Role
from .phone import normalize_phone

User = get_user_model()


def clean_phone(value):
    try:
        return normalize_phone(value)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc))


class UserSerializer(serializers.ModelSerializer):
    """What the frontend may see about a user. Everything here is read-only."""

    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "full_name", "phone_number", "student_number", "role"]
        read_only_fields = fields


class RegisterSerializer(serializers.ModelSerializer):
    # Only the fields listed in Meta.fields are accepted. "role" is not one of them,
    # so nobody can register themselves as staff or manager.
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    phone_number = serializers.CharField()

    class Meta:
        model = User
        fields = ["email", "password", "first_name", "last_name", "phone_number", "student_number"]
        extra_kwargs = {
            "first_name": {"required": True, "allow_blank": False},
            "last_name": {"required": True, "allow_blank": False},
            "student_number": {"required": False},
        }

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return email

    def validate_phone_number(self, value):
        return clean_phone(value)

    def validate_student_number(self, value):
        return (value or "").strip() or None

    def validate(self, attrs):
        candidate = User(
            email=attrs.get("email", ""),
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(attrs["password"], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, role=Role.STUDENT, **validated_data)


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """The only things a user may change about themselves."""

    phone_number = serializers.CharField(required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone_number"]

    def validate_phone_number(self, value):
        return clean_phone(value)


class LoginSerializer(TokenObtainPairSerializer):
    """Normal JWT login, plus the user's details in the reply so the frontend can pick the right screen."""

    def validate(self, attrs):
        key = self.username_field  # "email"
        attrs[key] = (attrs.get(key) or "").strip().lower()
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()