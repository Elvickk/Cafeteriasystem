"""Login and registration with abuse limits (see core/ratelimit.py for the reasoning)."""
from rest_framework.exceptions import AuthenticationFailed

from core import ratelimit

from .views import LoginView, RegisterView

WINDOW = 15 * 60  # seconds
EMAIL_FAILURES = 5  # wrong passwords allowed per email in the window
IP_FAILURES = 100  # wrong passwords allowed per address in the window (shared campus Wi-Fi friendly)
REGISTER_PER_HOUR = 100  # sign-up attempts per address per hour

LOCKED = "Too many failed login attempts."


class GuardedLoginView(LoginView):
    def post(self, request, *args, **kwargs):
        data = request.data if isinstance(request.data, dict) else {}
        email = str(data.get("email") or "").strip().lower()[:254]
        email_key = f"login-email:{email}"
        ip_key = f"login-ip:{ratelimit.client_ip(request)}"

        # The same message and the same wait whether or not the account exists, so this reveals nothing.
        if email and ratelimit.blocked(email_key, EMAIL_FAILURES):
            ratelimit.raise_throttled(email_key, LOCKED)
        if ratelimit.blocked(ip_key, IP_FAILURES):
            ratelimit.raise_throttled(ip_key, LOCKED)

        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            if email:
                ratelimit.hit(email_key, WINDOW)
            ratelimit.hit(ip_key, WINDOW)
            raise
        if email:
            ratelimit.reset(email_key)  # a correct password clears the count
        return response


class GuardedRegisterView(RegisterView):
    def post(self, request, *args, **kwargs):
        ratelimit.enforce(
            f"register-ip:{ratelimit.client_ip(request)}", REGISTER_PER_HOUR, 3600,
            "Too many sign-ups from this connection.",
        )
        return super().post(request, *args, **kwargs)
