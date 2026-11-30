from django.contrib import admin

from .models import Meal, MealAvailability


@admin.register(Meal)
class MealAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(MealAvailability)
class MealAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("meal", "date", "is_available", "daily_quantity", "quantity_reserved")
    list_filter = ("date", "is_available")
    autocomplete_fields = ("meal",)