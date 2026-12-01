from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.views import APIView

from apps.menu.views import parse_date_param
from apps.users.models import Role
from apps.users.permissions import IsStudent

from .models import Order, OrderStatus, OrderStatusHistory
from .serializers import OrderSerializer, PlaceOrderSerializer, StatusChangeSerializer
from .services import change_status, place_order


def order_queryset():
    """Orders with their items and history loaded in a fixed number of queries."""
    return Order.objects.select_related("student").prefetch_related(
        "items",
        Prefetch("status_history", queryset=OrderStatusHistory.objects.select_related("changed_by")),
    )


def visible_orders(user):
    """Students see only their own orders. Staff and managers see all of them."""
    orders = order_queryset()
    if user.role == Role.STUDENT:
        return orders.filter(student=user)
    if user.role in (Role.STAFF, Role.MANAGER):
        return orders
    return orders.none()


class OrderListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/orders/  your orders (staff and managers: all orders). Filters: ?status= and ?date=
    POST /api/orders/  place an order (students only)
    """

    serializer_class = OrderSerializer

    def get_permissions(self):
        return [IsStudent()] if self.request.method == "POST" else [IsAuthenticated()]

    def get_queryset(self):
        orders = visible_orders(self.request.user)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            status_filter = status_filter.upper()
            if status_filter not in OrderStatus.values:
                raise ValidationError({"status": f"Choose one of: {', '.join(OrderStatus.values)}."})
            orders = orders.filter(status=status_filter)
        raw_date = self.request.query_params.get("date")
        if raw_date:
            orders = orders.filter(for_date=parse_date_param(raw_date))
        return orders.order_by("-created_at")

    def create(self, request, *args, **kwargs):
        serializer = PlaceOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = place_order(
            student=request.user,
            items=[{"meal": line["meal"], "quantity": line["quantity"]} for line in data["items"]],
            for_date=data.get("for_date"),
            note=data.get("note", ""),
        )
        fresh = order_queryset().get(pk=order.pk)
        return Response(OrderSerializer(fresh, context={"request": request}).data, status=status.HTTP_201_CREATED)


class OrderDetailView(generics.RetrieveAPIView):
    """GET /api/orders/<id>/  one order. The frontend polls this to show progress."""

    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        return visible_orders(self.request.user)


class OrderStatusView(APIView):
    """POST /api/orders/<id>/status/  {"status": "PREPARING", "note": "..."}"""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        order = get_object_or_404(visible_orders(request.user), pk=pk)
        serializer = StatusChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        change_status(
            order.pk,
            serializer.validated_data["status"],
            request.user,
            serializer.validated_data.get("note", ""),
        )
        fresh = order_queryset().get(pk=order.pk)
        return Response(OrderSerializer(fresh, context={"request": request}).data)
