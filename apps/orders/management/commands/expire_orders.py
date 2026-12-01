import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.orders.services import PAYMENT_WINDOW_MINUTES, expire_unpaid_orders


class Command(BaseCommand):
    help = "Cancel unpaid orders older than the payment window and release their stock."

    def add_arguments(self, parser):
        parser.add_argument("--minutes", type=int, default=PAYMENT_WINDOW_MINUTES)
        parser.add_argument("--loop", type=int, default=0, help="Repeat every N seconds (for development).")

    def handle(self, *args, **options):
        while True:
            count = expire_unpaid_orders(max_age_minutes=options["minutes"])
            self.stdout.write(f"{timezone.localtime():%H:%M:%S} expired {count} order(s)")
            if not options["loop"]:
                break
            time.sleep(options["loop"])
