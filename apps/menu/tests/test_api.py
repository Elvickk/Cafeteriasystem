import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase

from apps.menu.models import Meal, MealAvailability
from apps.users.models import Role

User = get_user_model()

MENU = "/api/menu/"
MEALS = "/api/meals/"
AVAIL = "/api/availability/"
TEMP_MEDIA = tempfile.mkdtemp()  # uploaded test images go here, never into your real media folder


def make_user(role):
    return User.objects.create_user(
        email=f"{role.lower()}@example.com", password="Str0ng-pass-123",
        first_name="Test", last_name="User", phone_number="254712345678", role=role,
    )


def rows(response):
    """List endpoints may be paginated ({"results": [...]}) or plain lists."""
    data = response.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


class MenuTests(APITestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)
        self.pilau = Meal.objects.create(name="Pilau", price=Decimal("350"))
        self.beans = Meal.objects.create(name="Beans", price=Decimal("150"))

    def test_menu_is_public_and_shows_todays_meals_with_live_stock(self):
        MealAvailability.objects.create(
            meal=self.pilau, date=self.today, is_available=True, daily_quantity=10, quantity_reserved=4
        )
        MealAvailability.objects.create(meal=self.beans, date=self.today, is_available=True)

        response = self.client.get(MENU)  # no login

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["date"], self.today.isoformat())
        items = response.data["items"]
        self.assertEqual([i["name"] for i in items], ["Beans", "Pilau"])
        beans, pilau = items
        self.assertEqual(pilau["quantity_remaining"], 6)
        self.assertFalse(pilau["sold_out"])
        self.assertEqual(pilau["price"], "350.00")
        self.assertIsNone(beans["quantity_remaining"])  # unlimited

    def test_hidden_meals_do_not_appear(self):
        switched_off = Meal.objects.create(name="Switched off", price=Decimal("100"))
        retired = Meal.objects.create(name="Retired", price=Decimal("100"), is_active=False)
        Meal.objects.create(name="Never scheduled", price=Decimal("100"))
        MealAvailability.objects.create(meal=switched_off, date=self.today, is_available=False)
        MealAvailability.objects.create(meal=retired, date=self.today, is_available=True)
        MealAvailability.objects.create(meal=self.beans, date=self.tomorrow, is_available=True)
        MealAvailability.objects.create(meal=self.pilau, date=self.today, is_available=True)

        names = [i["name"] for i in self.client.get(MENU).data["items"]]

        self.assertEqual(names, ["Pilau"])

    def test_sold_out_meal_is_shown_but_flagged(self):
        MealAvailability.objects.create(
            meal=self.pilau, date=self.today, is_available=True, daily_quantity=5, quantity_reserved=5
        )
        item = self.client.get(MENU).data["items"][0]
        self.assertTrue(item["sold_out"])
        self.assertEqual(item["quantity_remaining"], 0)

    def test_menu_for_another_date(self):
        MealAvailability.objects.create(meal=self.pilau, date=self.today, is_available=True)
        MealAvailability.objects.create(meal=self.beans, date=self.tomorrow, is_available=True)

        response = self.client.get(MENU, {"date": self.tomorrow.isoformat()})

        self.assertEqual([i["name"] for i in response.data["items"]], ["Beans"])

    def test_bad_date_is_refused(self):
        response = self.client.get(MENU, {"date": "not-a-date"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("date", response.data)

    def test_menu_ignores_a_bad_token(self):
        response = self.client.get(MENU, HTTP_AUTHORIZATION="Bearer garbage")
        self.assertEqual(response.status_code, 200)

    def test_menu_uses_one_database_query_however_many_meals(self):
        for i in range(5):
            meal = Meal.objects.create(name=f"Meal {i}", price=Decimal("100"))
            MealAvailability.objects.create(meal=meal, date=self.today, is_available=True)
        with self.assertNumQueries(1):
            response = self.client.get(MENU)
        self.assertEqual(len(response.data["items"]), 5)


class MealManagementTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = make_user(Role.STUDENT)
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)

    def new_meal(self, **extra):
        data = {"name": "Ugali Sukuma", "description": "Maize meal with greens", "price": "120"}
        data.update(extra)
        return data

    def test_anonymous_users_are_refused(self):
        self.assertEqual(self.client.get(MEALS).status_code, 401)

    def test_students_cannot_manage_meals(self):
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get(MEALS).status_code, 403)
        self.assertEqual(self.client.post(MEALS, self.new_meal(), format="json").status_code, 403)

    def test_staff_cannot_create_meals(self):
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.post(MEALS, self.new_meal(), format="json").status_code, 403)
        self.assertFalse(Meal.objects.exists())

    def test_manager_creates_a_meal(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(MEALS, self.new_meal(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["price"], "120.00")
        self.assertTrue(Meal.objects.filter(name="Ugali Sukuma", is_active=True).exists())

    def test_fractional_price_is_refused(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(MEALS, self.new_meal(price="120.50"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("price", response.data)

    def test_zero_price_is_refused(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(MEALS, self.new_meal(price="0"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("price", response.data)

    def test_duplicate_name_is_refused(self):
        Meal.objects.create(name="Ugali Sukuma", price=Decimal("120"))
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(MEALS, self.new_meal(), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_manager_changes_price_and_hides_a_meal(self):
        meal = Meal.objects.create(name="Pilau", price=Decimal("350"))
        self.client.force_authenticate(user=self.manager)
        response = self.client.patch(f"{MEALS}{meal.pk}/", {"price": "400", "is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        meal.refresh_from_db()
        self.assertEqual(meal.price, Decimal("400"))
        self.assertFalse(meal.is_active)

    def test_meals_cannot_be_deleted(self):
        meal = Meal.objects.create(name="Pilau", price=Decimal("350"))
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.delete(f"{MEALS}{meal.pk}/").status_code, 405)
        self.assertTrue(Meal.objects.filter(pk=meal.pk).exists())

    def test_manager_list_includes_hidden_meals(self):
        Meal.objects.create(name="Pilau", price=Decimal("350"))
        Meal.objects.create(name="Retired", price=Decimal("100"), is_active=False)
        self.client.force_authenticate(user=self.manager)
        names = [m["name"] for m in rows(self.client.get(MEALS))]
        self.assertEqual(names, ["Pilau", "Retired"])


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class MealImageTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = make_user(Role.MANAGER)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def test_manager_uploads_a_meal_photo(self):
        buffer = BytesIO()
        Image.new("RGB", (10, 10), "red").save(buffer, "PNG")
        photo = SimpleUploadedFile("pilau.png", buffer.getvalue(), content_type="image/png")
        self.client.force_authenticate(user=self.manager)

        response = self.client.post(
            MEALS, {"name": "Pilau", "price": "350", "image": photo}, format="multipart"
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["image"].endswith(".png"))

    def test_a_file_that_is_not_an_image_is_refused(self):
        fake = SimpleUploadedFile("evil.png", b"this is not an image", content_type="image/png")
        self.client.force_authenticate(user=self.manager)

        response = self.client.post(MEALS, {"name": "Pilau", "price": "350", "image": fake}, format="multipart")

        self.assertEqual(response.status_code, 400)
        self.assertIn("image", response.data)


class AvailabilityTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = make_user(Role.STUDENT)
        cls.manager = make_user(Role.MANAGER)
        cls.pilau = Meal.objects.create(name="Pilau", price=Decimal("350"))

    def setUp(self):
        self.today = timezone.localdate()
        self.client.force_authenticate(user=self.manager)

    def test_students_cannot_manage_availability(self):
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get(AVAIL).status_code, 403)

    def test_manager_adds_a_meal_to_a_day_with_a_quantity(self):
        payload = {"meal": self.pilau.pk, "date": self.today.isoformat(), "daily_quantity": 20}
        response = self.client.post(AVAIL, payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["quantity_remaining"], 20)
        self.assertEqual(response.data["quantity_reserved"], 0)
        self.assertEqual(response.data["meal_name"], "Pilau")

    def test_reserved_count_cannot_be_set_by_a_manager(self):
        payload = {"meal": self.pilau.pk, "date": self.today.isoformat(), "daily_quantity": 20, "quantity_reserved": 15}
        response = self.client.post(AVAIL, payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(MealAvailability.objects.get().quantity_reserved, 0)

    def test_same_meal_cannot_be_added_twice_for_a_day(self):
        payload = {"meal": self.pilau.pk, "date": self.today.isoformat()}
        self.assertEqual(self.client.post(AVAIL, payload, format="json").status_code, 201)
        self.assertEqual(self.client.post(AVAIL, payload, format="json").status_code, 400)

    def test_past_days_cannot_be_added(self):
        yesterday = self.today - timedelta(days=1)
        response = self.client.post(AVAIL, {"meal": self.pilau.pk, "date": yesterday.isoformat()}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("date", response.data)

    def test_quantity_cannot_drop_below_what_is_reserved(self):
        row = MealAvailability.objects.create(
            meal=self.pilau, date=self.today, is_available=True, daily_quantity=10, quantity_reserved=6
        )
        url = f"{AVAIL}{row.pk}/"
        self.assertEqual(self.client.patch(url, {"daily_quantity": 5}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"daily_quantity": 6}, format="json").status_code, 200)

    def test_quantity_can_be_set_back_to_unlimited(self):
        row = MealAvailability.objects.create(meal=self.pilau, date=self.today, is_available=True, daily_quantity=10)
        response = self.client.patch(f"{AVAIL}{row.pk}/", {"daily_quantity": None}, format="json")
        self.assertEqual(response.status_code, 200)
        row.refresh_from_db()
        self.assertIsNone(row.daily_quantity)

    def test_an_entry_cannot_be_moved_to_another_day(self):
        row = MealAvailability.objects.create(meal=self.pilau, date=self.today, is_available=True)
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        response = self.client.patch(f"{AVAIL}{row.pk}/", {"date": tomorrow}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_list_can_be_filtered_by_date(self):
        tomorrow = self.today + timedelta(days=1)
        MealAvailability.objects.create(meal=self.pilau, date=self.today, is_available=True)
        MealAvailability.objects.create(meal=self.pilau, date=tomorrow, is_available=True)
        response = self.client.get(AVAIL, {"date": tomorrow.isoformat()})
        self.assertEqual(len(rows(response)), 1)
        self.assertEqual(rows(response)[0]["date"], tomorrow.isoformat())