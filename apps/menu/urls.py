from django.urls import path

from .views import (
    AvailabilityDetailView,
    AvailabilityListCreateView,
    MealDetailView,
    MealListCreateView,
    MenuView,
)

urlpatterns = [
    path("menu/", MenuView.as_view(), name="menu"),
    path("meals/", MealListCreateView.as_view(), name="meal-list"),
    path("meals/<int:pk>/", MealDetailView.as_view(), name="meal-detail"),
    path("availability/", AvailabilityListCreateView.as_view(), name="availability-list"),
    path("availability/<int:pk>/", AvailabilityDetailView.as_view(), name="availability-detail"),
]