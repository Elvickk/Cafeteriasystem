from django.urls import path

from .views import (
    AttentionPaymentsView,
    ManagerUserDetailView,
    ManagerUserListCreateView,
    ResolvePaymentView,
    SalesReportView,
    StaffLookupView,
    StaffPrepListView,
    StaffQueueView,
)

urlpatterns = [
    path("staff/queue/", StaffQueueView.as_view(), name="staff-queue"),
    path("staff/prep-list/", StaffPrepListView.as_view(), name="staff-prep-list"),
    path("staff/lookup/", StaffLookupView.as_view(), name="staff-lookup"),
    path("manager/payments/attention/", AttentionPaymentsView.as_view(), name="manager-attention"),
    path("manager/payments/<int:pk>/resolve/", ResolvePaymentView.as_view(), name="manager-resolve"),
    path("manager/reports/summary/", SalesReportView.as_view(), name="manager-report"),
    path("manager/users/", ManagerUserListCreateView.as_view(), name="manager-users"),
    path("manager/users/<int:pk>/", ManagerUserDetailView.as_view(), name="manager-user"),
]
