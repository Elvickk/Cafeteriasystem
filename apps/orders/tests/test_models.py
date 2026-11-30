import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.menu.models import Meal
from apps.orders.models import Order, OrderItem, OrderStatus


def make_student(email="student@example.com"):
    return get_user_model().objects.create_user(
        email=email, password="Str0ng-pass-123", first_name="Sam", last_name="Student", phone_number="254712345678"
    )


class OrderTests(TestCase):
    def setUp(self):
        self.student = make_student()

    def test_new_order_starts_as_placed_with_a_reference(self):
        order = Order.objects.create(student=self.student, total_amount=Decimal("350"))
        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertRegex(order.reference, r"^ORD-\d{8}-[A-HJ-NP-Z2-9]{6}$")

    def test_references_are_unique(self):
        refs = {Order.objects.create(student=self.student).reference for _ in range(20)}
        self.assertEqual(len(refs), 20)

    def test_allowed_status_moves(self):
        order = Order(status=OrderStatus.PLACED)
        self.assertTrue(order.can_move_to(OrderStatus.PAID))
        self.assertTrue(order.can_move_to(OrderStatus.CANCELLED))
        self.assertFalse(order.can_move_to(OrderStatus.READY))  # cannot skip steps

    def test_final_statuses_cannot_change(self):
        for final in (OrderStatus.COLLECTED, OrderStatus.CANCELLED):
            order = Order(status=final)
            for target in OrderStatus.values:
                self.assertFalse(order.can_move_to(target))

    def test_ready_order_cannot_be_cancelled(self):
        self.assertFalse(Order(status=OrderStatus.READY).can_move_to(OrderStatus.CANCELLED))


class OrderItemTests(TestCase):
    def setUp(self):
        self.student = make_student()
        self.order = Order.objects.create(student=self.student)
        self.meal = Meal.objects.create(name="Chapati and Beans", price=Decimal("350"))

    def make_item(self, **extra):
        data = dict(order=self.order, meal=self.meal, meal_name=self.meal.name, unit_price=self.meal.price, quantity=2)
        data.update(extra)
        return OrderItem.objects.create(**data)

    def test_line_total(self):
        self.assertEqual(self.make_item().line_total, Decimal("700"))

    def test_same_meal_cannot_appear_twice_in_one_order(self):
        self.make_item()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_item()

    def test_quantity_zero_is_refused(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            self.make_item(quantity=0)

    def test_meal_in_an_order_cannot_be_deleted(self):
        self.make_item()
        with self.assertRaises(ProtectedError):
            self.meal.delete()