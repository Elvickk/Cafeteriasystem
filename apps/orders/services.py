"""
Order rules. Everything that changes an order or its stock lives here, so every rule is in one
place and is tested. Views only call these functions.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.menu.models import Meal, MealAvailability
from apps.payments.models import PaymentStatus
from apps.users.models import Role

from core.db_retry import retry_on_deadlock

from .exceptions import InvalidTransition, OrderError, OutOfStock
from .models import Order, OrderItem, OrderStatus, OrderStatusHistory

MAX_DAYS_AHEAD = 3
MAX_UNPAID_ORDERS = 3
MAX_ITEMS_PER_ORDER = 10
MAX_QUANTITY_PER_ITEM = 10
PAYMENT_WINDOW_MINUTES = 15


@retry_on_deadlock()
def place_order(student, items, for_date=None, note=""):
    """
    Create an order and reserve its stock, all or nothing.
    items: a list like [{"meal": <Meal>, "quantity": 2}, ...]
    """
    today = timezone.localdate()
    for_date = for_date or today
    if not (today <= for_date <= today + timedelta(days=MAX_DAYS_AHEAD)):
        raise OrderError(f"Orders can be placed for today and up to {MAX_DAYS_AHEAD} days ahead.")
    if not items:
        raise OrderError("An order needs at least one meal.")
    if len(items) > MAX_ITEMS_PER_ORDER:
        raise OrderError(f"An order can have at most {MAX_ITEMS_PER_ORDER} different meals.")
    meal_ids = [line["meal"].pk for line in items]
    if len(set(meal_ids)) != len(meal_ids):
        raise OrderError("Each meal may appear only once in an order.")
    for line in items:
        if not 1 <= line["quantity"] <= MAX_QUANTITY_PER_ITEM:
            raise OrderError(f"Quantity must be between 1 and {MAX_QUANTITY_PER_ITEM}.")

    with transaction.atomic():
        # Lock this student's row so one student cannot place two orders at the same instant.
        get_user_model().objects.select_for_update().get(pk=student.pk)
        unpaid = Order.objects.filter(student=student, status=OrderStatus.PLACED).count()
        if unpaid >= MAX_UNPAID_ORDERS:
            raise OrderError(
                f"You already have {unpaid} unpaid orders. Pay for or cancel one before placing another."
            )

        # Lock the stock rows. Always in the same order (by meal id) so two orders cannot deadlock.
        rows = {
            row.meal_id: row
            for row in MealAvailability.objects.select_for_update()
            .filter(date=for_date, meal_id__in=meal_ids)
            .order_by("meal_id")
        }
        meals = Meal.objects.in_bulk(meal_ids)

        order = Order.objects.create(student=student, for_date=for_date, note=note)
        total = Decimal("0")
        for line in sorted(items, key=lambda entry: entry["meal"].pk):
            quantity = line["quantity"]
            meal = meals.get(line["meal"].pk)
            row = rows.get(line["meal"].pk)
            name = meal.name if meal else "That meal"
            if meal is None or not meal.is_active or row is None or not row.is_available:
                raise OrderError(f"{name} is not on the menu for {for_date:%d %b %Y}.")
            if row.daily_quantity is not None and row.quantity_reserved + quantity > row.daily_quantity:
                left = row.daily_quantity - row.quantity_reserved
                raise OutOfStock(f"Only {left} left of {name}." if left > 0 else f"{name} is sold out.")

            row.quantity_reserved += quantity
            row.save(update_fields=["quantity_reserved"])
            # The price is read here, on the server, never taken from the request.
            OrderItem.objects.create(
                order=order, meal=meal, meal_name=meal.name, unit_price=meal.price, quantity=quantity
            )
            total += meal.price * quantity

        order.total_amount = total
        order.save(update_fields=["total_amount", "updated_at"])
        OrderStatusHistory.objects.create(
            order=order, from_status="", to_status=OrderStatus.PLACED, changed_by=student, note="Order placed"
        )
    return order


def _release_stock(order):
    """Give an order's reserved portions back. Caller holds the order lock inside a transaction."""
    items = sorted(order.items.all(), key=lambda item: item.meal_id)
    rows = {
        row.meal_id: row
        for row in MealAvailability.objects.select_for_update()
        .filter(date=order.for_date, meal_id__in=[item.meal_id for item in items])
        .order_by("meal_id")
    }
    for item in items:
        row = rows.get(item.meal_id)
        if row is not None:
            row.quantity_reserved = max(0, row.quantity_reserved - item.quantity)
            row.save(update_fields=["quantity_reserved"])


def _move(order, new_status, actor, note):
    """Apply a status change. The caller holds the order lock inside a transaction."""
    if not order.can_move_to(new_status):
        raise InvalidTransition(
            f"An order that is {order.get_status_display().lower()} cannot be changed to "
            f"{OrderStatus(new_status).label.lower()}."
        )
    if new_status == OrderStatus.CANCELLED:
        _release_stock(order)

    old_status = order.status
    order.status = new_status
    fields = ["status", "updated_at"]
    if new_status == OrderStatus.PAID:
        order.paid_at = timezone.now()
        fields.append("paid_at")
    order.save(update_fields=fields)
    OrderStatusHistory.objects.create(
        order=order, from_status=old_status, to_status=new_status, changed_by=actor, note=note[:255]
    )


def _check_actor_may_move(order, new_status, actor):
    if new_status == OrderStatus.PAID:
        raise PermissionDenied("An order becomes Paid only when the payment is confirmed.")
    if actor is None or not actor.is_active:
        raise PermissionDenied()
    if actor.role in (Role.STAFF, Role.MANAGER):
        return
    if actor.role == Role.STUDENT:
        if order.student_id != actor.pk:
            raise PermissionDenied("You can only change your own orders.")
        if new_status != OrderStatus.CANCELLED:
            raise PermissionDenied("Students can only cancel their own orders.")
        if order.status != OrderStatus.PLACED:
            raise PermissionDenied("Once an order is paid, only cafeteria staff can cancel it.")
        return
    raise PermissionDenied()


@retry_on_deadlock()
def change_status(order_id, new_status, actor, note=""):
    """A person (student, staff or manager) changes an order's status."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_id)
        _check_actor_may_move(order, new_status, actor)
        if new_status == OrderStatus.CANCELLED and order.payments.filter(status=PaymentStatus.PENDING).exists():
            # The student may be about to enter their PIN. Cancelling now could take their money for nothing.
            raise InvalidTransition(
                "A payment for this order is still in progress. Wait for it to finish before cancelling."
            )
        _move(order, new_status, actor, note)
    return order


@retry_on_deadlock()
def mark_as_paid(order_id, note="Payment confirmed"):
    """
    Called by the payment system (never by an API caller) once a payment is confirmed.
    Safe to call twice: an order that is already paid is left alone.
    """
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_id)
        if order.status in (OrderStatus.PAID, OrderStatus.PREPARING, OrderStatus.READY, OrderStatus.COLLECTED):
            return order
        _move(order, OrderStatus.PAID, None, note)
    return order


def expire_unpaid_orders(max_age_minutes=PAYMENT_WINDOW_MINUTES, now=None):
    """Cancel unpaid orders that are too old and free their stock. Returns how many were cancelled."""
    cutoff = (now or timezone.now()) - timedelta(minutes=max_age_minutes)
    candidate_ids = list(
        Order.objects.filter(status=OrderStatus.PLACED, created_at__lt=cutoff)
        .exclude(payments__status=PaymentStatus.PENDING)  # a payment is still in progress: wait for it
        .values_list("pk", flat=True)
    )
    expired = 0
    for pk in candidate_ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=pk)
            if order.status != OrderStatus.PLACED:  # changed while we were looking, for example just paid
                continue
            _move(order, OrderStatus.CANCELLED, None, "Expired: not paid in time")
            expired += 1
    return expired
