from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.orders.exceptions import InvalidTransition, OrderError, OutOfStock
from apps.orders.models import Order, OrderStatus
from apps.orders.services import (
    MAX_DAYS_AHEAD,
    MAX_UNPAID_ORDERS,
    change_status,
    expire_unpaid_orders,
    mark_as_paid,
    place_order,
)
from apps.payments.models import Payment, PaymentMethod, PaymentStatus
from apps.users.models import Role

from .helpers import make_meal, make_user, order_lines, put_on_menu, reserved


class PlaceOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.beans = make_meal("Beans", 150)  # created first, so it is processed before Pilau
        cls.pilau = make_meal("Pilau", 350)

    def setUp(self):
        self.beans_row = put_on_menu(self.beans)  # unlimited
        self.pilau_row = put_on_menu(self.pilau, quantity=10)

    def test_total_is_worked_out_by_the_server_and_stock_is_reserved(self):
        order = place_order(self.s1, order_lines((self.pilau, 2), (self.beans, 1)))

        self.assertEqual(order.status, OrderStatus.PLACED)
        self.assertEqual(order.total_amount, Decimal("850"))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(reserved(self.pilau_row), 2)
        self.assertEqual(reserved(self.beans_row), 1)
        entry = order.status_history.get()
        self.assertEqual(entry.to_status, OrderStatus.PLACED)
        self.assertEqual(entry.changed_by, self.s1)

    def test_a_later_price_change_does_not_alter_an_existing_order(self):
        order = place_order(self.s1, order_lines((self.pilau, 1)))
        self.pilau.price = Decimal("500")
        self.pilau.save()

        item = order.items.get()
        self.assertEqual(item.unit_price, Decimal("350"))
        self.assertEqual(item.meal_name, "Pilau")

    def test_asking_for_too_much_changes_nothing(self):
        self.pilau_row.daily_quantity = 5
        self.pilau_row.save()

        with self.assertRaises(OutOfStock):
            place_order(self.s1, order_lines((self.beans, 1), (self.pilau, 6)))

        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(reserved(self.beans_row), 0)  # beans were reserved first, then rolled back
        self.assertEqual(reserved(self.pilau_row), 0)

    def test_the_last_portion_goes_to_the_first_student(self):
        self.pilau_row.daily_quantity = 1
        self.pilau_row.save()

        place_order(self.s1, order_lines((self.pilau, 1)))
        with self.assertRaisesMessage(OutOfStock, "sold out"):
            place_order(self.s2, order_lines((self.pilau, 1)))

        self.assertEqual(reserved(self.pilau_row), 1)
        self.assertEqual(Order.objects.count(), 1)

    def test_a_meal_that_is_not_on_the_menu_is_refused(self):
        samosa = make_meal("Samosa", 50)  # no menu entry for today
        with self.assertRaisesMessage(OrderError, "not on the menu"):
            place_order(self.s1, order_lines((samosa, 1)))

    def test_a_meal_switched_off_for_the_day_is_refused(self):
        self.pilau_row.is_available = False
        self.pilau_row.save()
        with self.assertRaisesMessage(OrderError, "not on the menu"):
            place_order(self.s1, order_lines((self.pilau, 1)))

    def test_a_retired_meal_is_refused(self):
        self.pilau.is_active = False
        self.pilau.save()
        with self.assertRaisesMessage(OrderError, "not on the menu"):
            place_order(self.s1, order_lines((self.pilau, 1)))

    def test_days_outside_the_allowed_window_are_refused(self):
        today = timezone.localdate()
        for offset in (-1, MAX_DAYS_AHEAD + 1):
            with self.subTest(offset=offset):
                with self.assertRaisesMessage(OrderError, "days ahead"):
                    place_order(self.s1, order_lines((self.pilau, 1)), for_date=today + timedelta(days=offset))

    def test_ordering_for_a_future_day_reserves_that_days_stock(self):
        future = timezone.localdate() + timedelta(days=MAX_DAYS_AHEAD)
        future_row = put_on_menu(self.pilau, quantity=5, date=future)

        order = place_order(self.s1, order_lines((self.pilau, 1)), for_date=future)

        self.assertEqual(order.for_date, future)
        self.assertEqual(reserved(future_row), 1)
        self.assertEqual(reserved(self.pilau_row), 0)

    def test_a_student_cannot_hold_unlimited_unpaid_orders(self):
        for _ in range(MAX_UNPAID_ORDERS):
            place_order(self.s1, order_lines((self.beans, 1)))
        with self.assertRaisesMessage(OrderError, "unpaid orders"):
            place_order(self.s1, order_lines((self.beans, 1)))


class StatusRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)
        cls.pilau = make_meal("Pilau", 350)

    def setUp(self):
        self.row = put_on_menu(self.pilau, quantity=10)
        self.order = place_order(self.s1, order_lines((self.pilau, 3)))

    def fresh(self):
        return Order.objects.get(pk=self.order.pk)

    def test_student_cancels_own_unpaid_order_and_stock_comes_back(self):
        self.assertEqual(reserved(self.row), 3)
        change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)

        self.assertEqual(self.fresh().status, OrderStatus.CANCELLED)
        self.assertEqual(reserved(self.row), 0)
        self.assertEqual(self.order.status_history.count(), 2)

    def test_student_cannot_cancel_after_paying(self):
        mark_as_paid(self.order.pk)
        with self.assertRaises(PermissionDenied):
            change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)
        self.assertEqual(self.fresh().status, OrderStatus.PAID)
        self.assertEqual(reserved(self.row), 3)

    def test_student_cannot_touch_someone_elses_order(self):
        with self.assertRaises(PermissionDenied):
            change_status(self.order.pk, OrderStatus.CANCELLED, self.s2)

    def test_student_cannot_move_an_order_forward(self):
        for target in (OrderStatus.PAID, OrderStatus.PREPARING, OrderStatus.READY, OrderStatus.COLLECTED):
            with self.subTest(target=target):
                with self.assertRaises(PermissionDenied):
                    change_status(self.order.pk, target, self.s1)

    def test_nobody_can_mark_an_order_paid_through_change_status(self):
        for actor in (self.s1, self.staff, self.manager):
            with self.subTest(actor=actor.role):
                with self.assertRaises(PermissionDenied):
                    change_status(self.order.pk, OrderStatus.PAID, actor)
        self.assertEqual(self.fresh().status, OrderStatus.PLACED)

    def test_the_whole_kitchen_flow_is_recorded(self):
        mark_as_paid(self.order.pk)
        for target in (OrderStatus.PREPARING, OrderStatus.READY, OrderStatus.COLLECTED):
            change_status(self.order.pk, target, self.staff)

        order = self.fresh()
        self.assertEqual(order.status, OrderStatus.COLLECTED)
        self.assertIsNotNone(order.paid_at)
        steps = list(order.status_history.values_list("to_status", flat=True))
        self.assertEqual(steps, ["PLACED", "PAID", "PREPARING", "READY", "COLLECTED"])
        self.assertIsNone(order.status_history.get(to_status="PAID").changed_by)  # the system did it
        self.assertEqual(reserved(self.row), 3)  # collected food stays counted as sold

    def test_steps_cannot_be_skipped(self):
        with self.assertRaises(InvalidTransition):
            change_status(self.order.pk, OrderStatus.PREPARING, self.staff)  # not paid yet
        mark_as_paid(self.order.pk)
        for target in (OrderStatus.READY, OrderStatus.COLLECTED):
            with self.subTest(target=target):
                with self.assertRaises(InvalidTransition):
                    change_status(self.order.pk, target, self.staff)

    def test_final_statuses_cannot_change(self):
        change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)
        with self.assertRaises(InvalidTransition):
            change_status(self.order.pk, OrderStatus.PREPARING, self.staff)

        other = place_order(self.s1, order_lines((self.pilau, 1)))
        mark_as_paid(other.pk)
        for target in (OrderStatus.PREPARING, OrderStatus.READY, OrderStatus.COLLECTED):
            change_status(other.pk, target, self.staff)
        with self.assertRaises(InvalidTransition):
            change_status(other.pk, OrderStatus.CANCELLED, self.manager)

    def test_a_ready_order_cannot_be_cancelled(self):
        mark_as_paid(self.order.pk)
        change_status(self.order.pk, OrderStatus.PREPARING, self.staff)
        change_status(self.order.pk, OrderStatus.READY, self.staff)
        with self.assertRaises(InvalidTransition):
            change_status(self.order.pk, OrderStatus.CANCELLED, self.staff)

    def test_staff_can_cancel_a_paid_order_and_stock_comes_back(self):
        mark_as_paid(self.order.pk)
        change_status(self.order.pk, OrderStatus.CANCELLED, self.staff, note="Kitchen out of rice")
        self.assertEqual(self.fresh().status, OrderStatus.CANCELLED)
        self.assertEqual(reserved(self.row), 0)

    def test_mark_as_paid_twice_is_harmless(self):
        mark_as_paid(self.order.pk)
        first_paid_at = self.fresh().paid_at
        mark_as_paid(self.order.pk)

        self.assertEqual(self.fresh().paid_at, first_paid_at)
        self.assertEqual(self.order.status_history.filter(to_status="PAID").count(), 1)

    def test_a_cancelled_order_cannot_be_marked_paid(self):
        change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)
        with self.assertRaises(InvalidTransition):
            mark_as_paid(self.order.pk)


class ExpiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.pilau = make_meal("Pilau", 350)

    def setUp(self):
        self.row = put_on_menu(self.pilau, quantity=10)
        self.order = place_order(self.s1, order_lines((self.pilau, 2)))

    def fresh(self):
        return Order.objects.get(pk=self.order.pk)

    def later(self, minutes=16):
        return timezone.now() + timedelta(minutes=minutes)

    def test_an_old_unpaid_order_is_cancelled_and_stock_released(self):
        self.assertEqual(expire_unpaid_orders(now=self.later()), 1)

        self.assertEqual(self.fresh().status, OrderStatus.CANCELLED)
        self.assertEqual(reserved(self.row), 0)
        last = self.order.status_history.last()
        self.assertEqual(last.to_status, OrderStatus.CANCELLED)
        self.assertIsNone(last.changed_by)

    def test_a_recent_unpaid_order_is_left_alone(self):
        self.assertEqual(expire_unpaid_orders(now=self.later(5)), 0)
        self.assertEqual(self.fresh().status, OrderStatus.PLACED)

    def test_a_paid_order_never_expires(self):
        mark_as_paid(self.order.pk)
        self.assertEqual(expire_unpaid_orders(now=self.later(600)), 0)
        self.assertEqual(self.fresh().status, OrderStatus.PAID)

    def test_an_order_with_a_payment_in_progress_waits(self):
        payment = Payment.objects.create(
            order=self.order, method=PaymentMethod.MPESA,
            amount=self.order.total_amount, phone_number="254712345678",
        )
        self.assertEqual(expire_unpaid_orders(now=self.later()), 0)

        Payment.objects.filter(pk=payment.pk).update(status=PaymentStatus.FAILED)
        self.assertEqual(expire_unpaid_orders(now=self.later()), 1)

    def test_the_command_cancels_expired_orders(self):
        out = StringIO()
        call_command("expire_orders", "--minutes=0", stdout=out)
        self.assertIn("expired 1", out.getvalue())
        self.assertEqual(self.fresh().status, OrderStatus.CANCELLED)
