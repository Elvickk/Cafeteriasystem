"""Card payment tests. A fake Paystack plays the provider, so no real request is ever made."""
import hashlib
import hmac
import json
import os
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.orders.models import Order, OrderStatus
from apps.orders.services import place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.exceptions import GatewayError, PaymentError
from apps.payments.facade import PaymentFacade
from apps.payments.gateways.card import CardPaymentService, signature_is_valid, to_subunit
from apps.payments.models import Payment, PaymentMethod, PaymentStatus
from apps.users.models import Role

from .helpers import FakeMpesa

KEY = "sk_test_" + "k" * 30
PAYSTACK_ENV = {"PAYSTACK_SECRET_KEY": KEY, "PAYSTACK_CURRENCY": "KES", "PAYSTACK_RETURN_URL": "https://shop.example/done"}
CHECKOUT = "https://checkout.paystack.com/abc123"
WEBHOOK = "/api/payments/card/webhook/"


class FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data if data is not None else {}

    def json(self):
        return self._data


def verify_reply(reference, status="success", amount=35000, id=1234, currency="KES", http=200):
    data = {"reference": reference, "status": status, "amount": amount, "id": id, "currency": currency,
            "gateway_response": "Successful" if status == "success" else "Declined"}
    return FakeResponse(http, {"status": True, "message": "Verification successful", "data": data})


class FakePaystack:
    """Stands in for requests: records every call, answers like Paystack."""

    def __init__(self):
        self.calls = []
        self.init_reply = None  # set to override the answer to "initialize"
        self.verify = None  # set to a FakeResponse (or an Exception) for "verify"

    def post(self, url, **kwargs):
        self.calls.append({"verb": "POST", "url": url, **kwargs})
        if isinstance(self.init_reply, Exception):
            raise self.init_reply
        if self.init_reply is not None:
            return self.init_reply
        reference = kwargs["json"]["reference"]
        return FakeResponse(200, {"status": True, "message": "Authorization URL created",
                                  "data": {"authorization_url": CHECKOUT, "access_code": "abc123", "reference": reference}})

    def get(self, url, **kwargs):
        self.calls.append({"verb": "GET", "url": url, **kwargs})
        if isinstance(self.verify, Exception):
            raise self.verify
        if self.verify is None:
            raise AssertionError("The test did not expect a verify call.")
        return self.verify


def sign(body):
    return hmac.new(KEY.encode(), body, hashlib.sha512).hexdigest()


def webhook_body(reference, event="charge.success"):
    return json.dumps({"event": event, "data": {"reference": reference, "status": "success", "amount": 35000,
                                                "currency": "KES", "id": 1234}}).encode()


class CardBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.meal = make_meal("Pilau", 350)

    def setUp(self):
        env = mock.patch.dict(os.environ, PAYSTACK_ENV)
        env.start()
        self.addCleanup(env.stop)
        put_on_menu(self.meal, quantity=20)
        self.paystack = FakePaystack()
        self.card = CardPaymentService(self.paystack)
        self.facade = PaymentFacade({PaymentMethod.MPESA: FakeMpesa(), PaymentMethod.CARD: self.card})
        self.order = place_order(self.s1, order_lines((self.meal, 1)))

    def using_fake(self):
        return mock.patch("apps.payments.views.get_facade", return_value=self.facade)

    def start_card_payment(self, order=None):
        return self.facade.initiate_payment(order or self.order, PaymentMethod.CARD, {})

    def fresh_order(self):
        return Order.objects.get(pk=self.order.pk)

    def post_webhook(self, body, signature=None):
        with self.using_fake():
            return self.client.post(
                WEBHOOK, data=body, content_type="application/json",
                HTTP_X_PAYSTACK_SIGNATURE=sign(body) if signature is None else signature,
            )


class CardGatewayTests(CardBase):
    def test_the_request_is_built_the_way_paystack_expects(self):
        payment = Payment.objects.create(order=self.order, method="CARD", amount=self.order.total_amount)

        result = self.card.initiate(payment, {"email": "s1@example.com"})

        call = self.paystack.calls[0]
        self.assertEqual(call["url"], "https://api.paystack.co/transaction/initialize")
        self.assertEqual(call["headers"]["Authorization"], f"Bearer {KEY}")
        body = call["json"]
        self.assertEqual(body["email"], "s1@example.com")
        self.assertEqual(body["amount"], "35000")  # KES 350 in cents
        self.assertEqual(body["currency"], "KES")
        self.assertEqual(body["channels"], ["card"])
        self.assertEqual(body["callback_url"], "https://shop.example/done")
        self.assertRegex(body["reference"], r"^cafe-\d+-[0-9a-f]{12}$")
        self.assertEqual(json.loads(body["metadata"])["payment_id"], payment.pk)

        self.assertTrue(result.accepted)
        self.assertEqual(result.checkout_request_id, body["reference"])
        self.assertEqual(result.raw_response["authorization_url"], CHECKOUT)

    def test_what_we_log_hides_the_key_and_the_email(self):
        payment = Payment.objects.create(order=self.order, method="CARD", amount=self.order.total_amount)
        result = self.card.initiate(payment, {"email": "s1@example.com"})
        logged = json.dumps([result.raw_request, result.raw_response])
        self.assertNotIn(KEY, logged)
        self.assertNotIn("s1@example.com", logged)

    def test_each_attempt_gets_its_own_reference(self):
        payment = Payment.objects.create(order=self.order, method="CARD", amount=self.order.total_amount)
        first = self.card.initiate(payment, {"email": "a@b.co"}).checkout_request_id
        second = self.card.initiate(payment, {"email": "a@b.co"}).checkout_request_id
        self.assertNotEqual(first, second)

    def test_a_refusal_is_reported_with_the_reason(self):
        self.paystack.init_reply = FakeResponse(400, {"status": False, "message": "Invalid amount"})
        payment = Payment.objects.create(order=self.order, method="CARD", amount=self.order.total_amount)
        result = self.card.initiate(payment, {"email": "a@b.co"})
        self.assertFalse(result.accepted)
        self.assertIn("Invalid amount", result.message)

    def test_a_bad_key_a_server_error_and_a_network_failure_are_gateway_errors(self):
        payment = Payment.objects.create(order=self.order, method="CARD", amount=self.order.total_amount)
        for reply in (FakeResponse(401, {}), FakeResponse(500, {}), requests.ConnectionError("boom")):
            with self.subTest(reply=reply):
                self.paystack.init_reply = reply
                with self.assertRaises(GatewayError):
                    self.card.initiate(payment, {"email": "a@b.co"})

    def test_verify_answers_map_to_payment_states(self):
        payment = self.start_card_payment()
        ref = payment.checkout_request_id
        cases = {"success": PaymentStatus.SUCCESS, "failed": PaymentStatus.FAILED, "reversed": PaymentStatus.FAILED,
                 "abandoned": PaymentStatus.PENDING, "ongoing": PaymentStatus.PENDING}
        for status, state in cases.items():
            with self.subTest(status=status):
                self.paystack.verify = verify_reply(ref, status=status)
                self.assertEqual(self.card.query_status(payment).state, state)
        self.assertEqual(self.paystack.calls[-1]["url"], f"https://api.paystack.co/transaction/verify/{ref}")

    def test_a_verified_success_carries_the_amount_and_a_receipt(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id)
        result = self.card.query_status(payment)
        self.assertEqual(result.amount, Decimal("350"))
        self.assertEqual(result.receipt, "PAYSTACK-1234")

    def test_an_unknown_reference_is_still_pending_and_other_problems_are_errors(self):
        payment = self.start_card_payment()
        self.paystack.verify = FakeResponse(404, {"status": False, "message": "Transaction reference not found"})
        self.assertEqual(self.card.query_status(payment).state, PaymentStatus.PENDING)
        for bad in (FakeResponse(500, {}), requests.Timeout("slow"),
                    verify_reply("some-other-reference"), verify_reply(payment.checkout_request_id, currency="USD"),
                    FakeResponse(200, {"status": True, "data": {"reference": payment.checkout_request_id, "status": "success"}})):
            with self.subTest(bad=bad):
                self.paystack.verify = bad
                with self.assertRaises(GatewayError):
                    self.card.query_status(payment)

    def test_a_webhook_payload_is_read_and_other_events_are_not_accepted(self):
        result = self.card.parse_callback(json.loads(webhook_body("cafe-1-abc")))
        self.assertEqual(result.state, PaymentStatus.SUCCESS)
        self.assertEqual(result.amount, Decimal("350"))
        for payload in (None, "x", {}, {"event": "transfer.success", "data": {}}, {"event": "charge.success", "data": None}):
            with self.subTest(payload=payload):
                with self.assertRaises(GatewayError):
                    self.card.parse_callback(payload)

    def test_signatures(self):
        body = b'{"event":"charge.success"}'
        self.assertTrue(signature_is_valid(body, sign(body)))
        self.assertFalse(signature_is_valid(body, "0" * 128))
        self.assertFalse(signature_is_valid(body, ""))
        self.assertFalse(signature_is_valid(body + b" ", sign(body)))
        with mock.patch.dict(os.environ, {"PAYSTACK_SECRET_KEY": ""}):
            self.assertFalse(signature_is_valid(body, sign(body)))

    def test_it_counts_as_configured_only_with_a_real_looking_key(self):
        self.assertTrue(self.card.is_configured())
        for key in ("", "pk_test_" + "k" * 30, "sk_short"):
            with self.subTest(key=key):
                with mock.patch.dict(os.environ, {"PAYSTACK_SECRET_KEY": key}):
                    self.assertFalse(self.card.is_configured())

    def test_the_student_needs_an_email_and_the_amount_is_in_cents(self):
        self.assertEqual(self.card.validate_details(self.order, {}), {"email": "s1@example.com"})
        self.s1.email = ""
        with self.assertRaises(PaymentError):
            self.card.validate_details(self.order, {})
        self.assertEqual(to_subunit(Decimal("350.00")), 35000)


class CardApiTests(CardBase):
    def test_a_student_starts_a_card_payment_and_gets_the_checkout_address(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            response = self.client.post(f"/api/orders/{self.order.pk}/pay/", {"method": "CARD"}, format="json")

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "PENDING")
        self.assertEqual(response.data["checkout_url"], CHECKOUT)
        self.assertIn("card page", response.data["message"])
        self.assertEqual(response.data["amount"], "350.00")
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)  # not paid until Paystack confirms

    def test_the_checkout_address_disappears_once_the_payment_is_over(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id)
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            data = self.client.post(f"/api/payments/{payment.pk}/verify/").data
        self.assertEqual(data["status"], "SUCCESS")
        self.assertIsNone(data["checkout_url"])

    def test_a_provider_refusal_is_a_bad_gateway(self):
        self.paystack.init_reply = FakeResponse(400, {"status": False, "message": "Invalid amount"})
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            response = self.client.post(f"/api/orders/{self.order.pk}/pay/", {"method": "CARD"}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(Payment.objects.get().status, PaymentStatus.FAILED)

    def test_a_signed_webhook_pays_the_order_after_paystack_confirms(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id)

        response = self.post_webhook(webhook_body(payment.checkout_request_id))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)
        self.assertEqual(Payment.objects.get().provider_receipt, "PAYSTACK-1234")

    def test_an_unsigned_or_wrongly_signed_webhook_changes_nothing_and_asks_nothing(self):
        payment = self.start_card_payment()  # the fake has no verify reply, so any verify call would fail the test
        body = webhook_body(payment.checkout_request_id)

        self.assertEqual(self.post_webhook(body, signature="").status_code, 401)
        self.assertEqual(self.post_webhook(body, signature="f" * 128).status_code, 401)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_the_webhook_body_is_not_trusted_for_the_outcome(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id, status="abandoned")  # Paystack says: not paid

        response = self.post_webhook(webhook_body(payment.checkout_request_id))  # but the message claims success

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)
        self.assertEqual(Payment.objects.get().status, PaymentStatus.PENDING)

    def test_a_repeated_webhook_pays_only_once(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id)
        body = webhook_body(payment.checkout_request_id)

        self.post_webhook(body)
        self.post_webhook(body)

        self.assertEqual(self.fresh_order().status_history.filter(to_status="PAID").count(), 1)

    def test_unknown_references_and_other_events_are_acknowledged_and_ignored(self):
        self.start_card_payment()
        self.assertEqual(self.post_webhook(webhook_body("cafe-999-nothing")).status_code, 200)
        self.assertEqual(self.post_webhook(webhook_body("x", event="transfer.success")).status_code, 200)
        self.assertEqual(self.post_webhook(b"not json").status_code, 200)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_the_verify_endpoint_pays_the_order_without_a_webhook(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id)
        self.client.force_authenticate(user=self.s1)

        with self.using_fake():
            response = self.client.post(f"/api/payments/{payment.pk}/verify/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "SUCCESS")
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)

    def test_only_the_owner_can_verify_and_login_is_required(self):
        payment = self.start_card_payment()
        with self.using_fake():
            self.assertEqual(self.client.post(f"/api/payments/{payment.pk}/verify/").status_code, 401)
            self.client.force_authenticate(user=self.s2)
            self.assertEqual(self.client.post(f"/api/payments/{payment.pk}/verify/").status_code, 404)

    def test_a_wrong_amount_is_flagged_and_does_not_pay_the_order(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id, amount=100)
        self.client.force_authenticate(user=self.s1)

        with self.using_fake():
            self.client.post(f"/api/payments/{payment.pk}/verify/")

        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.assertTrue(payment.failure_reason.startswith("REVIEW NEEDED"))
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_a_declined_card_fails_the_payment_and_the_student_can_try_again(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id, status="failed")
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            self.client.post(f"/api/payments/{payment.pk}/verify/")
            retry = self.client.post(f"/api/orders/{self.order.pk}/pay/", {"method": "CARD"}, format="json")
        self.assertEqual(retry.status_code, 202)
        self.assertEqual(Payment.objects.count(), 2)


class CardTimeoutTests(CardBase):
    def test_a_card_payment_gets_longer_than_a_phone_prompt_before_it_times_out(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id, status="abandoned")
        now = timezone.now()

        early = self.facade.expire_pending(now=now + timedelta(seconds=300))  # long past M-Pesa's limit
        self.assertEqual(early["timed_out"], 0)
        self.assertEqual(Payment.objects.get().status, PaymentStatus.PENDING)

        late = self.facade.expire_pending(now=now + timedelta(seconds=700))
        self.assertEqual(late["timed_out"], 1)
        self.assertEqual(Payment.objects.get().status, PaymentStatus.TIMEOUT)

    def test_a_card_payment_confirmed_late_is_still_applied(self):
        payment = self.start_card_payment()
        self.paystack.verify = verify_reply(payment.checkout_request_id, status="abandoned")
        self.facade.expire_pending(now=timezone.now() + timedelta(seconds=700))
        self.paystack.verify = verify_reply(payment.checkout_request_id)

        self.facade.handle_callback(PaymentMethod.CARD, json.loads(webhook_body(payment.checkout_request_id)))

        self.assertEqual(Payment.objects.get().status, PaymentStatus.SUCCESS)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)
