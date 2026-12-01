from django.urls import path

from .views import MpesaCallbackView, PayForOrderView, PaymentDetailView, PaymentListView

urlpatterns = [
    path("orders/<int:pk>/pay/", PayForOrderView.as_view(), name="order-pay"),
    path("payments/", PaymentListView.as_view(), name="payment-list"),
    path("payments/<int:pk>/", PaymentDetailView.as_view(), name="payment-detail"),
    path("payments/mpesa/callback/<str:secret>/", MpesaCallbackView.as_view(), name="mpesa-callback"),
]
