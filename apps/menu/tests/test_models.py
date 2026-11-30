from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.menu.models import Meal, MealAvailability


class MealTests(TestCase):
    def test_fractional_price_is_rejected(self):
        meal = Meal(name="Pilau", price=Decimal("350.50"))
        with self.assertRaises(ValidationError):
            meal.full_clean()

    def test_whole_shilling_price_is_accepted(self):
        meal = Meal(name="Pilau", price=Decimal("350"))
        meal.full_clean()  # raises nothing


class MealAvailabilityTests(TestCase):
    def setUp(self):
        self.meal = Meal.objects.create(name="Rice and Beans", price=Decimal("200"))
        self.today = timezone.localdate()

    def test_remaining_quantity(self):
        row = MealAvailability.objects.create(meal=self.meal, date=self.today, daily_quantity=10, quantity_reserved=4)
        self.assertEqual(row.quantity_remaining, 6)

    def test_unlimited_quantity_has_no_remaining_count(self):
        row = MealAvailability.objects.create(meal=self.meal, date=self.today)
        self.assertIsNone(row.quantity_remaining)

    def test_database_refuses_to_reserve_more_than_daily_quantity(self):
        # MariaDB reports a failed CHECK rule as a database error.
        with self.assertRaises(DatabaseError), transaction.atomic():
            MealAvailability.objects.create(meal=self.meal, date=self.today, daily_quantity=5, quantity_reserved=6)

    def test_one_row_per_meal_per_day(self):
        MealAvailability.objects.create(meal=self.meal, date=self.today)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MealAvailability.objects.create(meal=self.meal, date=self.today)