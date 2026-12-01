"""Small builders shared by the order tests."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.menu.models import Meal, MealAvailability
from apps.users.models import Role

User = get_user_model()


def make_user(role=Role.STUDENT, email=None):
    return User.objects.create_user(
        email=email or f"{role.lower()}@example.com", password="Str0ng-pass-123",
        first_name="Test", last_name=role.title(), phone_number="254712345678", role=role,
    )


def make_meal(name="Pilau", price=350, **extra):
    return Meal.objects.create(name=name, price=Decimal(price), **extra)


def put_on_menu(meal, quantity=None, date=None, available=True):
    """Offer a meal on a day. quantity=None means unlimited."""
    return MealAvailability.objects.create(
        meal=meal, date=date or timezone.localdate(), is_available=available, daily_quantity=quantity
    )


def order_lines(*pairs):
    """order_lines((pilau, 2), (beans, 1)) -> the list that place_order expects."""
    return [{"meal": meal, "quantity": quantity} for meal, quantity in pairs]


def reserved(row):
    """The reserved count as it is in the database right now."""
    return MealAvailability.objects.get(pk=row.pk).quantity_reserved
