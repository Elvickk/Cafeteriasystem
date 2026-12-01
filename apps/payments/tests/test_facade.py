from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.orders.exceptions import InvalidTransition
from apps.orders.models import Order, OrderStatus
from apps.orders.services import change_status, mark_as_paid, place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.exceptions import GatewayUnavailable, PaymentConflict, PaymentError, PaymentProviderError
from apps.payments.facade import UNKNOWN_PAYMENT, PaymentFacade
from apps.payments.gateways.card import CardPaymentService
from apps.payments.models import Payment, PaymentMethod, PaymentStatus
from apps.users.models import Role

from .helpers import FakeMpesa, mpesa_callback


class FacadeTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.meal = make_meal("Pilau", 350)

    def setUp(self):
        put_on_menu(self.meal, quantity=20)
        self.fake = FakeMpesa()
        self.facade = PaymentFacade({PaymentMethod.MPESA: self.fake, PaymentMethod.CARD: CardPaymentService()})
        self.order = place_order(self.s1, order_lines((self.meal, 1)))

    def pay(self, order=None, phone="0712345678"):
        return self.facade.initiate_payment(order or self.order, "MPESA", {"phone_number": phone})

    def callback(self, payment, **kwargs):
        return self.facade.handle_callback("MPESA", mpesa_callback(payment.checkout_request_id, **kwargs))

    def fresh_order(self, order=None):
        return Order.objects.get(pk=(order or self.order).pk)

    def fresh(self, payment):
        return Payment.objects.get(pk=payment.pk)


class StartingPaymentTests(FacadeTestCase):
    def test_starting_a_payment_creates_a_pending_payment_and_never_marks_paid(self):
        payment = self.facade.initiate_payment(
            self.order, "MPESA", {"phone_number": "0712 345 678", "amount": 1}  # the client's amount is ignored
        )

        self.assertEqual(payment.status, PaymentStatus.PENDING)
        self.assertEqual(payment.amount, Decimal("350"))
        self.assertEqual(payment.phone_number, "254712345678")
        self.assertEqual(payment.checkout_request_id, f"ws_CO_{payment.pk:06d}")
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)  # a request is not a payment
        log = payment.transactions.get()
        self.assertEqual((log.event_type, log.outcome), ("REQUEST", "RECEIVED"))

    def test_a_second_payment_cannot_start_while_one_is_pending(self):
        self.pay()
        with self.assertRaises(PaymentConflict):
            self.pay()
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(len(self.fake.initiated), 1)

    def test_only_unpaid_orders_can_be_paid_for(self):
        paid = place_order(self.s1, order_lines((self.meal, 1)))
        mark_as_paid(paid.pk)
        cancelled = place_order(self.s1, order_lines((self.meal, 1)))
        change_status(cancelled.pk, OrderStatus.CANCELLED, self.s1)

        for order in (paid, cancelled):
            with self.subTest(status=self.fresh_order(order).status):
                with self.assertRaises(PaymentConflict):
                    self.pay(order)
        self.assertEqual(Payment.objects.count(), 0)

    def test_a_refusal_from_the_provider_fails_the_payment_and_allows_a_retry(self):
        self.fake.accept = False
        with self.assertRaises(PaymentProviderError):
            self.pay()
        failed = Payment.objects.get()
        self.assertEqual(failed.status, PaymentStatus.FAILED)
        self.assertIn("Invalid PhoneNumber", failed.failure_reason)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

        self.fake.accept = True
        self.assertEqual(self.pay().status, PaymentStatus.PENDING)

    def test_a_network_failure_fails_the_payment(self):
        self.fake.fail_with = "timed out"
        with self.assertRaises(PaymentProviderError):
            self.pay()
        failed = Payment.objects.get()
        self.assertEqual(failed.status, PaymentStatus.FAILED)
        self.assertIn("timed out", failed.failure_reason)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_a_bad_phone_number_creates_no_payment(self):
        with self.assertRaises(PaymentError):
            self.pay(phone="12345")
        self.assertEqual(Payment.objects.count(), 0)

    def test_card_is_honestly_unavailable_and_unknown_methods_are_refused(self):
        with self.assertRaises(GatewayUnavailable):
            self.facade.initiate_payment(self.order, "CARD", {})
        with self.assertRaises(PaymentError):
            self.facade.initiate_payment(self.order, "PAYPAL", {})
        self.assertEqual(Payment.objects.count(), 0)

    def test_an_order_cannot_be_cancelled_while_its_payment_is_pending(self):
        self.pay()
        with self.assertRaises(InvalidTransition):
            change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)


class CallbackTests(FacadeTestCase):
    def test_a_successful_callback_marks_the_payment_and_the_order_paid(self):
        payment = self.pay()

        outcome = self.callback(payment)

        self.assertEqual(outcome, "APPLIED")
        payment = self.fresh(payment)
        self.assertEqual(payment.status, PaymentStatus.SUCCESS)
        self.assertEqual(payment.provider_receipt, "NLJ7RT61SV")
        self.assertEqual(payment.confirmed_order, self.order)
        self.assertIsNotNone(payment.completed_at)
        order = self.fresh_order()
        self.assertEqual(order.status, OrderStatus.PAID)
        self.assertIsNotNone(order.paid_at)
        self.assertIsNone(order.status_history.get(to_status="PAID").changed_by)  # done by the system
        events = list(payment.transactions.values_list("event_type", "outcome"))
        self.assertEqual(events, [("REQUEST", "RECEIVED"), ("CALLBACK", "APPLIED")])

    def test_a_repeated_callback_changes_nothing(self):
        payment = self.pay()
        self.callback(payment)

        self.assertEqual(self.callback(payment), "DUPLICATE_IGNORED")

        self.assertEqual(self.fresh_order().status_history.filter(to_status="PAID").count(), 1)
        outcomes = list(payment.transactions.values_list("outcome", flat=True))
        self.assertEqual(outcomes, ["RECEIVED", "APPLIED", "DUPLICATE_IGNORED"])

    def test_a_callback_with_the_wrong_amount_does_not_pay_the_order(self):
        payment = self.pay()

        self.assertEqual(self.callback(payment, amount=349), "REJECTED")

        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)
        payment = self.fresh(payment)
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.assertIn("REVIEW NEEDED", payment.failure_reason)

    def test_the_student_cancelling_the_prompt_leaves_the_order_open_for_a_retry(self):
        payment = self.pay()
        self.assertEqual(self.callback(payment, code=1032, description="Request cancelled by user"), "APPLIED")

        self.assertEqual(self.fresh(payment).status, PaymentStatus.CANCELLED)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)
        self.assertEqual(self.pay().status, PaymentStatus.PENDING)  # a new attempt is allowed

    def test_insufficient_funds_fails_the_payment(self):
        payment = self.pay()
        self.callback(payment, code=1, description="The balance is insufficient for the transaction")
        payment = self.fresh(payment)
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.assertIn("insufficient", payment.failure_reason)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_an_unreachable_phone_times_the_payment_out(self):
        payment = self.pay()
        self.callback(payment, code=1037, description="DS timeout user cannot be reached")
        self.assertEqual(self.fresh(payment).status, PaymentStatus.TIMEOUT)

    def test_a_callback_for_an_unknown_payment_is_ignored(self):
        self.pay()
        outcome = self.facade.handle_callback("MPESA", mpesa_callback("ws_CO_does_not_exist"))
        self.assertEqual(outcome, UNKNOWN_PAYMENT)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_malformed_callbacks_are_rejected_and_change_nothing(self):
        payment = self.pay()
        bad_payloads = [
            {},
            {"Body": {}},
            "garbage",
            None,
            {"Body": {"stkCallback": {"CheckoutRequestID": "x"}}},
            # a "success" without a receipt or amount cannot be verified, so it is not trusted
            {"Body": {"stkCallback": {"CheckoutRequestID": payment.checkout_request_id, "ResultCode": 0, "ResultDesc": "ok"}}},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.facade.handle_callback("MPESA", payload), "REJECTED")
        self.assertEqual(self.fresh(payment).status, PaymentStatus.PENDING)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_a_failure_callback_never_undoes_a_success(self):
        payment = self.pay()
        self.callback(payment)

        self.assertEqual(self.callback(payment, code=1032), "DUPLICATE_IGNORED")

        self.assertEqual(self.fresh(payment).status, PaymentStatus.SUCCESS)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)

    def test_a_late_success_still_pays_an_order_that_is_still_open(self):
        payment = self.pay()
        self.callback(payment, code=1037)  # we were told the phone was unreachable...
        self.assertEqual(self.fresh(payment).status, PaymentStatus.TIMEOUT)

        self.assertEqual(self.callback(payment), "APPLIED")  # ...but the customer did pay

        self.assertEqual(self.fresh(payment).status, PaymentStatus.SUCCESS)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)

    def test_money_for_a_cancelled_order_is_recorded_and_flagged_for_refund(self):
        payment = self.pay()
        self.callback(payment, code=1037)
        change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)

        self.assertEqual(self.callback(payment), "APPLIED")

        payment = self.fresh(payment)
        self.assertEqual(payment.status, PaymentStatus.SUCCESS)
        self.assertTrue(payment.failure_reason.startswith("REFUND REQUIRED"))
        self.assertEqual(self.fresh_order().status, OrderStatus.CANCELLED)

    def test_a_second_payment_for_an_already_paid_order_is_flagged_not_applied(self):
        first = self.pay()
        self.callback(first, code=1037)
        second = self.pay()
        self.assertEqual(self.callback(second, receipt="BBB222"), "APPLIED")  # the order is now paid

        self.assertEqual(self.callback(first, receipt="AAA111"), "REJECTED")  # the first one pays late

        first = self.fresh(first)
        self.assertNotEqual(first.status, PaymentStatus.SUCCESS)
        self.assertEqual(first.provider_receipt, "AAA111")
        self.assertTrue(first.failure_reason.startswith("REFUND REQUIRED"))
        self.assertEqual(self.fresh(second).status, PaymentStatus.SUCCESS)
        self.assertEqual(self.fresh_order().status_history.filter(to_status="PAID").count(), 1)

    def test_one_receipt_can_never_confirm_two_payments(self):
        first = self.pay()
        self.callback(first, receipt="SAME123")
        other_order = place_order(self.s1, order_lines((self.meal, 1)))
        second = self.pay(other_order)

        self.assertEqual(self.callback(second, receipt="SAME123"), "REJECTED")

        self.assertEqual(self.fresh(second).status, PaymentStatus.PENDING)
        self.assertEqual(self.fresh_order(other_order).status, OrderStatus.PLACED)


class ProviderCheckTests(FacadeTestCase):
    def test_a_fresh_pending_payment_is_left_alone(self):
        payment = self.pay()
        self.assertEqual(self.facade.expire_pending(), {"checked": 0, "timed_out": 0})
        self.assertEqual(self.fresh(payment).status, PaymentStatus.PENDING)

    def test_a_silent_payment_is_checked_and_then_times_out(self):
        payment = self.pay()
        now = timezone.now()

        summary = self.facade.expire_pending(now=now + timedelta(seconds=100))
        self.assertEqual(summary, {"checked": 1, "timed_out": 0})
        self.assertEqual(self.fresh(payment).status, PaymentStatus.PENDING)

        summary = self.facade.expire_pending(now=now + timedelta(seconds=200))
        self.assertEqual(summary, {"checked": 1, "timed_out": 1})
        self.assertEqual(self.fresh(payment).status, PaymentStatus.TIMEOUT)
        self.assertEqual(self.pay().status, PaymentStatus.PENDING)  # the student can try again

    def test_the_provider_can_confirm_a_payment_whose_callback_was_lost(self):
        payment = self.pay()
        self.fake.query_state = PaymentStatus.SUCCESS

        self.facade.expire_pending(now=timezone.now() + timedelta(seconds=100))

        self.assertEqual(self.fresh(payment).status, PaymentStatus.SUCCESS)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)

    def test_the_provider_can_report_that_a_payment_failed_or_was_cancelled(self):
        for state in (PaymentStatus.FAILED, PaymentStatus.CANCELLED):
            with self.subTest(state=state):
                payment = self.pay()
                self.fake.query_state = state
                self.facade.expire_pending(now=timezone.now() + timedelta(seconds=100))
                self.assertEqual(self.fresh(payment).status, state)
                self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_the_expire_payments_command_runs(self):
        out = StringIO()
        call_command("expire_payments", stdout=out)
        self.assertIn("checked 0 pending payment(s)", out.getvalue())
