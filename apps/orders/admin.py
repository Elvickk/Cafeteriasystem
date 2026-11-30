from django.contrib import admin

from core.admin_mixins import ReadOnlyAdminMixin

from .models import Order, OrderItem, OrderStatusHistory


class OrderItemInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = OrderItem
    extra = 0


class OrderStatusHistoryInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = OrderStatusHistory
    extra = 0


@admin.register(Order)
class OrderAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("reference", "student", "status", "total_amount", "for_date", "created_at")
    list_filter = ("status", "for_date")
    search_fields = ("reference", "student__email", "student__student_number")
    inlines = [OrderItemInline, OrderStatusHistoryInline]