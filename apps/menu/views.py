import datetime

from django.utils import timezone
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.views import APIView

from apps.users.permissions import IsManager

from .models import Meal, MealAvailability
from .serializers import AvailabilitySerializer, MealSerializer, MenuItemSerializer


def parse_date_param(raw):
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise ValidationError({"date": "Use the format YYYY-MM-DD, for example 2026-12-01."})


class MenuView(APIView):
    """GET /api/menu/?date=YYYY-MM-DD  Public. Defaults to today."""

    permission_classes = [AllowAny]
    authentication_classes = []  # public: a stale token in the header must not matter

    def get(self, request):
        raw = request.query_params.get("date")
        day = parse_date_param(raw) if raw else timezone.localdate()
        rows = (
            MealAvailability.objects.filter(date=day, is_available=True, meal__is_active=True)
            .select_related("meal")  # one query, not one per meal
            .order_by("meal__name")
        )
        items = MenuItemSerializer(rows, many=True, context={"request": request}).data
        return Response({"date": day.isoformat(), "items": items})


class MealListCreateView(generics.ListCreateAPIView):
    """Managers: list every meal (including hidden ones) and add new ones."""

    permission_classes = [IsManager]
    serializer_class = MealSerializer
    queryset = Meal.objects.order_by("name")


class MealDetailView(generics.RetrieveUpdateAPIView):
    """Managers: view and change a meal. No DELETE: hide it with is_active=false instead."""

    permission_classes = [IsManager]
    serializer_class = MealSerializer
    queryset = Meal.objects.all()


class AvailabilityListCreateView(generics.ListCreateAPIView):
    """Managers: list entries (filter with ?date= and ?meal=) and add a meal to a day."""

    permission_classes = [IsManager]
    serializer_class = AvailabilitySerializer

    def get_queryset(self):
        rows = MealAvailability.objects.select_related("meal").order_by("-date", "meal__name")
        raw_date = self.request.query_params.get("date")
        if raw_date:
            rows = rows.filter(date=parse_date_param(raw_date))
        meal = self.request.query_params.get("meal")
        if meal and meal.isdigit():
            rows = rows.filter(meal_id=int(meal))
        return rows


class AvailabilityDetailView(generics.RetrieveUpdateAPIView):
    """Managers: change an entry's stock or switch it off for the day."""

    permission_classes = [IsManager]
    serializer_class = AvailabilitySerializer
    queryset = MealAvailability.objects.select_related("meal")