"""Menu serializers: what students see, and what managers may change."""
from django.utils import timezone
from rest_framework import serializers

from .models import Meal, MealAvailability

MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB


class MealSerializer(serializers.ModelSerializer):
    """A meal as managed by a manager."""

    class Meta:
        model = Meal
        fields = ["id", "name", "description", "price", "image", "is_active"]

    def validate_price(self, value):
        if value < 1:
            raise serializers.ValidationError("Price must be at least 1 shilling.")
        if value != value.to_integral_value():
            raise serializers.ValidationError("Price must be a whole number of shillings.")
        return value

    def validate_image(self, value):
        if value and value.size > MAX_IMAGE_BYTES:
            raise serializers.ValidationError("Image must be 2 MB or smaller.")
        return value


class MenuItemSerializer(serializers.ModelSerializer):
    """One line of the public menu: a meal on a particular day, with its live stock."""

    meal_id = serializers.IntegerField(source="meal.id", read_only=True)
    name = serializers.CharField(source="meal.name", read_only=True)
    description = serializers.CharField(source="meal.description", read_only=True)
    price = serializers.DecimalField(source="meal.price", max_digits=8, decimal_places=2, read_only=True)
    image = serializers.ImageField(source="meal.image", read_only=True)
    quantity_remaining = serializers.IntegerField(read_only=True)  # null means unlimited
    sold_out = serializers.SerializerMethodField()

    class Meta:
        model = MealAvailability
        fields = ["meal_id", "name", "description", "price", "image", "quantity_remaining", "sold_out"]

    def get_sold_out(self, obj):
        return obj.daily_quantity is not None and obj.quantity_reserved >= obj.daily_quantity


class AvailabilitySerializer(serializers.ModelSerializer):
    """A meal's entry for one day, as managed by a manager."""

    meal_name = serializers.CharField(source="meal.name", read_only=True)
    quantity_remaining = serializers.IntegerField(read_only=True)

    class Meta:
        model = MealAvailability
        fields = [
            "id", "meal", "meal_name", "date", "is_available",
            "daily_quantity", "quantity_reserved", "quantity_remaining",
        ]
        read_only_fields = ["quantity_reserved"]  # only the order system changes this
        validators = []  # uniqueness is checked in validate() below, with a clearer message

    def validate(self, attrs):
        instance = self.instance
        meal = attrs.get("meal", instance.meal if instance else None)
        date = attrs.get("date", instance.date if instance else None)

        if instance is None:
            if date < timezone.localdate():
                raise serializers.ValidationError({"date": "You cannot add an entry for a day that has passed."})
            if MealAvailability.objects.filter(meal=meal, date=date).exists():
                raise serializers.ValidationError("This meal already has an entry for that day.")
        elif meal != instance.meal or date != instance.date:
            raise serializers.ValidationError("To change the meal or the day, create a new entry instead.")

        quantity = attrs.get("daily_quantity", instance.daily_quantity if instance else None)
        reserved = instance.quantity_reserved if instance else 0
        if quantity is not None and quantity < reserved:
            raise serializers.ValidationError(
                {"daily_quantity": f"Cannot be below the {reserved} already reserved by students."}
            )
        return attrs