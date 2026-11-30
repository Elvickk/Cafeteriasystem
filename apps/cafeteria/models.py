from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.users.models import Role


class Position(models.TextChoices):
    COOK = "COOK", "Cook"
    CASHIER = "CASHIER", "Cashier"
    CATERING_MANAGER = "CATERING_MANAGER", "Catering manager"


class StaffProfile(models.Model):
    """Extra details for cafeteria staff. One user has at most one profile (one-to-one)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="staff_profile")
    employee_number = models.CharField(max_length=30, unique=True)
    position = models.CharField(max_length=20, choices=Position.choices, default=Position.COOK)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["employee_number"]

    def clean(self):
        if self.user_id and self.user.role not in (Role.STAFF, Role.MANAGER):
            raise ValidationError({"user": "Only users with the Staff or Manager role can have a staff profile."})

    def __str__(self):
        return f"{self.employee_number} - {self.user.full_name}"