from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.users.models import Role

User = get_user_model()

REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
REFRESH = "/api/auth/token/refresh/"
LOGOUT = "/api/auth/logout/"
ME = "/api/auth/me/"
PASSWORD = "Str0ng-pass-123"


def bearer(access):
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def registration_payload(**extra):
    data = {
        "email": "Jane.Doe@Example.com",
        "password": PASSWORD,
        "first_name": "Jane",
        "last_name": "Doe",
        "phone_number": "0712345678",
        "student_number": "CCS-001",
    }
    data.update(extra)
    return data


class RegistrationTests(APITestCase):
    def test_register_creates_a_student_with_clean_data(self):
        response = self.client.post(REGISTER, registration_payload(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotIn("password", response.data["user"])
        user = User.objects.get(pk=response.data["user"]["id"])
        self.assertEqual(user.email, "jane.doe@example.com")
        self.assertEqual(user.phone_number, "254712345678")
        self.assertEqual(user.role, Role.STUDENT)
        self.assertTrue(user.check_password(PASSWORD))

    def test_cannot_register_as_manager(self):
        payload = registration_payload(role="MANAGER", is_staff=True, is_superuser=True)
        response = self.client.post(REGISTER, payload, format="json")
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email="jane.doe@example.com")
        self.assertEqual(user.role, Role.STUDENT)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_duplicate_email_is_refused_whatever_the_case(self):
        self.client.post(REGISTER, registration_payload(), format="json")
        response = self.client.post(
            REGISTER, registration_payload(email="JANE.DOE@example.com", student_number="CCS-002"), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_duplicate_student_number_is_refused(self):
        self.client.post(REGISTER, registration_payload(), format="json")
        response = self.client.post(REGISTER, registration_payload(email="other@example.com"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("student_number", response.data)

    def test_weak_password_is_refused(self):
        response = self.client.post(REGISTER, registration_payload(password="12345678"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_bad_phone_number_is_refused(self):
        response = self.client.post(REGISTER, registration_payload(phone_number="12345"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("phone_number", response.data)

    def test_phone_formats_are_normalized(self):
        cases = [
            ("0712345678", "254712345678"),
            ("+254 712 345 678", "254712345678"),
            ("254712345678", "254712345678"),
            ("712345678", "254712345678"),
            ("0112345678", "254112345678"),
        ]
        for i, (raw, expected) in enumerate(cases):
            with self.subTest(raw=raw):
                payload = registration_payload(email=f"user{i}@example.com", phone_number=raw)
                del payload["student_number"]
                response = self.client.post(REGISTER, payload, format="json")
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.data["user"]["phone_number"], expected)


class LoginAndTokenTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="jane@example.com", password=PASSWORD,
            first_name="Jane", last_name="Doe", phone_number="254712345678",
        )

    def login(self, email="jane@example.com", password=PASSWORD):
        return self.client.post(LOGIN, {"email": email, "password": password}, format="json")

    def test_login_returns_tokens_and_user_whatever_the_email_case(self):
        response = self.login(email="  JANE@Example.com ")
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["user"]["role"], "STUDENT")

    def test_wrong_password_is_refused(self):
        self.assertEqual(self.login(password="wrong-password-1").status_code, 401)

    def test_inactive_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 401)

    def test_access_token_opens_a_protected_endpoint(self):
        access = self.login().data["access"]
        response = self.client.get(ME, **bearer(access))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], "jane@example.com")

    def test_protected_endpoint_needs_a_token(self):
        self.assertEqual(self.client.get(ME).status_code, 401)

    def test_garbage_token_is_refused(self):
        self.assertEqual(self.client.get(ME, **bearer("not-a-real-token")).status_code, 401)

    def test_refresh_token_gives_a_new_access_token(self):
        refresh = self.login().data["refresh"]
        response = self.client.post(REFRESH, {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)

    def test_logout_retires_the_refresh_token(self):
        refresh = self.login().data["refresh"]
        self.assertEqual(self.client.post(LOGOUT, {"refresh": refresh}, format="json").status_code, 204)
        self.assertEqual(self.client.post(REFRESH, {"refresh": refresh}, format="json").status_code, 401)

    def test_logout_with_a_garbage_token_is_a_clear_error(self):
        response = self.client.post(LOGOUT, {"refresh": "garbage"}, format="json")
        self.assertEqual(response.status_code, 400)


class ProfileTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="jane@example.com", password=PASSWORD,
            first_name="Jane", last_name="Doe", phone_number="254712345678",
        )
        self.client.force_authenticate(user=self.user)

    def test_user_can_update_name_and_phone(self):
        response = self.client.patch(ME, {"first_name": "Janet", "phone_number": "0722000111"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Janet")
        self.assertEqual(self.user.phone_number, "254722000111")

    def test_user_cannot_change_own_role_or_email(self):
        response = self.client.patch(ME, {"role": "MANAGER", "email": "hacker@example.com"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, Role.STUDENT)
        self.assertEqual(self.user.email, "jane@example.com")

    def test_bad_phone_is_refused(self):
        response = self.client.patch(ME, {"phone_number": "123"}, format="json")
        self.assertEqual(response.status_code, 400)