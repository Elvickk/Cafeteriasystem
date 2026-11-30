from django.contrib import admin

from core.admin_mixins import ReadOnlyAdminMixin

from .models import Payment, PaymentTransaction


class PaymentTransactionInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = PaymentTransaction
    extra = 0


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("id", "order", "method", "amount", "status", "provider_receipt", "created_at")
    list_filter = ("method", "status")
    search_fields = ("order__reference", "checkout_request_id", "provider_receipt", "phone_number")
    inlines = [PaymentTransactionInline]