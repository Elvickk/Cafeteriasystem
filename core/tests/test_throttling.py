"""Abuse limits: login, sign-up and payment starts. The limits are switched on only inside these tests."""
from unittest import mock

from django.core.cache import cache
from django.db import OperationalError
from django.test import RequestFactory, SimpleTestCase
from rest_framework.test import APITestCase

from apps.orders.tests.helpers import make_user
from apps.users import login_guard
from apps.users.models import Role
from apps.payments import views as payment_views
from core import ratelimit
from core.db_retry import retry_on_deadlock

PASSWORD = "Str0ng-pass-123"
LOGIN = "/api/auth/login/"


class LimitsOn(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        patcher = mock.patch.object(ratelimit, "ENABLED", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, email, password=PASSWORD, ip="10.0.0.1"):
        return self.client.post(LOGIN, {"email": email, "password": password}, format="json", REMOTE_ADDR=ip)


class LoginLimitTests(LimitsOn):
    def setUp(self):
        super().setUp()
        self.jane = make_user(Role.STUDENT, "jane@example.com")
        self.john = make_user(Role.STUDENT, "john@example.com")

    def test_five_wrong_passwords_lock_that_email_for_a_while(self):
        for _ in range(5):
            self.assertEqual(self.login("jane@example.com", "wrong").status_code, 401)

        response = self.login("jane@example.com")  # even the right password is refused now

        self.assertEqual(response.status_code, 429)
        self.assertIn("Too many failed login attempts", response.data["detail"])
        self.assertIn("minute", response.data["detail"])
        self.assertTrue(int(response["Retry-After"]) > 0)

    def test_one_locked_account_does_not_affect_others_on_the_same_connection(self):
        for _ in range(5):
            self.login("jane@example.com", "wrong")
        self.assertEqual(self.login("jane@example.com").status_code, 429)
        self.assertEqual(self.login("john@example.com").status_code, 200)  # same address, different account

    def test_an_email_that_does_not_exist_is_locked_the_same_way(self):
        for _ in range(5):
            self.assertEqual(self.login("nobody@example.com", "x").status_code, 401)
        self.assertEqual(self.login("nobody@example.com").status_code, 429)  # nothing reveals that it does not exist

    def test_a_correct_password_clears_the_count(self):
        for _ in range(4):
            self.login("jane@example.com", "wrong")
        self.assertEqual(self.login("jane@example.com").status_code, 200)
        for _ in range(5):
            self.assertEqual(self.login("jane@example.com", "wrong").status_code, 401)  # a fresh count of five
        self.assertEqual(self.login("jane@example.com", "wrong").status_code, 429)

    def test_one_address_is_blocked_only_after_many_failures(self):
        with mock.patch.object(login_guard, "IP_FAILURES", 3):
            for name in ("a", "b", "c"):
                self.assertEqual(self.login(f"{name}@example.com", "x").status_code, 401)
            self.assertEqual(self.login("john@example.com").status_code, 429)  # this address is cooling off
            self.assertEqual(self.login("john@example.com", ip="10.0.0.2").status_code, 200)  # another address is fine

    def test_a_shared_wifi_address_is_not_blocked_by_a_few_mistakes(self):
        for number in range(30):  # thirty different students mistype once each
            self.login(f"student{number}@example.com", "oops")
        self.assertEqual(self.login("john@example.com").status_code, 200)

    def test_incomplete_requests_are_not_counted(self):
        for _ in range(10):
            self.assertEqual(self.client.post(LOGIN, {}, format="json").status_code, 400)
        self.assertEqual(self.login("jane@example.com").status_code, 200)

    def test_switched_off_means_no_limit(self):
        with mock.patch.object(ratelimit, "ENABLED", False):
            for _ in range(10):
                self.assertEqual(self.login("jane@example.com", "wrong").status_code, 401)


class SignUpAndPaymentLimitTests(LimitsOn):
    def test_sign_ups_are_limited_per_address(self):
        with mock.patch.object(login_guard, "REGISTER_PER_HOUR", 2):
            codes = [self.client.post("/api/auth/register/", {}, format="json").status_code for _ in range(3)]
            self.assertEqual(codes, [400, 400, 429])
            other = self.client.post("/api/auth/register/", {}, format="json", REMOTE_ADDR="10.9.9.9")
            self.assertEqual(other.status_code, 400)

    def test_payment_starts_are_limited_per_student(self):
        student = make_user(Role.STUDENT, "payer@example.com")
        other = make_user(Role.STUDENT, "other@example.com")
        with mock.patch.object(payment_views, "PAY_STARTS_PER_WINDOW", 2):
            self.client.force_authenticate(user=student)
            codes = [self.client.post("/api/orders/999/pay/", {"method": "MPESA"}, format="json").status_code for _ in range(3)]
            self.assertEqual(codes, [404, 404, 429])
            self.client.force_authenticate(user=other)
            self.assertEqual(self.client.post("/api/orders/999/pay/", {"method": "MPESA"}, format="json").status_code, 404)


class RateLimitHelperTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        patcher = mock.patch.object(ratelimit, "ENABLED", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_counting_blocking_and_resetting(self):
        self.assertEqual(ratelimit.hit("k", 60), 1)
        self.assertEqual(ratelimit.hit("k", 60), 2)
        self.assertFalse(ratelimit.blocked("k", 3))
        ratelimit.hit("k", 60)
        self.assertTrue(ratelimit.blocked("k", 3))
        self.assertTrue(0 < ratelimit.retry_after("k") <= 60)
        ratelimit.reset("k")
        self.assertEqual(ratelimit.count("k"), 0)

    def test_the_address_comes_from_the_connection_unless_a_trusted_proxy_is_declared(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 2.2.2.2", REMOTE_ADDR="10.0.0.5")
        with mock.patch.dict("os.environ", {"TRUST_X_FORWARDED_FOR": ""}):
            self.assertEqual(ratelimit.client_ip(request), "10.0.0.5")  # a faked header is ignored
        with mock.patch.dict("os.environ", {"TRUST_X_FORWARDED_FOR": "true"}):
            self.assertEqual(ratelimit.client_ip(request), "2.2.2.2")  # the address our own proxy added


class DeadlockRetryTests(SimpleTestCase):
    def setUp(self):
        for target, extra in (("core.db_retry.connection", {"in_atomic_block": False}), ("core.db_retry.time.sleep", None)):
            patcher = mock.patch(target, **({"new": mock.Mock(**extra)} if extra else {}))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.calls = 0

    def flaky(self, failures, error):
        @retry_on_deadlock(attempts=3)
        def work():
            self.calls += 1
            if self.calls <= failures:
                raise error
            return "done"

        return work

    def test_a_deadlock_is_retried_until_it_works(self):
        self.assertEqual(self.flaky(2, OperationalError(1213, "Deadlock found"))(), "done")
        self.assertEqual(self.calls, 3)

    def test_a_lock_wait_timeout_is_retried_too(self):
        self.assertEqual(self.flaky(1, OperationalError(1205, "Lock wait timeout"))(), "done")

    def test_it_gives_up_after_the_last_attempt(self):
        with self.assertRaises(OperationalError):
            self.flaky(10, OperationalError(1213, "Deadlock found"))()
        self.assertEqual(self.calls, 3)

    def test_other_errors_are_never_retried(self):
        with self.assertRaises(OperationalError):
            self.flaky(10, OperationalError(2006, "Server has gone away"))()
        self.assertEqual(self.calls, 1)
        self.calls = 0
        with self.assertRaises(ValueError):
            self.flaky(10, ValueError("bad"))()
        self.assertEqual(self.calls, 1)

    def test_it_never_retries_inside_someone_elses_transaction(self):
        with mock.patch("core.db_retry.connection", mock.Mock(in_atomic_block=True)):
            with self.assertRaises(OperationalError):
                self.flaky(10, OperationalError(1213, "Deadlock found"))()
        self.assertEqual(self.calls, 1)
