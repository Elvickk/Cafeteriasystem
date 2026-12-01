"""
Payment settings, read from environment variables (your .env file) each time they are needed.
No key or secret is ever written in the code.
"""
import os
from dataclasses import dataclass

MIN_CALLBACK_SECRET_LENGTH = 16


def _env(name, default=""):
    return (os.environ.get(name) or default).strip()


@dataclass(frozen=True)
class DarajaConfig:
    environment: str
    consumer_key: str
    consumer_secret: str
    shortcode: str
    passkey: str
    callback_base_url: str
    callback_secret: str
    transaction_type: str

    @property
    def base_url(self):
        if self.environment == "production":
            return "https://api.safaricom.co.ke"
        return "https://sandbox.safaricom.co.ke"

    @property
    def callback_url(self):
        return f"{self.callback_base_url.rstrip('/')}/api/payments/mpesa/callback/{self.callback_secret}/"

    @property
    def is_complete(self):
        """True only when every value needed to talk to Safaricom is present and sensible."""
        return bool(
            self.consumer_key
            and self.consumer_secret
            and self.shortcode
            and self.passkey
            and self.callback_base_url.startswith("https://")
            and len(self.callback_secret) >= MIN_CALLBACK_SECRET_LENGTH
        )


def daraja_config():
    return DarajaConfig(
        environment=_env("DARAJA_ENVIRONMENT", "sandbox").lower(),
        consumer_key=_env("DARAJA_CONSUMER_KEY"),
        consumer_secret=_env("DARAJA_CONSUMER_SECRET"),
        shortcode=_env("DARAJA_SHORTCODE"),
        passkey=_env("DARAJA_PASSKEY"),
        callback_base_url=_env("DARAJA_CALLBACK_BASE_URL"),
        callback_secret=_env("DARAJA_CALLBACK_SECRET"),
        transaction_type=_env("DARAJA_TRANSACTION_TYPE", "CustomerPayBillOnline"),
    )


@dataclass(frozen=True)
class PaystackConfig:
    secret_key: str
    currency: str
    return_url: str

    base_url = "https://api.paystack.co"  # the same address for test and live; the key decides which

    @property
    def is_complete(self):
        """True only when a real-looking secret key is present (sk_test_... or sk_live_...)."""
        return self.secret_key.startswith("sk_") and len(self.secret_key) >= 20


def paystack_config():
    return PaystackConfig(
        secret_key=_env("PAYSTACK_SECRET_KEY"),
        currency=_env("PAYSTACK_CURRENCY", "KES").upper(),
        return_url=_env("PAYSTACK_RETURN_URL"),
    )
