"""Security checks: who can reach what, token safety, and hostile input."""
import re

from django.urls import URLResolver, get_resolver
from rest_framework.test import APITestCase

from apps.orders.tests.helpers import make_meal, make_user, put_on_menu
from apps.users.models import Role

PASSWORD = "Str0ng-pass-123"

# Routes anyone may call without logging in, and what an empty request should answer.
PUBLIC = {
    "/api/health/": ("GET", 200),
    "/api/menu/": ("GET", 200),
    "/api/auth/register/": ("POST", 400),
    "/api/auth/login/": ("POST", 400),
    "/api/auth/token/refresh/": ("POST", 400),
    "/api/auth/logout/": ("POST", 400),
    "/api/payments/mpesa/callback/x/": ("POST", 404),  # a wrong secret looks like a page that does not exist
    "/api/payments/card/webhook/": ("POST", 401),  # an unsigned message is refused
}

# For every other route: which roles may use it. A new endpoint must be added here on purpose.
MANAGER_ONLY = ("/api/manager/", "/api/meals/", "/api/availability/")
STAFF_AND_MANAGER = ("/api/staff/",)
STUDENT_ONLY = ("/api/orders/1/pay/",)
ANY_LOGIN = (
    "/api/auth/me/", "/api/orders/", "/api/orders/1/", "/api/orders/1/status/",
    "/api/payments/", "/api/payments/1/", "/api/payments/1/verify/",
)
ONLY_GET = {"/api/orders/"}  # POST here is for students only; GET is for everyone


def api_routes():
    """Every /api/ route the project serves, with sample values filled in for <id> and <secret>."""
    found = set()

    def walk(patterns, prefix=""):
        for entry in patterns:
            text = prefix + str(entry.pattern)
            if isinstance(entry, URLResolver):
                walk(entry.url_patterns, text)
            else:
                found.add("/" + re.sub(r"<\w+:\w+>", "x", re.sub(r"<int:\w+>", "1", text)))

    walk(get_resolver().url_patterns)
    return {route for route in found if route.startswith("/api/")}


def allowed_roles(route):
    if route in ANY_LOGIN:
        return {Role.STUDENT, Role.STAFF, Role.MANAGER}
    if route in STUDENT_ONLY:
        return {Role.STUDENT}
    if route.startswith(MANAGER_ONLY):
        return {Role.MANAGER}
    if route.startswith(STAFF_AND_MANAGER):
        return {Role.STAFF, Role.MANAGER}
    return None


class AccessControlTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = {role: make_user(role) for role in (Role.STUDENT, Role.STAFF, Role.MANAGER)}

    def protected_routes(self):
        return sorted(api_routes() - set(PUBLIC))

    def test_every_route_has_a_decided_access_rule(self):
        routes = api_routes()
        self.assertEqual(set(PUBLIC) - routes, set(), "PUBLIC lists a route that no longer exists")
        undecided = [route for route in self.protected_routes() if allowed_roles(route) is None]
        self.assertEqual(undecided, [], "New endpoints must be added to the access table in test_security.py")

    def test_public_routes_behave_as_documented_without_a_login(self):
        for route, (method, expected) in PUBLIC.items():
            with self.subTest(route=route):
                self.assertEqual(self.client.generic(method, route, "{}", content_type="application/json").status_code, expected)

    def test_everything_else_demands_a_login(self):
        for route in self.protected_routes():
            for method in ("GET", "POST", "PATCH"):
                with self.subTest(route=route, method=method):
                    response = self.client.generic(method, route, "{}", content_type="application/json")
                    self.assertEqual(response.status_code, 401)

    def test_each_role_reaches_only_what_it_should(self):
        for role, user in self.users.items():
            self.client.force_authenticate(user=user)
            for route in self.protected_routes():
                methods = ("GET",) if route in ONLY_GET else ("GET", "POST")
                for method in methods:
                    with self.subTest(role=role, route=route, method=method):
                        status = self.client.generic(method, route, "{}", content_type="application/json").status_code
                        if role in allowed_roles(route):
                            self.assertNotIn(status, (401, 403))
                        else:
                            self.assertEqual(status, 403)


class TokenAndInputTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = make_user(Role.STUDENT, "jane@example.com")
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)

    def login(self, email="jane@example.com"):
        return self.client.post("/api/auth/login/", {"email": email, "password": PASSWORD}, format="json").data

    def test_a_tampered_token_is_refused(self):
        token = self.login()["access"]
        forged = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
        response = self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {forged}")
        self.assertEqual(response.status_code, 401)

    def test_a_deactivated_account_stops_working_at_once(self):
        token = self.login()["access"]
        self.assertEqual(self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {token}").status_code, 200)
        self.student.is_active = False
        self.student.save()
        self.assertEqual(self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Bearer {token}").status_code, 401)

    def test_a_refresh_token_works_only_once(self):
        refresh = self.login()["refresh"]
        first = self.client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(first.status_code, 200)
        again = self.client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(again.status_code, 401)

    def test_logging_out_retires_the_refresh_token(self):
        refresh = self.login()["refresh"]
        self.assertEqual(self.client.post("/api/auth/logout/", {"refresh": refresh}, format="json").status_code, 204)
        self.assertEqual(self.client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json").status_code, 401)

    def test_a_user_record_never_contains_secrets(self):
        data = self.login()
        self.assertEqual(
            set(data["user"]),
            {"id", "email", "first_name", "last_name", "full_name", "phone_number", "student_number", "role"},
        )
        self.client.force_authenticate(user=self.student)
        self.assertNotIn("password", self.client.get("/api/auth/me/").data)

    def test_nobody_can_register_as_staff_or_manager(self):
        body = {"email": "sneaky@example.com", "password": "Another-str0ng-pass", "first_name": "S", "last_name": "N",
                "phone_number": "0712345678", "role": "MANAGER", "is_staff": True, "is_superuser": True}
        response = self.client.post("/api/auth/register/", body, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["user"]["role"], "STUDENT")

    def test_responses_forbid_content_sniffing(self):
        self.assertEqual(self.client.get("/api/menu/")["X-Content-Type-Options"], "nosniff")

    def test_hostile_text_in_filters_is_refused_or_harmless_never_a_crash(self):
        attacks = ["' OR 1=1 --", "1; DROP TABLE users", "<script>alert(1)</script>", "%", "\\", "a" * 3000]
        self.client.force_authenticate(user=self.manager)
        for text in attacks:
            for url, name in (
                ("/api/orders/", "status"), ("/api/orders/", "date"), ("/api/payments/", "status"),
                ("/api/menu/", "date"), ("/api/staff/lookup/", "reference"), ("/api/staff/queue/", "date"),
                ("/api/manager/users/", "q"), ("/api/manager/users/", "role"), ("/api/manager/reports/summary/", "from"),
            ):
                with self.subTest(url=url, name=name, text=text[:20]):
                    self.assertLess(self.client.get(url, {name: text}).status_code, 500)

    def test_markup_in_an_order_note_comes_back_as_plain_text_in_json(self):
        meal = make_meal("Pilau", 350)
        put_on_menu(meal, quantity=5)
        self.client.force_authenticate(user=self.student)
        note = "<script>alert('x')</script>"
        response = self.client.post("/api/orders/", {"items": [{"meal": meal.pk, "quantity": 1}], "note": note}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["note"], note)
        self.assertTrue(response["Content-Type"].startswith("application/json"))
