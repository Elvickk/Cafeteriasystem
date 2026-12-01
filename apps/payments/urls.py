from django.urls import path

from .views import (
    CardWebhookView,
    MpesaCallbackView,
    PayForOrderView,
    PaymentDetailView,
    PaymentListView,
    PaymentVerifyView,
)

urlpatterns = [
    path("orders/<int:pk>/pay/", PayForOrderView.as_view(), name="order-pay"),
    path("payments/", PaymentListView.as_view(), name="payment-list"),
    path("payments/<int:pk>/", PaymentDetailView.as_view(), name="payment-detail"),
    path("payments/<int:pk>/verify/", PaymentVerifyView.as_view(), name="payment-verify"),
    path("payments/card/webhook/", CardWebhookView.as_view(), name="card-webhook"),
    path("payments/mpesa/callback/<str:secret>/", MpesaCallbackView.as_view(), name="mpesa-callback"),
]
