"""
Orders app: an order, the meals in it, and a log of every status change.
"""
import secrets

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class OrderStatus(models.TextChoices):
    PLACED = "PLACED", "Placed"
    PAID = "PAID", "Paid"
    PREPARING = "PREPARING", "Preparing"
    READY = "READY", "Ready"
    COLLECTED = "COLLECTED", "Collected"
    CANCELLED = "CANCELLED", "Cancelled"


# The assignment's state diagram written as data: each status and the statuses it may move to.
# COLLECTED and CANCELLED are final. Who is allowed to make each move is decided in Phase 7.
ALLOWED_TRANSITIONS = {
    OrderStatus.PLACED: {OrderStatus.PAID, OrderStatus.CANCELLED},
    OrderStatus.PAID: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.PREPARING: {OrderStatus.READY},
    OrderStatus.READY: {OrderStatus.COLLECTED},
    OrderStatus.COLLECTED: set(),
    OrderStatus.CANCELLED: set(),
}

# No 0, O, 1 or I, so references are easy to read out loud at the counter.
REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_reference():
    """Make a reference like ORD-20261130-7KQ2MX that no other order uses."""
    while True:
        suffix = "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))
        reference = f"ORD-{timezone.localdate():%Y%m%d}-{suffix}"
        if not Order.objects.filter(reference=reference).exists():
            return reference


class Order(models.Model):
    reference = models.CharField(max_length=20, unique=True, editable=False)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=10, choices=OrderStatus.choices, default=OrderStatus.PLACED)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    for_date = models.DateField(default=timezone.localdate, help_text="The day this food is for.")
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(total_amount__gte=0), name="order_total_not_negative"),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["student", "created_at"]),
            models.Index(fields=["for_date", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = generate_reference()
        super().save(*args, **kwargs)

    def can_move_to(self, new_status):
        return new_status in ALLOWED_TRANSITIONS.get(self.status, set())

    def __str__(self):
        return self.reference


class OrderItem(models.Model):
    """One meal in one order. This is the table that links orders and meals (many-to-many)."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    # PROTECT: a meal that appears in an order can never be deleted, only hidden.
    meal = models.ForeignKey("menu.Meal", on_delete=models.PROTECT, related_name="order_items")
    # Copies taken at order time, so old orders stay correct if the menu changes later.
    meal_name = models.CharField(max_length=120)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "meal"], name="one_row_per_meal_per_order"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="item_quantity_at_least_one"),
        ]

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.quantity} x {self.meal_name}"


class OrderStatusHistory(models.Model):
    """A permanent record of every status change: what, when, and who did it."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="status_history")
    from_status = models.CharField(max_length=10, blank=True)
    to_status = models.CharField(max_length=10, choices=OrderStatus.choices)
    # Empty when the system made the change itself, for example after a confirmed payment.
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    note = models.CharField(max_length=255, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["changed_at", "id"]
        verbose_name_plural = "order status history"
        indexes = [models.Index(fields=["order", "changed_at"])]

    def __str__(self):
        return f"{self.order.reference}: {self.from_status or '-'} -> {self.to_status}"