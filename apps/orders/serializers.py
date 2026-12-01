from rest_framework import serializers

from apps.menu.models import Meal

from .models import Order, OrderItem, OrderStatus, OrderStatusHistory
from .services import MAX_ITEMS_PER_ORDER, MAX_QUANTITY_PER_ITEM


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = ["meal", "meal_name", "unit_price", "quantity", "line_total"]
        read_only_fields = fields


class StatusHistorySerializer(serializers.ModelSerializer):
    changed_by_role = serializers.SerializerMethodField()

    class Meta:
        model = OrderStatusHistory
        fields = ["from_status", "to_status", "changed_by_role", "note", "changed_at"]
        read_only_fields = fields

    def get_changed_by_role(self, obj):
        return obj.changed_by.role if obj.changed_by_id else "SYSTEM"


class OrderSerializer(serializers.ModelSerializer):
    """An order as the frontend sees it, with its items and full status history."""

    student_name = serializers.CharField(source="student.full_name", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    status_history = StatusHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id", "reference", "status", "status_label", "total_amount", "for_date", "note",
            "student_name", "created_at", "paid_at", "items", "status_history",
        ]
        read_only_fields = fields


class OrderLineInputSerializer(serializers.Serializer):
    meal = serializers.PrimaryKeyRelatedField(queryset=Meal.objects.all())
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY_PER_ITEM)


class PlaceOrderSerializer(serializers.Serializer):
    """What a student may send. There is no price or total here on purpose: the server works those out."""

    items = OrderLineInputSerializer(many=True, allow_empty=False)
    for_date = serializers.DateField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def validate_items(self, items):
        if len(items) > MAX_ITEMS_PER_ORDER:
            raise serializers.ValidationError(f"An order can have at most {MAX_ITEMS_PER_ORDER} different meals.")
        ids = [line["meal"].pk for line in items]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Each meal may appear only once. Increase its quantity instead.")
        return items


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=OrderStatus.choices)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
