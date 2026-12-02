"""
Fill a DEVELOPMENT database with sample data, so the frontend has something to show.

    python manage.py seed_demo                    sample meals, a 3-day menu, and demo accounts
    python manage.py seed_demo --students 100     also 100 load-test students for tools/loadtest.py
    python manage.py seed_demo --remove-loadtest  delete the load-test students, their orders and the load-test meal

The demo accounts all share a published password, so this command refuses to run unless DEBUG is on.
"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import ProtectedError, Sum
from django.utils import timezone

from apps.menu.models import Meal, MealAvailability
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.users.models import Role

User = get_user_model()

DEMO_PASSWORD = "Demo-pass-12345"
LOADTEST_DOMAIN = "@loadtest.local"
LOADTEST_MEAL = "Load test meal"  # limited stock: for the "everyone orders at the same instant" test
LOADTEST_MEAL_B = "Load test meal B"  # plenty of stock: for the "orders spread over a lunch queue" test

DEMO_ACCOUNTS = [
    ("student@demo.test", Role.STUDENT, "Demo", "Student", "254712000001"),
    ("staff@demo.test", Role.STAFF, "Demo", "Cook", "254712000002"),
    ("manager@demo.test", Role.MANAGER, "Demo", "Manager", "254712000003"),
]

DEMO_MEALS = [
    ("Pilau", "Spiced rice with beef", 350),
    ("Chapati and Beans", "Two chapatis with stewed beans", 150),
    ("Ugali and Sukuma", "Ugali with sauteed kale", 120),
    ("Githeri", "Maize and beans", 100),
    ("Chicken and Rice", "Quarter chicken with steamed rice", 400),
    ("Fruit Salad", "Seasonal fruit", 80),
]


class Command(BaseCommand):
    help = "Create sample meals, a 3-day menu and demo accounts (development only)."

    def add_arguments(self, parser):
        parser.add_argument("--students", type=int, default=0, help="Create N load-test students and a limited-stock meal.")
        parser.add_argument("--remove-loadtest", action="store_true", help="Delete everything the load test created.")
        parser.add_argument("--force", action="store_true", help="Run even with DEBUG off. Never do this on a real server.")

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("This command makes accounts with a published password, so it only runs in development (DEBUG on).")
        if options["remove_loadtest"]:
            self.remove_loadtest()
            return
        self.make_demo_data()
        if options["students"] > 0:
            self.make_loadtest(options["students"])

    # ------------------------------------------------------------------ demo data
    def make_demo_data(self):
        today = timezone.localdate()
        for email, role, first, last, phone in DEMO_ACCOUNTS:
            user, created = User.objects.get_or_create(
                email=email, defaults={"role": role, "first_name": first, "last_name": last, "phone_number": phone}
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
        for name, description, price in DEMO_MEALS:
            meal, _ = Meal.objects.get_or_create(name=name, defaults={"description": description, "price": Decimal(price)})
            for offset in range(3):
                MealAvailability.objects.get_or_create(meal=meal, date=today + timedelta(days=offset), defaults={"daily_quantity": 60})
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  Accounts (password {DEMO_PASSWORD}): " + ", ".join(email for email, *_ in DEMO_ACCOUNTS))
        self.stdout.write("  Menu: 6 meals for today and the next 2 days.")

    # ------------------------------------------------------------------ load test
    def make_loadtest(self, count):
        self.remove_loadtest(quiet=True)
        hashed = make_password(DEMO_PASSWORD)  # hash once: hashing 100 passwords one by one is slow on purpose
        User.objects.bulk_create(
            [
                User(email=f"load{n}{LOADTEST_DOMAIN}", first_name="Load", last_name=str(n),
                     phone_number=f"2547{n:08d}", role=Role.STUDENT, password=hashed)
                for n in range(1, count + 1)
            ],
            ignore_conflicts=True,
        )
        stock = max(1, count // 2)  # fewer portions than students: the test proves nobody is oversold
        meal = Meal.objects.create(name=LOADTEST_MEAL, description="Only for load testing", price=Decimal("50"))
        MealAvailability.objects.create(meal=meal, date=timezone.localdate(), daily_quantity=stock)
        meal_b = Meal.objects.create(name=LOADTEST_MEAL_B, description="Only for load testing", price=Decimal("50"))
        MealAvailability.objects.create(meal=meal_b, date=timezone.localdate(), daily_quantity=count)
        self.stdout.write(self.style.SUCCESS(f"{count} load-test students ready (load1{LOADTEST_DOMAIN} ... load{count}{LOADTEST_DOMAIN})."))
        self.stdout.write(f"  '{LOADTEST_MEAL}': {stock} portions today; '{LOADTEST_MEAL_B}': {count}. Password: {DEMO_PASSWORD}")

    def remove_loadtest(self, quiet=False):
        users = User.objects.filter(email__endswith=LOADTEST_DOMAIN)
        orders = Order.objects.filter(student__in=users)
        dates = set(orders.values_list("for_date", flat=True))
        removed_orders = orders.count()
        with transaction.atomic():
            orders.delete()  # their items and status history go with them
            for row in MealAvailability.objects.filter(date__in=dates):
                reserved = (
                    OrderItem.objects.filter(order__for_date=row.date, meal=row.meal)
                    .exclude(order__status=OrderStatus.CANCELLED).aggregate(total=Sum("quantity"))["total"] or 0
                )
                row.quantity_reserved = reserved
                row.save(update_fields=["quantity_reserved"])
            removed_users = users.count()
            users.delete()
            try:
                Meal.objects.filter(name__in=[LOADTEST_MEAL, LOADTEST_MEAL_B]).delete()
            except ProtectedError:
                self.stdout.write("  The load-test meal is used by other orders, so it was kept.")
        if not quiet:
            self.stdout.write(self.style.SUCCESS(f"Removed {removed_users} load-test students and {removed_orders} orders."))
