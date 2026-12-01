import os
from unittest import mock

from rest_framework.test import APITestCase

from apps.orders.models import Order, OrderStatus
from apps.orders.services import change_status, place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.facade import PaymentFacade
from apps.payments.gateways.card import CardPaymentService
from apps.payments.models import Payment, PaymentMethod
from apps.users.models import Role

from .helpers import BLANK_DARAJA_ENV, SECRET, FakeMpesa, mpesa_callback

CALLBACK = f"/api/payments/mpesa/callback/{SECRET}/"


def pay_url(order):
    return f"/api/orders/{order.pk}/pay/"


class PaymentApiTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)
        cls.meal = make_meal("Pilau", 350)

    def setUp(self):
        put_on_menu(self.meal, quantity=20)
        self.fake = FakeMpesa()
        self.facade = PaymentFacade({PaymentMethod.MPESA: self.fake, PaymentMethod.CARD: CardPaymentService()})
        env = mock.patch.dict(os.environ, {"DARAJA_CALLBACK_SECRET": SECRET})
        env.start()
        self.addCleanup(env.stop)
        self.order = place_order(self.s1, order_lines((self.meal, 1)))

    def using_fake(self):
        return mock.patch("apps.payments.views.get_facade", return_value=self.facade)

    def start_payment(self, order=None):
        return self.facade.initiate_payment(order or self.order, "MPESA", {"phone_number": "254712345678"})

    def fresh_order(self):
        return Order.objects.get(pk=self.order.pk)


class StartingPaymentsTests(PaymentApiTestCase):
    def test_a_student_starts_an_mpesa_payment(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            response = self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json")

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "PENDING")
        self.assertIn("PIN", response.data["message"])
        self.assertEqual(response.data["amount"], "350.00")
        self.assertEqual(response.data["phone_number"], "254712345678")  # from the student's profile
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_another_phone_number_can_be_used_and_the_client_cannot_set_the_amount(self):
        self.client.force_authenticate(user=self.s1)
        body = {"method": "MPESA", "phone_number": "0722000111", "amount": 1}
        with self.using_fake():
            response = self.client.post(pay_url(self.order), body, format="json")

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["phone_number"], "254722000111")
        self.assertEqual(response.data["amount"], "350.00")

    def test_a_student_cannot_pay_for_someone_elses_order(self):
        self.client.force_authenticate(user=self.s2)
        with self.using_fake():
            response = self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Payment.objects.count(), 0)

    def test_login_and_role_are_required(self):
        self.assertEqual(self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json").status_code, 401)
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json").status_code, 403)

    def test_a_missing_or_unknown_method_is_refused(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            self.assertEqual(self.client.post(pay_url(self.order), {}, format="json").status_code, 400)
            self.assertEqual(self.client.post(pay_url(self.order), {"method": "PAYPAL"}, format="json").status_code, 400)

    def test_mpesa_that_is_not_set_up_reports_service_unavailable(self):
        self.client.force_authenticate(user=self.s1)
        with mock.patch.dict(os.environ, BLANK_DARAJA_ENV):
            response = self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(Payment.objects.count(), 0)

    def test_card_that_is_not_set_up_reports_service_unavailable(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake(), mock.patch.dict(os.environ, {"PAYSTACK_SECRET_KEY": ""}):
            response = self.client.post(pay_url(self.order), {"method": "CARD"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(Payment.objects.count(), 0)

    def test_a_second_payment_while_one_is_pending_is_a_conflict(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            self.assertEqual(self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json").status_code, 202)
            self.assertEqual(self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json").status_code, 409)
        self.assertEqual(Payment.objects.count(), 1)

    def test_a_bad_phone_number_is_refused(self):
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            response = self.client.post(pay_url(self.order), {"method": "MPESA", "phone_number": "123"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_a_provider_refusal_is_reported_as_a_bad_gateway(self):
        self.fake.accept = False
        self.client.force_authenticate(user=self.s1)
        with self.using_fake():
            response = self.client.post(pay_url(self.order), {"method": "MPESA"}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)


class CallbackEndpointTests(PaymentApiTestCase):
    def test_a_wrong_secret_gets_a_plain_404_and_changes_nothing(self):
        payment = self.start_payment()
        body = mpesa_callback(payment.checkout_request_id)

        response = self.client.post("/api/payments/mpesa/callback/not-the-secret/", body, format="json")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_a_correct_callback_pays_the_order(self):
        payment = self.start_payment()

        response = self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id), format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ResultCode"], 0)
        self.assertEqual(self.fresh_order().status, OrderStatus.PAID)
        self.assertEqual(Payment.objects.get().provider_receipt, "NLJ7RT61SV")

    def test_a_repeated_callback_is_acknowledged_but_changes_nothing(self):
        payment = self.start_payment()
        body = mpesa_callback(payment.checkout_request_id)

        self.assertEqual(self.client.post(CALLBACK, body, format="json").status_code, 200)
        self.assertEqual(self.client.post(CALLBACK, body, format="json").status_code, 200)

        self.assertEqual(self.fresh_order().status_history.filter(to_status="PAID").count(), 1)

    def test_a_garbage_body_is_acknowledged_and_ignored(self):
        self.start_payment()
        response = self.client.post(CALLBACK, {"hello": "world"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)

    def test_callbacks_are_refused_when_no_secret_is_configured(self):
        payment = self.start_payment()
        with mock.patch.dict(os.environ, {"DARAJA_CALLBACK_SECRET": ""}):
            response = self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id), format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.fresh_order().status, OrderStatus.PLACED)


class ViewingPaymentsTests(PaymentApiTestCase):
    def rows(self, response):
        data = response.data
        return data["results"] if isinstance(data, dict) and "results" in data else data

    def test_a_student_sees_only_their_own_payments(self):
        mine = self.start_payment()
        other_order = place_order(self.s2, order_lines((self.meal, 1)))
        theirs = self.start_payment(other_order)

        self.client.force_authenticate(user=self.s1)
        listing = self.rows(self.client.get("/api/payments/"))

        self.assertEqual([p["id"] for p in listing], [mine.pk])
        self.assertEqual(self.client.get(f"/api/payments/{mine.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/payments/{theirs.pk}/").status_code, 404)

    def test_students_get_a_friendly_message_and_managers_get_the_technical_reason(self):
        payment = self.start_payment()
        self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id, code=1, description="insufficient funds"), format="json")

        self.client.force_authenticate(user=self.s1)
        student_view = self.client.get(f"/api/payments/{payment.pk}/").data
        self.assertNotIn("failure_reason", student_view)
        self.assertIn("did not go through", student_view["message"])

        self.client.force_authenticate(user=self.manager)
        manager_view = self.client.get(f"/api/payments/{payment.pk}/").data
        self.assertEqual(manager_view["failure_reason"], "insufficient funds")

    def test_managers_see_every_payment_and_staff_see_none(self):
        self.start_payment()
        self.start_payment(place_order(self.s2, order_lines((self.meal, 1))))

        self.client.force_authenticate(user=self.manager)
        self.assertEqual(len(self.rows(self.client.get("/api/payments/"))), 2)

        self.client.force_authenticate(user=self.staff)
        self.assertEqual(len(self.rows(self.client.get("/api/payments/"))), 0)
        payment = Payment.objects.first()
        self.assertEqual(self.client.get(f"/api/payments/{payment.pk}/").status_code, 404)

    def test_the_list_can_be_filtered_and_a_bad_filter_is_refused(self):
        payment = self.start_payment()
        self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id), format="json")
        self.client.force_authenticate(user=self.manager)

        self.assertEqual(len(self.rows(self.client.get("/api/payments/", {"status": "SUCCESS"}))), 1)
        self.assertEqual(len(self.rows(self.client.get("/api/payments/", {"status": "PENDING"}))), 0)
        self.assertEqual(self.client.get("/api/payments/", {"status": "FLYING"}).status_code, 400)

    def test_a_student_whose_money_could_not_be_used_is_told_about_the_refund(self):
        payment = self.start_payment()
        self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id, code=1037), format="json")
        change_status(self.order.pk, OrderStatus.CANCELLED, self.s1)
        self.client.post(CALLBACK, mpesa_callback(payment.checkout_request_id), format="json")  # a late success

        self.client.force_authenticate(user=self.s1)
        message = self.client.get(f"/api/payments/{payment.pk}/").data["message"]

        self.assertIn("refund", message)
