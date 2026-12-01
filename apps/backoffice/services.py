"""
Back-office rules: which payments need a manager, how a manager clears one, and the sales report.
Views only call these functions.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.utils import timezone

from apps.orders.models import Order, OrderItem, OrderStatus
from apps.payments.exceptions import PaymentConflict
from apps.payments.models import Payment, PaymentStatus

PAID_STATUSES = [OrderStatus.PAID, OrderStatus.PREPARING, OrderStatus.READY, OrderStatus.COLLECTED]
MAX_REPORT_DAYS = 92
TOP_MEALS = 5


def money(value):
    return f"{(value or Decimal('0')):.2f}"


# --------------------------------------------------------------------------- payments needing action
def attention_payments():
    """
    Payments a manager has to deal with:
      * money received that could not be used (the facade flags these "REFUND REQUIRED")
      * a paid order that staff later cancelled (the money is still with us)
      * an amount that did not match the order ("REVIEW NEEDED")
    Once a manager clears one, its note starts with "RESOLVED" and it leaves this list.
    """
    refund = Q(failure_reason__startswith="REFUND REQUIRED") | Q(
        status=PaymentStatus.SUCCESS, confirmed_order__status=OrderStatus.CANCELLED
    )
    review = Q(failure_reason__startswith="REVIEW NEEDED")
    return (
        Payment.objects.select_related("order", "order__student")
        .filter(refund | review)
        .exclude(failure_reason__startswith="RESOLVED")
        .order_by("created_at", "id")
    )


def resolve_payment(payment_id, manager, note):
    """A manager says the refund was made (or the mismatch was looked at). Returns the payment."""
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related("order").get(pk=payment_id)
        if not attention_payments().filter(pk=payment.pk).exists():
            raise PaymentConflict("This payment does not need any action.")
        label = "reviewed" if payment.failure_reason.startswith("REVIEW NEEDED") else "refunded"
        payment.failure_reason = f"RESOLVED ({label}) by {manager.email} on {timezone.localdate()}: {note}"[:255]
        payment.save(update_fields=["failure_reason", "updated_at"])
    return payment


# --------------------------------------------------------------------------- the sales report
def default_period(today=None):
    today = today or timezone.localdate()
    return today - timedelta(days=6), today


def sales_report(start, end):
    orders = Order.objects.filter(for_date__range=(start, end))

    by_status = {status: 0 for status in OrderStatus.values}
    for status, count in orders.order_by().values_list("status").annotate(n=Count("id")):
        by_status[status] = count

    paid = orders.filter(status__in=PAID_STATUSES).aggregate(n=Count("id"), revenue=Sum("total_amount"))

    methods = {}
    rows = (
        Payment.objects.filter(order__for_date__range=(start, end))
        .order_by().values("method", "status").annotate(n=Count("id"))
    )
    for row in rows:
        methods.setdefault(row["method"], {s: 0 for s in PaymentStatus.values})[row["status"]] = row["n"]
    finished = sum(count for per in methods.values() for status, count in per.items() if status != PaymentStatus.PENDING)
    succeeded = sum(per[PaymentStatus.SUCCESS] for per in methods.values())

    revenue_expr = ExpressionWrapper(F("unit_price") * F("quantity"), output_field=DecimalField(max_digits=12, decimal_places=2))
    top = (
        OrderItem.objects.filter(order__for_date__range=(start, end), order__status__in=PAID_STATUSES)
        .order_by().values("meal_id")
        .annotate(name=Max("meal_name"), sold=Sum("quantity"), income=Sum(revenue_expr))
        .order_by("-sold", "name")[:TOP_MEALS]
    )

    per_day = {
        row["for_date"]: row
        for row in orders.order_by().values("for_date").annotate(
            orders=Count("id"),
            paid_orders=Count("id", filter=Q(status__in=PAID_STATUSES)),
            revenue=Sum("total_amount", filter=Q(status__in=PAID_STATUSES)),
        )
    }
    daily = []
    day = start
    while day <= end:
        row = per_day.get(day)
        daily.append({
            "date": day.isoformat(),
            "orders": row["orders"] if row else 0,
            "paid_orders": row["paid_orders"] if row else 0,
            "revenue": money(row["revenue"] if row else None),
        })
        day += timedelta(days=1)

    return {
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "orders": {"total": sum(by_status.values()), "by_status": by_status},
        "sales": {"paid_orders": paid["n"], "revenue": money(paid["revenue"])},
        "payments": {
            "by_method": methods,
            "success_rate": round(100 * succeeded / finished, 1) if finished else None,
        },
        "top_meals": [
            {"meal_id": r["meal_id"], "meal_name": r["name"], "quantity": r["sold"], "revenue": money(r["income"])}
            for r in top
        ],
        "daily": daily,
        "refunds_outstanding": attention_payments().count(),
    }
