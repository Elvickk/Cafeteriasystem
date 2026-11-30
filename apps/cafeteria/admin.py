from django.contrib import admin

from .models import StaffProfile


@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = ("employee_number", "user", "position")
    list_filter = ("position",)
    search_fields = ("employee_number", "user__email", "user__first_name", "user__last_name")