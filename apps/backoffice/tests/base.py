"""Builders shared by the back-office tests."""
from rest_framework.test import APITestCase

from apps.orders.services import change_status, mark_as_paid, place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.models import Payment, PaymentStatus
from apps.users.models import Role


class BackofficeCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.s3 = make_user(Role.STUDENT, "s3@example.com")
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)
        cls.pilau = make_meal("Pilau", 350)
        cls.beans = make_meal("Beans", 150)

    def setUp(self):
        put_on_menu(self.pilau, quantity=50)
        put_on_menu(self.beans, quantity=50)

    def order(self, student, *pairs, paid=False, **kwargs):
        order = place_order(student, order_lines(*pairs), **kwargs)
        if paid:
            mark_as_paid(order.pk)
            order.refresh_from_db()
        return order

    def advance(self, order, *statuses):
        for status in statuses:
            change_status(order.pk, status, self.staff)
        order.refresh_from_db()
        return order

    def pay_record(self, order, status=PaymentStatus.SUCCESS, method="MPESA", reason="", receipt=None):
        """A payment row as the facade would have left it (these tests are about what managers see)."""
        confirmed = order if status == PaymentStatus.SUCCESS else None
        return Payment.objects.create(
            order=order, method=method, amount=order.total_amount, status=status,
            confirmed_order=confirmed, failure_reason=reason, provider_receipt=receipt,
            phone_number="254712345678",
        )

    def rows(self, response):
        data = response.data
        return data["results"] if isinstance(data, dict) and "results" in data else data
