from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


def validate_whole_shillings(value):
    """M-Pesa STK Push only accepts whole shillings, so prices must be whole numbers."""
    if value != value.to_integral_value():
        raise ValidationError("Price must be a whole number of shillings, for example 350 and not 350.50.")


class Meal(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1")), validate_whole_shillings],
    )
    image = models.ImageField(upload_to="meals/", blank=True, null=True)
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Untick to hide a meal without deleting the history of orders that include it.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class MealAvailability(models.Model):
    """Whether a meal is on offer on a given date, and how many portions are available."""

    meal = models.ForeignKey(Meal, on_delete=models.CASCADE, related_name="availabilities")
    date = models.DateField()
    is_available = models.BooleanField(default=True)
    daily_quantity = models.PositiveIntegerField(
        null=True, blank=True, help_text="Portions available that day. Leave empty for unlimited."
    )
    quantity_reserved = models.PositiveIntegerField(
        default=0, help_text="Portions already taken by orders. The system updates this."
    )

    class Meta:
        ordering = ["-date", "meal__name"]
        verbose_name_plural = "meal availabilities"
        constraints = [
            # A meal can have only one availability row per day.
            models.UniqueConstraint(fields=["meal", "date"], name="unique_meal_per_date"),
            # The database itself refuses to reserve more portions than exist.
            models.CheckConstraint(
                condition=Q(daily_quantity__isnull=True) | Q(quantity_reserved__lte=F("daily_quantity")),
                name="reserved_not_above_daily_quantity",
            ),
        ]
        indexes = [models.Index(fields=["date", "is_available"])]

    @property
    def quantity_remaining(self):
        if self.daily_quantity is None:
            return None  # unlimited
        return self.daily_quantity - self.quantity_reserved

    def __str__(self):
        return f"{self.meal.name} on {self.date}"