import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.payments.facade import PaymentFacade


class Command(BaseCommand):
    help = (
        "Check payments whose callback never arrived: ask the provider, and mark the payment "
        "timed out if there is still no answer."
    )

    def add_arguments(self, parser):
        parser.add_argument("--loop", type=int, default=0, help="Repeat every N seconds (keeps running).")

    def handle(self, *args, **options):
        facade = PaymentFacade()
        while True:
            summary = facade.expire_pending()
            self.stdout.write(
                f"{timezone.localtime():%H:%M:%S} checked {summary['checked']} pending payment(s), "
                f"timed out {summary['timed_out']}"
            )
            if not options["loop"]:
                break
            time.sleep(options["loop"])
