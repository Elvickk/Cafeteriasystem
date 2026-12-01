from datetime import timedelta

from django.utils import timezone

from apps.orders.models import OrderStatus
from apps.orders.tests.helpers import put_on_menu

from .base import BackofficeCase

QUEUE = "/api/staff/queue/"
PREP = "/api/staff/prep-list/"
LOOKUP = "/api/staff/lookup/"


class StaffAccessTests(BackofficeCase):
    def test_only_staff_and_managers_may_use_the_staff_endpoints(self):
        for url in (QUEUE, PREP, LOOKUP):
            with self.subTest(url=url):
                self.client.force_authenticate(user=None)
                self.assertEqual(self.client.get(url).status_code, 401)
                self.client.force_authenticate(user=self.s1)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.client.force_authenticate(user=self.staff)
                self.assertNotEqual(self.client.get(url, {"reference": "X"}).status_code, 403)
                self.client.force_authenticate(user=self.manager)
                self.assertNotEqual(self.client.get(url, {"reference": "X"}).status_code, 403)


class KitchenQueueTests(BackofficeCase):
    def test_the_queue_lists_only_kitchen_orders_oldest_payment_first(self):
        first = self.order(self.s1, (self.pilau, 1), paid=True)
        second = self.order(self.s2, (self.beans, 1), paid=True)
        self.order(self.s3, (self.beans, 1))  # unpaid: not for the kitchen yet
        cancelled = self.order(self.s3, (self.beans, 2), paid=True)
        self.advance(cancelled, OrderStatus.CANCELLED)

        self.client.force_authenticate(user=self.staff)
        data = self.client.get(QUEUE).data

        self.assertEqual([o["id"] for o in data["orders"]], [first.pk, second.pk])
        self.assertEqual(data["counts"]["PAID"], 2)
        self.assertEqual(data["counts"]["PLACED"], 1)
        self.assertEqual(data["counts"]["CANCELLED"], 1)
        self.assertEqual(data["counts"]["COLLECTED"], 0)
        self.assertEqual(data["date"], timezone.localdate().isoformat())

    def test_an_order_moves_through_the_queue_as_staff_work_on_it(self):
        order = self.order(self.s1, (self.pilau, 1), paid=True)
        self.client.force_authenticate(user=self.staff)
        for step in ("PREPARING", "READY"):
            self.assertEqual(self.client.post(f"/api/orders/{order.pk}/status/", {"status": step}, format="json").status_code, 200)
        self.assertEqual(self.client.get(QUEUE).data["orders"][0]["status"], "READY")
        self.client.post(f"/api/orders/{order.pk}/status/", {"status": "COLLECTED"}, format="json")
        data = self.client.get(QUEUE).data
        self.assertEqual(data["orders"], [])
        self.assertEqual(data["counts"]["COLLECTED"], 1)

    def test_another_day_can_be_asked_for_and_a_bad_date_is_refused(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        put_on_menu(self.pilau, quantity=10, date=tomorrow)
        order = self.order(self.s1, (self.pilau, 1), paid=True, for_date=tomorrow)

        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(QUEUE).data["orders"], [])
        later = self.client.get(QUEUE, {"date": tomorrow.isoformat()}).data
        self.assertEqual([o["id"] for o in later["orders"]], [order.pk])
        self.assertEqual(self.client.get(QUEUE, {"date": "not-a-date"}).status_code, 400)


class PrepListTests(BackofficeCase):
    def test_it_adds_up_portions_by_meal_and_separates_unpaid_and_ready(self):
        self.order(self.s1, (self.pilau, 2), (self.beans, 1), paid=True)
        preparing = self.order(self.s2, (self.pilau, 1), paid=True)
        self.advance(preparing, OrderStatus.PREPARING)
        ready = self.order(self.s3, (self.pilau, 3), paid=True)
        self.advance(ready, OrderStatus.PREPARING, OrderStatus.READY)
        self.order(self.s1, (self.pilau, 4), (self.beans, 2))  # unpaid

        self.client.force_authenticate(user=self.staff)
        meals = {row["meal_name"]: row for row in self.client.get(PREP).data["meals"]}

        self.assertEqual(meals["Pilau"]["to_prepare"], 3)  # 2 paid + 1 preparing
        self.assertEqual(meals["Pilau"]["ready"], 3)
        self.assertEqual(meals["Pilau"]["awaiting_payment"], 4)
        self.assertEqual(meals["Beans"]["to_prepare"], 1)
        self.assertEqual(meals["Beans"]["ready"], 0)
        self.assertEqual(meals["Beans"]["awaiting_payment"], 2)

    def test_cancelled_orders_are_not_counted_and_an_empty_day_is_an_empty_list(self):
        cancelled = self.order(self.s1, (self.pilau, 5), paid=True)
        self.advance(cancelled, OrderStatus.CANCELLED)
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(PREP).data["meals"], [])


class LookupTests(BackofficeCase):
    def test_an_order_is_found_by_its_reference_in_any_letter_case(self):
        order = self.order(self.s1, (self.pilau, 1), paid=True)
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(LOOKUP, {"reference": f"  {order.reference.lower()} "})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], order.pk)
        self.assertEqual(response.data["items"][0]["meal_name"], "Pilau")

    def test_an_unknown_or_missing_reference_is_refused(self):
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(LOOKUP, {"reference": "ORD-00000000-AAAAAA"}).status_code, 404)
        self.assertEqual(self.client.get(LOOKUP).status_code, 400)
