from datetime import date

from django.contrib.auth import get_user_model
from django.db.models import Count, IntegerField, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.views import APIView

from apps.menu.views import parse_date_param
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.orders.serializers import OrderSerializer
from apps.orders.views import order_queryset
from apps.payments.models import Payment
from apps.users.models import Role
from apps.users.permissions import IsCafeteriaStaff, IsManager

from . import services
from .serializers import (
    AttentionPaymentSerializer,
    CreateStaffSerializer,
    ManagedUserSerializer,
    ResolvePaymentSerializer,
    UpdateUserSerializer,
)

User = get_user_model()
KITCHEN_STATUSES = [OrderStatus.PAID, OrderStatus.PREPARING, OrderStatus.READY]
QUEUE_LIMIT = 200


def requested_day(request):
    raw = request.query_params.get("date")
    return parse_date_param(raw) if raw else timezone.localdate()


# ------------------------------------------------------------------------------------ staff
class StaffQueueView(APIView):
    """
    GET /api/staff/queue/?date=YYYY-MM-DD  (default today)
    The kitchen's list: paid orders waiting to be cooked, being cooked, and ready for collection,
    oldest payment first. "counts" covers every status for that day.
    """

    permission_classes = [IsCafeteriaStaff]

    def get(self, request):
        day = requested_day(request)
        counts = {value: 0 for value in OrderStatus.values}
        for row in Order.objects.filter(for_date=day).order_by().values("status").annotate(n=Count("id")):
            counts[row["status"]] = row["n"]
        orders = order_queryset().filter(for_date=day, status__in=KITCHEN_STATUSES).order_by("paid_at", "id")[:QUEUE_LIMIT]
        return Response({
            "date": day.isoformat(),
            "counts": counts,
            "orders": OrderSerializer(orders, many=True, context={"request": request}).data,
        })


class StaffPrepListView(APIView):
    """
    GET /api/staff/prep-list/?date=YYYY-MM-DD  (default today)
    How many portions of each meal to cook:
      to_prepare        paid orders not ready yet (PAID + PREPARING)
      ready             cooked and waiting for the student
      awaiting_payment  reserved but unpaid, so do not cook these yet
    """

    permission_classes = [IsCafeteriaStaff]

    def get(self, request):
        day = requested_day(request)

        def portions(*statuses):
            return Coalesce(Sum("quantity", filter=Q(order__status__in=statuses)), 0, output_field=IntegerField())

        rows = (
            OrderItem.objects.filter(order__for_date=day, order__status__in=[OrderStatus.PLACED, *KITCHEN_STATUSES])
            .order_by().values("meal_id")
            .annotate(
                name=Max("meal_name"),  # not "meal_name": an annotation may not reuse a field's name
                to_prepare=portions(OrderStatus.PAID, OrderStatus.PREPARING),
                ready=portions(OrderStatus.READY),
                awaiting_payment=portions(OrderStatus.PLACED),
            )
            .order_by("-to_prepare", "name")
        )
        meals = [
            {"meal_id": r["meal_id"], "meal_name": r["name"], "to_prepare": r["to_prepare"],
             "ready": r["ready"], "awaiting_payment": r["awaiting_payment"]}
            for r in rows
        ]
        return Response({"date": day.isoformat(), "meals": meals})


class StaffLookupView(APIView):
    """GET /api/staff/lookup/?reference=ORD-20261201-ABC234  Find an order at the counter."""

    permission_classes = [IsCafeteriaStaff]

    def get(self, request):
        reference = (request.query_params.get("reference") or "").strip().upper()
        if not reference:
            raise ValidationError({"reference": "Enter the order reference."})
        order = get_object_or_404(order_queryset(), reference=reference)
        return Response(OrderSerializer(order, context={"request": request}).data)


# ------------------------------------------------------------------------------------ manager: payments
class AttentionPaymentsView(generics.ListAPIView):
    """GET /api/manager/payments/attention/  Payments waiting for a refund or a review."""

    permission_classes = [IsManager]
    serializer_class = AttentionPaymentSerializer

    def get_queryset(self):
        return services.attention_payments()


class ResolvePaymentView(APIView):
    """POST /api/manager/payments/<id>/resolve/  {"note": "Reversed in M-Pesa, ref ABC123"}"""

    permission_classes = [IsManager]

    def post(self, request, pk):
        payment = get_object_or_404(Payment, pk=pk)
        serializer = ResolvePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.resolve_payment(payment.pk, request.user, serializer.validated_data["note"])
        fresh = Payment.objects.select_related("order", "order__student").get(pk=payment.pk)
        return Response(AttentionPaymentSerializer(fresh).data)


# ------------------------------------------------------------------------------------ manager: reports
def report_date(request, name, default):
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError({name: "Use the format YYYY-MM-DD."})


class SalesReportView(APIView):
    """GET /api/manager/reports/summary/?from=YYYY-MM-DD&to=YYYY-MM-DD  (default: the last 7 days)"""

    permission_classes = [IsManager]

    def get(self, request):
        default_start, default_end = services.default_period()
        start = report_date(request, "from", default_start)
        end = report_date(request, "to", default_end)
        if start > end:
            raise ValidationError({"from": "The start date must not be after the end date."})
        if (end - start).days + 1 > services.MAX_REPORT_DAYS:
            raise ValidationError({"to": f"A report can cover at most {services.MAX_REPORT_DAYS} days."})
        return Response(services.sales_report(start, end))


# ------------------------------------------------------------------------------------ manager: accounts
class ManagerUserListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/manager/users/  Filters: ?role=STAFF  ?active=true|false  ?q=<name, email or student number>
    POST /api/manager/users/  Create a cafeteria staff account.
    """

    permission_classes = [IsManager]
    serializer_class = ManagedUserSerializer

    def get_queryset(self):
        users = User.objects.all()
        role = self.request.query_params.get("role")
        if role:
            role = role.upper()
            if role not in Role.values:
                raise ValidationError({"role": f"Choose one of: {', '.join(Role.values)}."})
            users = users.filter(role=role)
        active = self.request.query_params.get("active")
        if active:
            if active.lower() not in ("true", "false"):
                raise ValidationError({"active": "Use true or false."})
            users = users.filter(is_active=active.lower() == "true")
        query = (self.request.query_params.get("q") or "").strip()
        if query:
            users = users.filter(
                Q(email__icontains=query) | Q(first_name__icontains=query)
                | Q(last_name__icontains=query) | Q(student_number__icontains=query)
            )
        return users.order_by("email")

    def create(self, request, *args, **kwargs):
        serializer = CreateStaffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(ManagedUserSerializer(user).data, status=status.HTTP_201_CREATED)


class ManagerUserDetailView(APIView):
    """
    GET   /api/manager/users/<id>/
    PATCH /api/manager/users/<id>/  {"is_active": false} or {"role": "STAFF"}
    A manager cannot change their own account or another manager's here (use the admin site).
    """

    permission_classes = [IsManager]

    def get(self, request, pk):
        return Response(ManagedUserSerializer(get_object_or_404(User, pk=pk)).data)

    def patch(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            raise PermissionDenied("You cannot change your own account here.")
        if target.role == Role.MANAGER or target.is_superuser:
            raise PermissionDenied("Manager accounts can only be changed in the admin site.")
        serializer = UpdateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = serializer.validated_data
        for field, value in changes.items():
            setattr(target, field, value)
        if changes:
            target.save(update_fields=list(changes))
        return Response(ManagedUserSerializer(target).data)
