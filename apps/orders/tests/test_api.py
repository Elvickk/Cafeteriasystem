from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.orders.models import Order, OrderStatus
from apps.orders.services import change_status, mark_as_paid, place_order
from apps.users.models import Role

from .helpers import make_meal, make_user, order_lines, put_on_menu

ORDERS = "/api/orders/"


def detail(pk):
    return f"{ORDERS}{pk}/"


def status_url(pk):
    return f"{ORDERS}{pk}/status/"


def lines(*pairs):
    return [{"meal": meal.pk, "quantity": quantity} for meal, quantity in pairs]


class OrderApiTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s1 = make_user(Role.STUDENT, "s1@example.com")
        cls.s2 = make_user(Role.STUDENT, "s2@example.com")
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)
        cls.pilau = make_meal("Pilau", 350)
        cls.beans = make_meal("Beans", 150)

    def setUp(self):
        self.pilau_row = put_on_menu(self.pilau, quantity=5)
        self.beans_row = put_on_menu(self.beans)

    def place_as(self, student, *pairs):
        return place_order(student, order_lines(*pairs))


class PlacingOrdersTests(OrderApiTestCase):
    def test_student_places_an_order(self):
        self.client.force_authenticate(user=self.s1)
        body = {"items": lines((self.pilau, 2), (self.beans, 1)), "note": "No onions"}

        response = self.client.post(ORDERS, body, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["total_amount"], "850.00")
        self.assertEqual(response.data["status"], "PLACED")
        self.assertTrue(response.data["reference"].startswith("ORD-"))
        self.assertEqual(len(response.data["items"]), 2)
        self.assertEqual(len(response.data["status_history"]), 1)
        self.assertEqual(response.data["status_history"][0]["changed_by_role"], "STUDENT")

    def test_anonymous_users_cannot_place_orders(self):
        response = self.client.post(ORDERS, {"items": lines((self.pilau, 1))}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_staff_and_managers_cannot_place_orders(self):
        for user in (self.staff, self.manager):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                response = self.client.post(ORDERS, {"items": lines((self.pilau, 1))}, format="json")
                self.assertEqual(response.status_code, 403)

    def test_the_client_cannot_choose_price_total_status_or_owner(self):
        self.client.force_authenticate(user=self.s1)
        body = {
            "items": [{"meal": self.pilau.pk, "quantity": 1, "unit_price": "1"}],
            "total_amount": "1",
            "status": "PAID",
            "student": self.s2.pk,
        }

        response = self.client.post(ORDERS, body, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["total_amount"], "350.00")
        self.assertEqual(response.data["status"], "PLACED")
        self.assertEqual(Order.objects.get(pk=response.data["id"]).student, self.s1)

    def test_bad_orders_are_refused(self):
        self.client.force_authenticate(user=self.s1)
        bad_bodies = {
            "no items": {"items": []},
            "items missing": {},
            "same meal twice": {"items": lines((self.pilau, 1), (self.pilau, 2))},
            "zero quantity": {"items": lines((self.pilau, 0))},
            "too many of one meal": {"items": lines((self.pilau, 11))},
            "unknown meal": {"items": [{"meal": 99999, "quantity": 1}]},
        }
        for label, body in bad_bodies.items():
            with self.subTest(label):
                self.assertEqual(self.client.post(ORDERS, body, format="json").status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

    def test_not_enough_stock_is_a_conflict(self):
        self.client.force_authenticate(user=self.s1)
        response = self.client.post(ORDERS, {"items": lines((self.pilau, 6))}, format="json")  # only 5 today
        self.assertEqual(response.status_code, 409)
        self.assertIn("Only 5 left", response.data["detail"])

    def test_a_day_too_far_ahead_is_refused(self):
        self.client.force_authenticate(user=self.s1)
        far = (timezone.localdate() + timedelta(days=10)).isoformat()
        response = self.client.post(ORDERS, {"items": lines((self.pilau, 1)), "for_date": far}, format="json")
        self.assertEqual(response.status_code, 400)


class ViewingOrdersTests(OrderApiTestCase):
    def test_a_student_sees_only_their_own_orders(self):
        mine = self.place_as(self.s1, (self.beans, 1))
        self.place_as(self.s2, (self.beans, 1))
        self.client.force_authenticate(user=self.s1)

        data = self.client.get(ORDERS).data
        results = data["results"] if isinstance(data, dict) else data

        self.assertEqual([o["reference"] for o in results], [mine.reference])

    def test_a_student_cannot_open_someone_elses_order(self):
        theirs = self.place_as(self.s2, (self.beans, 1))
        self.client.force_authenticate(user=self.s1)
        self.assertEqual(self.client.get(detail(theirs.pk)).status_code, 404)

    def test_staff_see_every_order_and_can_filter_by_status(self):
        first = self.place_as(self.s1, (self.beans, 1))
        self.place_as(self.s2, (self.beans, 1))
        mark_as_paid(first.pk)
        self.client.force_authenticate(user=self.staff)

        everything = self.client.get(ORDERS).data
        paid = self.client.get(ORDERS, {"status": "PAID"}).data
        everything = everything["results"] if isinstance(everything, dict) else everything
        paid = paid["results"] if isinstance(paid, dict) else paid

        self.assertEqual(len(everything), 2)
        self.assertEqual([o["reference"] for o in paid], [first.reference])

    def test_an_unknown_status_filter_is_refused(self):
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(ORDERS, {"status": "FLYING"}).status_code, 400)

    def test_the_student_sees_progress_as_staff_move_the_order(self):
        order = self.place_as(self.s1, (self.beans, 1))
        mark_as_paid(order.pk)
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(
            self.client.post(status_url(order.pk), {"status": "PREPARING"}, format="json").status_code, 200
        )

        self.client.force_authenticate(user=self.s1)
        response = self.client.get(detail(order.pk))

        self.assertEqual(response.data["status"], "PREPARING")
        steps = [entry["to_status"] for entry in response.data["status_history"]]
        self.assertEqual(steps, ["PLACED", "PAID", "PREPARING"])

    def test_the_number_of_queries_does_not_grow_with_the_number_of_orders(self):
        self.client.force_authenticate(user=self.staff)

        def make_orders(count):
            for _ in range(count):
                order = self.place_as(self.s1, (self.beans, 1))
                mark_as_paid(order.pk)  # so the unpaid-order limit is not reached

        def count_queries():
            with CaptureQueriesContext(connection) as captured:
                self.client.get(ORDERS)
            return len(captured)

        make_orders(1)
        with_one = count_queries()
        make_orders(4)
        with_five = count_queries()

        self.assertEqual(with_one, with_five)


class ChangingStatusTests(OrderApiTestCase):
    def setUp(self):
        super().setUp()
        self.order = self.place_as(self.s1, (self.pilau, 1))

    def post_status(self, user, value, order=None):
        self.client.force_authenticate(user=user)
        return self.client.post(status_url((order or self.order).pk), {"status": value}, format="json")

    def test_student_cancels_their_own_unpaid_order(self):
        response = self.post_status(self.s1, "CANCELLED")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "CANCELLED")

    def test_student_cannot_cancel_after_paying(self):
        mark_as_paid(self.order.pk)
        self.assertEqual(self.post_status(self.s1, "CANCELLED").status_code, 403)

    def test_student_cannot_move_their_own_order_forward(self):
        mark_as_paid(self.order.pk)
        self.assertEqual(self.post_status(self.s1, "PREPARING").status_code, 403)

    def test_staff_cannot_skip_a_step(self):
        mark_as_paid(self.order.pk)
        response = self.post_status(self.staff, "READY")
        self.assertEqual(response.status_code, 409)

    def test_nobody_can_mark_an_order_paid_through_the_api(self):
        self.assertEqual(self.post_status(self.manager, "PAID").status_code, 403)
        self.assertEqual(Order.objects.get(pk=self.order.pk).status, OrderStatus.PLACED)

    def test_an_unknown_status_is_refused(self):
        self.assertEqual(self.post_status(self.staff, "FLYING").status_code, 400)

    def test_anonymous_users_are_refused(self):
        response = self.client.post(status_url(self.order.pk), {"status": "CANCELLED"}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_a_student_cannot_change_someone_elses_order(self):
        self.assertEqual(self.post_status(self.s2, "CANCELLED").status_code, 404)
