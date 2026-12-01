from datetime import timedelta

from django.utils import timezone

from apps.orders.models import OrderStatus
from apps.payments.models import PaymentStatus

from .base import BackofficeCase

REPORT = "/api/manager/reports/summary/"


class SalesReportTests(BackofficeCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        # today: two paid orders (700+150 and 350), one unpaid, one paid then cancelled
        a = self.order(self.s1, (self.pilau, 2), (self.beans, 1), paid=True)
        b = self.order(self.s2, (self.pilau, 1), paid=True)
        self.order(self.s3, (self.beans, 1))
        c = self.order(self.s3, (self.pilau, 1), paid=True)
        self.advance(c, OrderStatus.CANCELLED)
        self.pay_record(a, receipt="A1")
        self.pay_record(b, receipt="B1", method="CARD")
        self.pay_record(c, receipt="C1")
        failed = self.order(self.s1, (self.beans, 1))
        self.pay_record(failed, PaymentStatus.FAILED, reason="insufficient funds")
        self.client.force_authenticate(user=self.manager)

    def report(self, **params):
        response = self.client.get(REPORT, params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_the_default_period_is_the_last_seven_days(self):
        data = self.report()
        self.assertEqual(data["period"], {"from": (self.today - timedelta(days=6)).isoformat(), "to": self.today.isoformat()})
        self.assertEqual(len(data["daily"]), 7)
        self.assertEqual(data["daily"][-1]["date"], self.today.isoformat())
        self.assertEqual(data["daily"][0]["orders"], 0)  # quiet days are listed too, with zeros
        self.assertEqual(data["daily"][0]["revenue"], "0.00")

    def test_orders_and_sales_add_up(self):
        data = self.report()
        self.assertEqual(data["orders"]["total"], 5)
        self.assertEqual(data["orders"]["by_status"]["PAID"], 2)
        self.assertEqual(data["orders"]["by_status"]["PLACED"], 2)
        self.assertEqual(data["orders"]["by_status"]["CANCELLED"], 1)
        self.assertEqual(data["sales"]["paid_orders"], 2)
        self.assertEqual(data["sales"]["revenue"], "1200.00")  # 850 + 350; the cancelled order earns nothing
        today = data["daily"][-1]
        self.assertEqual((today["orders"], today["paid_orders"], today["revenue"]), (5, 2, "1200.00"))

    def test_payments_are_counted_by_method_and_status(self):
        data = self.report()["payments"]
        self.assertEqual(data["by_method"]["MPESA"]["SUCCESS"], 2)
        self.assertEqual(data["by_method"]["MPESA"]["FAILED"], 1)
        self.assertEqual(data["by_method"]["CARD"]["SUCCESS"], 1)
        self.assertEqual(data["success_rate"], 75.0)  # 3 of the 4 finished payments

    def test_top_meals_are_ranked_by_portions_sold(self):
        top = self.report()["top_meals"]
        self.assertEqual([m["meal_name"] for m in top], ["Pilau", "Beans"])
        self.assertEqual((top[0]["quantity"], top[0]["revenue"]), (3, "1050.00"))
        self.assertEqual((top[1]["quantity"], top[1]["revenue"]), (1, "150.00"))

    def test_refunds_outstanding_counts_the_paid_then_cancelled_order(self):
        self.assertEqual(self.report()["refunds_outstanding"], 1)

    def test_a_period_with_no_orders_is_all_zeros(self):
        old = (self.today - timedelta(days=60)).isoformat()
        data = self.report(**{"from": old, "to": old})
        self.assertEqual(data["orders"]["total"], 0)
        self.assertEqual(data["sales"], {"paid_orders": 0, "revenue": "0.00"})
        self.assertIsNone(data["payments"]["success_rate"])
        self.assertEqual(data["top_meals"], [])
        self.assertEqual(len(data["daily"]), 1)

    def test_bad_periods_are_refused(self):
        today = self.today.isoformat()
        long_ago = (self.today - timedelta(days=200)).isoformat()
        self.assertEqual(self.client.get(REPORT, {"from": "yesterday"}).status_code, 400)
        self.assertEqual(self.client.get(REPORT, {"from": today, "to": long_ago}).status_code, 400)
        self.assertEqual(self.client.get(REPORT, {"from": long_ago, "to": today}).status_code, 400)

    def test_only_managers_may_see_reports(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(REPORT).status_code, 401)
        for user in (self.s1, self.staff):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(REPORT).status_code, 403)
