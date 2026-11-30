"""Turn the many ways Kenyans write a phone number into the one form M-Pesa needs: 254XXXXXXXXX."""
import re

_VALID = re.compile(r"^254[17]\d{8}$")


def normalize_phone(raw):
    """Return the number as 254712345678, or raise ValueError if it is not a Kenyan mobile number."""
    text = re.sub(r"[\s\-().]", "", str(raw or ""))
    if text.startswith("+"):
        text = text[1:]
    if text.startswith("0"):
        text = "254" + text[1:]
    elif re.fullmatch(r"[17]\d{8}", text):
        text = "254" + text
    if not _VALID.fullmatch(text):
        raise ValueError("Enter a valid Kenyan mobile number, for example 0712 345 678.")
    return text