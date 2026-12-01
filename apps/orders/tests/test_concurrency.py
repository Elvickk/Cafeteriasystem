import threading

from django.db import connection
from django.test import TransactionTestCase

from apps.orders.exceptions import OutOfStock
from apps.orders.models import Order
from apps.orders.services import place_order
from apps.users.models import Role

from .helpers import make_meal, make_user, order_lines, put_on_menu, reserved


class StockConcurrencyTests(TransactionTestCase):
    """Six students press 'order' at the same instant for the last 3 portions."""

    def test_simultaneous_orders_never_oversell(self):
        meal = make_meal("Pilau", 350)
        row = put_on_menu(meal, quantity=3)
        students = [make_user(Role.STUDENT, f"s{i}@example.com") for i in range(6)]

        barrier = threading.Barrier(len(students))
        outcomes = []

        def worker(student):
            try:
                barrier.wait()  # everyone starts together
                place_order(student, order_lines((meal, 1)))
                outcomes.append("ordered")
            except OutOfStock:
                outcomes.append("sold out")
            except Exception as exc:  # anything else is a bug we want to see
                outcomes.append(f"error: {exc!r}")
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(student,)) for student in students]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

        self.assertEqual(outcomes.count("ordered"), 3, outcomes)
        self.assertEqual(outcomes.count("sold out"), 3, outcomes)
        self.assertEqual(reserved(row), 3)
        self.assertEqual(Order.objects.count(), 3)
