from django.test import SimpleTestCase

from apps.users.phone import normalize_phone


class NormalizePhoneTests(SimpleTestCase):
    def test_valid_formats_all_become_254_form(self):
        cases = {
            "0712345678": "254712345678",
            "+254 712 345 678": "254712345678",
            "254712345678": "254712345678",
            "712345678": "254712345678",
            "0112345678": "254112345678",
            "0722-000-111": "254722000111",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone(raw), expected)

    def test_invalid_numbers_are_refused(self):
        for raw in ["", None, "12345", "0212345678", "25471234567", "07123456789", "abc"]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    normalize_phone(raw)