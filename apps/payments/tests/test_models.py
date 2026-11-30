from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, transaction
from django.test import TestCase

from apps.orders.models import Order
from apps.payments.models import Payment, PaymentMethod, PaymentStatus


class PaymentConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = get_user_model().objects.create_user(
            email="student@example.com", password="Str0ng-pass-123",
            first_name="Sam", last_name="Student", phone_number="254712345678",
        )
        cls.order = Order.objects.create(student=cls.student, total_amount=Decimal("350"))

    def make_payment(self, **extra):
        data = dict(order=self.order, method=PaymentMethod.MPESA, amount=Decimal("350"), phone_number="254712345678")
        data.update(extra)
        return Payment.objects.create(**data)

    def test_new_payment_is_pending(self):
        self.assertEqual(self.make_payment().status, PaymentStatus.PENDING)

    def test_checkout_request_id_must_be_unique(self):
        self.make_payment(checkout_request_id="ws_CO_001")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_payment(checkout_request_id="ws_CO_001")

    def test_payments_without_checkout_id_do_not_clash(self):
        self.make_payment()
        self.make_payment()  # raises nothing: empty values do not count as duplicates

    def test_provider_receipt_must_be_unique(self):
        other = Order.objects.create(student=self.student, total_amount=Decimal("200"))
        self.make_payment(status=PaymentStatus.SUCCESS, confirmed_order=self.order, provider_receipt="NLJ7RT61SV")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_payment(order=other, status=PaymentStatus.SUCCESS, confirmed_order=other, provider_receipt="NLJ7RT61SV")

    def test_an_order_can_have_only_one_successful_payment(self):
        self.make_payment(status=PaymentStatus.SUCCESS, confirmed_order=self.order, provider_receipt="AAA111")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_payment(status=PaymentStatus.SUCCESS, confirmed_order=self.order, provider_receipt="BBB222")

    def test_success_requires_a_confirmed_order(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            self.make_payment(status=PaymentStatus.SUCCESS)

    def test_unfinished_payment_cannot_be_linked_as_confirmed(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            self.make_payment(status=PaymentStatus.PENDING, confirmed_order=self.order)

    def test_amount_must_be_positive(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            self.make_payment(amount=Decimal("0"))