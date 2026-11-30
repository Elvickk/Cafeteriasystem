"""
Users app: one custom User model for students, cafeteria staff and managers.
The role field decides what each person is allowed to do.
"""
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models


class Role(models.TextChoices):
    STUDENT = "STUDENT", "Student"
    STAFF = "STAFF", "Cafeteria staff"
    MANAGER = "MANAGER", "Manager"


# M-Pesa needs numbers in the 2547XXXXXXXX format. The API will convert 07XX... for us.
phone_validator = RegexValidator(
    regex=r"^254[17]\d{8}$",
    message="Phone number must look like 2547XXXXXXXX or 2541XXXXXXXX.",
)


class UserManager(BaseUserManager):
    """Creates users with an email address instead of a username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # stores a secure hash, never the real password
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)  # is_staff = may open Django's admin site
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Role.MANAGER)
        if extra_fields["is_staff"] is not True or extra_fields["is_superuser"] is not True:
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None  # we log in with email, so there is no username
    email = models.EmailField("email address", unique=True)
    phone_number = models.CharField(max_length=12, blank=True, validators=[phone_validator])
    # unique=True with null=True: many users can have no student number, but no two can share one
    student_number = models.CharField(max_length=30, unique=True, null=True, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT, db_index=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    class Meta:
        ordering = ["email"]

    def save(self, *args, **kwargs):
        self.email = self.email.lower()
        if not self.student_number:
            self.student_number = None  # never store an empty string, it would count as a duplicate
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email

    def __str__(self):
        return self.email