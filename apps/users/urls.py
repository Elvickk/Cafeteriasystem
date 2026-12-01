from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .login_guard import GuardedLoginView, GuardedRegisterView
from .views import LogoutView, MeView

urlpatterns = [
    path("register/", GuardedRegisterView.as_view(), name="register"),
    path("login/", GuardedLoginView.as_view(), name="login"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", MeView.as_view(), name="me"),
]
