import base64
import os
from decimal import Decimal
from unittest import mock

import requests
from django.core.cache import cache
from django.test import TestCase

from apps.orders.services import place_order
from apps.orders.tests.helpers import make_meal, make_user, order_lines, put_on_menu
from apps.payments.exceptions import GatewayError, PaymentError
from apps.payments.gateways.mpesa import MpesaService
from apps.payments.models import Payment, PaymentStatus
from apps.users.models import Role

from .helpers import DARAJA_ENV, SECRET, mpesa_callback


class FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data if data is not None else {}

    def json(self):
        return self._data


class FakeSession:
    """Plays back prepared replies in order and records every call. No network is ever used."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def get(self, url, **kwargs):
        return self._next("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._next("POST", url, kwargs)

    def _next(self, verb, url, kwargs):
        self.calls.append({"verb": verb, "url": url, **kwargs})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def token(value="tok-1"):
    return FakeResponse(200, {"access_token": value, "expires_in": "3599"})


def stk_accepted():
    return FakeResponse(
        200,
        {
            "MerchantRequestID": "29115-34620561-1",
            "CheckoutRequestID": "ws_CO_191220191020363925",
            "ResponseCode": "0",
            "ResponseDescription": "Success. Request accepted for processing",
            "CustomerMessage": "Success. Request accepted for processing",
        },
    )


class MpesaServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.meal = make_meal("Pilau", 350)

    def setUp(self):
        patcher = mock.patch.dict(os.environ, DARAJA_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        cache.clear()
        self.addCleanup(cache.clear)

        put_on_menu(self.meal, quantity=20)
        order = place_order(self.s1, order_lines((self.meal, 1)))
        self.payment = Payment.objects.create(
            order=order, method="MPESA", amount=order.total_amount,
            phone_number="254712345678", checkout_request_id="ws_CO_000001",
        )
        self.details = {"phone_number": "254712345678"}

    # ---------------------------------------------------------------- starting a payment
    def test_the_stk_push_request_is_built_the_way_daraja_expects(self):
        session = FakeSession(token(), stk_accepted(), stk_accepted())
        service = MpesaService(session)

        result = service.initiate(self.payment, self.details)
        service.initiate(self.payment, self.details)

        gets = [call for call in session.calls if call["verb"] == "GET"]
        self.assertEqual(len(gets), 1)  # one token served both requests
        self.assertEqual(gets[0]["url"], "https://sandbox.safaricom.co.ke/oauth/v1/generate")
        self.assertEqual(gets[0]["params"], {"grant_type": "client_credentials"})
        self.assertEqual(gets[0]["auth"], ("key", "secret"))

        post = session.calls[1]
        self.assertEqual(post["url"], "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest")
        self.assertEqual(post["headers"]["Authorization"], "Bearer tok-1")
        body = post["json"]
        self.assertEqual(body["BusinessShortCode"], 174379)
        self.assertEqual(body["PartyB"], 174379)
        self.assertEqual(body["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(body["Amount"], 350)
        self.assertIsInstance(body["Amount"], int)
        self.assertEqual(body["PartyA"], 254712345678)
        self.assertEqual(body["PhoneNumber"], 254712345678)
        self.assertEqual(body["CallBackURL"], f"https://abc.ngrok-free.app/api/payments/mpesa/callback/{SECRET}/")
        self.assertEqual(len(body["Timestamp"]), 14)
        self.assertTrue(body["Timestamp"].isdigit())
        self.assertEqual(base64.b64decode(body["Password"]).decode(), "174379passkey" + body["Timestamp"])
        self.assertLessEqual(len(body["AccountReference"]), 12)
        self.assertLessEqual(len(body["TransactionDesc"]), 13)

        self.assertTrue(result.accepted)
        self.assertEqual(result.checkout_request_id, "ws_CO_191220191020363925")
        self.assertEqual(result.merchant_request_id, "29115-34620561-1")

    def test_what_we_log_hides_the_password_and_the_callback_secret(self):
        service = MpesaService(FakeSession(token(), stk_accepted()))
        result = service.initiate(self.payment, self.details)

        self.assertNotIn("Password", result.raw_request)
        self.assertNotIn(SECRET, str(result.raw_request))
        self.assertIn("<hidden>", result.raw_request["CallBackURL"])

    def test_a_refused_request_is_reported_with_the_reason(self):
        refusal = FakeResponse(
            400,
            {"requestId": "x", "errorCode": "400.002.02", "errorMessage": "Bad Request - Invalid PhoneNumber"},
        )
        result = MpesaService(FakeSession(token(), refusal)).initiate(self.payment, self.details)
        self.assertFalse(result.accepted)
        self.assertIn("Invalid PhoneNumber", result.message)

    def test_a_non_zero_response_code_is_not_accepted(self):
        reply = FakeResponse(200, {"ResponseCode": "1", "ResponseDescription": "Rejected", "CheckoutRequestID": "x"})
        result = MpesaService(FakeSession(token(), reply)).initiate(self.payment, self.details)
        self.assertFalse(result.accepted)

    def test_a_network_failure_becomes_a_gateway_error(self):
        session = FakeSession(token(), requests.ConnectionError("boom"))
        with self.assertRaises(GatewayError):
            MpesaService(session).initiate(self.payment, self.details)

    def test_a_refused_token_request_becomes_a_gateway_error(self):
        with self.assertRaises(GatewayError):
            MpesaService(FakeSession(FakeResponse(401, {}))).initiate(self.payment, self.details)

    def test_a_rejected_token_is_replaced_once_and_the_request_retried(self):
        session = FakeSession(token("old"), FakeResponse(401, {}), token("new"), stk_accepted())
        result = MpesaService(session).initiate(self.payment, self.details)

        self.assertTrue(result.accepted)
        self.assertEqual(len([c for c in session.calls if c["verb"] == "GET"]), 2)
        self.assertEqual(session.calls[-1]["headers"]["Authorization"], "Bearer new")

    # ---------------------------------------------------------------- the callback
    def test_a_success_callback_is_read_correctly(self):
        result = MpesaService().parse_callback(mpesa_callback("ws_CO_1", amount=350, receipt="NLJ7RT61SV"))

        self.assertEqual(result.state, PaymentStatus.SUCCESS)
        self.assertEqual(result.checkout_request_id, "ws_CO_1")
        self.assertEqual(result.receipt, "NLJ7RT61SV")
        self.assertEqual(result.amount, Decimal("350"))
        self.assertEqual(result.phone_number, "254712345678")
        self.assertEqual(result.result_code, 0)

    def test_failure_codes_map_to_the_right_payment_states(self):
        cases = {
            1: PaymentStatus.FAILED,  # insufficient balance
            1032: PaymentStatus.CANCELLED,  # cancelled by the customer
            1037: PaymentStatus.TIMEOUT,  # phone unreachable
            2001: PaymentStatus.FAILED,  # wrong PIN
        }
        for code, state in cases.items():
            with self.subTest(code=code):
                result = MpesaService().parse_callback(mpesa_callback("ws_CO_1", code=code))
                self.assertEqual(result.state, state)
                self.assertEqual(result.receipt, "")

    def test_malformed_callbacks_raise_a_gateway_error(self):
        def success_with(**changes):
            payload = mpesa_callback("ws_CO_1")
            payload["Body"]["stkCallback"].update(changes)
            return payload

        no_metadata = mpesa_callback("ws_CO_1")
        del no_metadata["Body"]["stkCallback"]["CallbackMetadata"]
        bad_amount = mpesa_callback("ws_CO_1")
        bad_amount["Body"]["stkCallback"]["CallbackMetadata"]["Item"][0]["Value"] = "abc"

        payloads = [{}, None, "x", {"Body": {"stkCallback": "x"}}, success_with(ResultCode="abc"), no_metadata, bad_amount]
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(GatewayError):
                    MpesaService().parse_callback(payload)

    # ---------------------------------------------------------------- the status check
    def test_status_check_answers_map_to_payment_states(self):
        cases = {"0": PaymentStatus.SUCCESS, "1032": PaymentStatus.CANCELLED, "1": PaymentStatus.FAILED}
        for code, state in cases.items():
            with self.subTest(code=code):
                cache.clear()
                reply = FakeResponse(200, {"ResponseCode": "0", "ResultCode": code, "ResultDesc": "x"})
                session = FakeSession(token(), reply)
                result = MpesaService(session).query_status(self.payment)
                self.assertEqual(result.state, state)
                self.assertEqual(session.calls[1]["url"], "https://sandbox.safaricom.co.ke/mpesa/stkpushquery/v1/query")
                self.assertEqual(session.calls[1]["json"]["CheckoutRequestID"], "ws_CO_000001")

    def test_status_check_that_cannot_tell_yet_stays_pending(self):
        still_processing = FakeResponse(500, {"errorCode": "500.001.1001", "errorMessage": "being processed"})
        result = MpesaService(FakeSession(token(), still_processing)).query_status(self.payment)
        self.assertEqual(result.state, PaymentStatus.PENDING)

    # ---------------------------------------------------------------- configuration and details
    def test_it_counts_as_configured_only_when_everything_is_present_and_safe(self):
        self.assertTrue(MpesaService().is_configured())
        for name in DARAJA_ENV:
            if name == "DARAJA_ENVIRONMENT":
                continue
            with self.subTest(missing=name):
                with mock.patch.dict(os.environ, {name: ""}):
                    self.assertFalse(MpesaService().is_configured())
        with self.subTest("http callback"):
            with mock.patch.dict(os.environ, {"DARAJA_CALLBACK_BASE_URL": "http://abc.ngrok-free.app"}):
                self.assertFalse(MpesaService().is_configured())
        with self.subTest("short secret"):
            with mock.patch.dict(os.environ, {"DARAJA_CALLBACK_SECRET": "short"}):
                self.assertFalse(MpesaService().is_configured())

    def test_phone_numbers_are_cleaned_and_bad_ones_refused(self):
        service = MpesaService()
        self.assertEqual(service.validate_details(None, {"phone_number": "0712 345 678"}), {"phone_number": "254712345678"})
        with self.assertRaises(PaymentError):
            service.validate_details(None, {"phone_number": "12345"})
        with self.assertRaises(PaymentError):
            service.validate_details(None, {})
