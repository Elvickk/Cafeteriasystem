"""
Guards against slow-query bugs. A page of results must cost the same number of database queries
whether it holds 2 rows or 12: otherwise a busy lunch hour would run one query per order.
(Real timing is measured with tools/loadtest.py against a running server.)
"""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from apps.orders.services import mark_as_paid, place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.models import Payment, PaymentStatus, PaymentTransaction
from apps.users.models import Role


class QueryCountTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = make_user(Role.MANAGER)
        cls.staff = make_user(Role.STAFF)
        cls.pilau = make_meal("Pilau", 350)
        cls.beans = make_meal("Beans", 150)

    def setUp(self):
        put_on_menu(self.pilau, quantity=500)
        put_on_menu(self.beans, quantity=500)
        self.made = 0

    def queries(self, user, url, params=None):
        self.client.force_authenticate(user=user)
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(url, params or {})
        self.assertEqual(response.status_code, 200, response.data)
        return len(captured)

    def more_orders(self, how_many, paid=True, card=False):
        orders = []
        for _ in range(how_many):
            self.made += 1
            student = make_user(Role.STUDENT, f"load{self.made}@example.com")
            order = place_order(student, order_lines((self.pilau, 2), (self.beans, 1)))
            if paid:
                mark_as_paid(order.pk)
            if card:
                payment = Payment.objects.create(order=order, method="CARD", amount=order.total_amount)
                PaymentTransaction.objects.create(
                    payment=payment, event_type="REQUEST", raw_payload={"response": {"authorization_url": "https://pay.example/x"}}
                )
            orders.append(order)
        return orders

    def assert_constant(self, user, url, params=None, **order_options):
        self.more_orders(2, **order_options)
        small = self.queries(user, url, params)
        self.more_orders(10, **order_options)
        large = self.queries(user, url, params)
        self.assertEqual(small, large, f"{url} costs {small} queries for 2 rows but {large} for 12")

    def test_the_menu_is_one_query_however_long_it_is(self):
        for number in range(30):
            put_on_menu(make_meal(f"Meal {number}", 100 + number), quantity=10)
        self.assertLessEqual(self.queries(self.manager, "/api/menu/"), 2)

    def test_the_order_list_does_not_grow_with_the_number_of_orders(self):
        self.assert_constant(self.staff, "/api/orders/")

    def test_the_kitchen_queue_does_not_grow(self):
        self.assert_constant(self.staff, "/api/staff/queue/")

    def test_the_prep_list_is_a_fixed_cost(self):
        self.assert_constant(self.staff, "/api/staff/prep-list/")

    def test_the_payment_list_does_not_grow_even_with_card_payments_in_progress(self):
        self.assert_constant(self.manager, "/api/payments/", paid=False, card=True)

    def test_the_refund_list_does_not_grow(self):
        def refunds(count):
            for order in self.more_orders(count):
                Payment.objects.create(
                    order=order, method="MPESA", amount=order.total_amount, status=PaymentStatus.FAILED,
                    failure_reason="REVIEW NEEDED: test",
                )

        refunds(2)
        small = self.queries(self.manager, "/api/manager/payments/attention/")
        refunds(10)
        self.assertEqual(small, self.queries(self.manager, "/api/manager/payments/attention/"))

    def test_the_sales_report_is_a_small_fixed_number_of_queries(self):
        self.more_orders(12)
        self.assertLessEqual(self.queries(self.manager, "/api/manager/reports/summary/"), 10)
