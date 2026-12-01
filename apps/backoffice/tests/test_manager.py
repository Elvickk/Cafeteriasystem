from apps.orders.models import OrderStatus
from apps.payments.models import PaymentStatus
from apps.users.models import Role

from .base import BackofficeCase

ATTENTION = "/api/manager/payments/attention/"
USERS = "/api/manager/users/"


def resolve_url(payment):
    return f"/api/manager/payments/{payment.pk}/resolve/"


class AttentionSetup(BackofficeCase):
    def setUp(self):
        super().setUp()
        # 1. money that arrived for an order that had already been cancelled (the facade flags these)
        late = self.order(self.s1, (self.pilau, 1))
        self.advance(late, OrderStatus.CANCELLED)
        self.late = self.pay_record(late, PaymentStatus.SUCCESS, reason="REFUND REQUIRED: the payment arrived after the order was cancelled.", receipt="R1")
        # 2. a paid order that staff later cancelled
        paid = self.order(self.s2, (self.beans, 1), paid=True)
        self.paid_then_cancelled = self.pay_record(paid, receipt="R2")
        self.advance(paid, OrderStatus.CANCELLED)
        # 3. an amount that did not match
        mismatch = self.order(self.s3, (self.beans, 2))
        self.mismatch = self.pay_record(mismatch, PaymentStatus.FAILED, reason="REVIEW NEEDED: the provider reported 100 but 300.00 was expected.", receipt="R3")
        # 4. a normal paid order: nothing to do
        fine = self.order(self.s1, (self.pilau, 2), paid=True)
        self.fine = self.pay_record(fine, receipt="R4")
        # 5. a normal failed payment: nothing to do
        failed = self.order(self.s2, (self.beans, 1))
        self.failed = self.pay_record(failed, PaymentStatus.FAILED, reason="insufficient funds")


class AttentionListTests(AttentionSetup):
    def test_the_list_holds_exactly_the_payments_that_need_a_manager(self):
        self.client.force_authenticate(user=self.manager)
        rows = {row["id"]: row for row in self.rows(self.client.get(ATTENTION))}

        self.assertEqual(set(rows), {self.late.pk, self.paid_then_cancelled.pk, self.mismatch.pk})
        self.assertEqual(rows[self.late.pk]["kind"], "REFUND_REQUIRED")
        self.assertEqual(rows[self.paid_then_cancelled.pk]["kind"], "REFUND_REQUIRED")
        self.assertIn("cancelled after it was paid", rows[self.paid_then_cancelled.pk]["reason"])
        self.assertEqual(rows[self.mismatch.pk]["kind"], "REVIEW_NEEDED")

    def test_each_row_has_what_the_manager_needs_to_refund(self):
        self.client.force_authenticate(user=self.manager)
        row = next(r for r in self.rows(self.client.get(ATTENTION)) if r["id"] == self.late.pk)
        self.assertEqual(row["student_email"], "s1@example.com")
        self.assertEqual(row["student_phone"], "254712345678")
        self.assertEqual(row["amount"], "350.00")
        self.assertEqual(row["provider_receipt"], "R1")
        self.assertEqual(row["order_status"], "CANCELLED")

    def test_only_managers_may_see_it(self):
        self.assertEqual(self.client.get(ATTENTION).status_code, 401)
        for user in (self.s1, self.staff):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(ATTENTION).status_code, 403)


class ResolvingTests(AttentionSetup):
    def test_resolving_clears_it_from_the_list_and_records_who_and_why(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.post(resolve_url(self.late), {"note": "Reversed in M-Pesa, ref XYZ"}, format="json")

        self.assertEqual(response.status_code, 200)
        self.late.refresh_from_db()
        self.assertTrue(self.late.failure_reason.startswith("RESOLVED (refunded)"))
        self.assertIn(self.manager.email, self.late.failure_reason)
        self.assertIn("ref XYZ", self.late.failure_reason)
        ids = {r["id"] for r in self.rows(self.client.get(ATTENTION))}
        self.assertNotIn(self.late.pk, ids)
        self.assertEqual(len(ids), 2)

    def test_a_cancelled_paid_order_leaves_the_list_once_resolved_and_stays_resolved(self):
        self.client.force_authenticate(user=self.manager)
        self.client.post(resolve_url(self.paid_then_cancelled), {"note": "done"}, format="json")
        self.assertNotIn(self.paid_then_cancelled.pk, {r["id"] for r in self.rows(self.client.get(ATTENTION))})

    def test_a_mismatch_is_marked_reviewed(self):
        self.client.force_authenticate(user=self.manager)
        self.client.post(resolve_url(self.mismatch), {"note": "Customer paid less, topped up in cash"}, format="json")
        self.mismatch.refresh_from_db()
        self.assertTrue(self.mismatch.failure_reason.startswith("RESOLVED (reviewed)"))

    def test_resolving_twice_or_resolving_a_normal_payment_is_a_conflict(self):
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.post(resolve_url(self.late), {"note": "done"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(resolve_url(self.late), {"note": "again"}, format="json").status_code, 409)
        self.assertEqual(self.client.post(resolve_url(self.fine), {"note": "x"}, format="json").status_code, 409)

    def test_a_note_is_required_and_unknown_payments_are_404(self):
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.post(resolve_url(self.late), {}, format="json").status_code, 400)
        self.assertEqual(self.client.post(resolve_url(self.late), {"note": ""}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/manager/payments/99999/resolve/", {"note": "x"}, format="json").status_code, 404)

    def test_only_managers_may_resolve(self):
        for user in (self.s1, self.staff):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.post(resolve_url(self.late), {"note": "x"}, format="json").status_code, 403)


class AccountManagementTests(BackofficeCase):
    def staff_body(self, **changes):
        body = {"email": "New.Cook@Example.com", "first_name": "New", "last_name": "Cook",
                "phone_number": "0722000111", "password": "Long-enough-pass-77"}
        body.update(changes)
        return body

    def test_only_managers_may_manage_accounts(self):
        self.assertEqual(self.client.get(USERS).status_code, 401)
        for user in (self.s1, self.staff):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get(USERS).status_code, 403)
            self.assertEqual(self.client.post(USERS, self.staff_body(), format="json").status_code, 403)

    def test_a_manager_creates_a_staff_account_that_can_log_in(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(USERS, self.staff_body(), format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["role"], "STAFF")
        self.assertEqual(response.data["email"], "new.cook@example.com")
        self.assertEqual(response.data["phone_number"], "254722000111")
        self.assertNotIn("password", response.data)

        self.client.force_authenticate(user=None)
        login = self.client.post("/api/auth/login/", {"email": "new.cook@example.com", "password": "Long-enough-pass-77"}, format="json")
        self.assertEqual(login.status_code, 200)

    def test_the_role_cannot_be_chosen_in_the_request(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.post(USERS, self.staff_body(role="MANAGER"), format="json")
        self.assertEqual(response.data["role"], "STAFF")

    def test_bad_details_are_refused(self):
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.post(USERS, self.staff_body(password="123"), format="json").status_code, 400)
        self.assertEqual(self.client.post(USERS, self.staff_body(email="s1@example.com"), format="json").status_code, 400)
        self.assertEqual(self.client.post(USERS, self.staff_body(phone_number="12345"), format="json").status_code, 400)
        self.assertEqual(self.client.post(USERS, self.staff_body(email="not-an-email"), format="json").status_code, 400)

    def test_the_list_can_be_filtered_and_searched(self):
        self.client.force_authenticate(user=self.manager)
        staff_only = self.rows(self.client.get(USERS, {"role": "STAFF"}))
        self.assertEqual([u["email"] for u in staff_only], [self.staff.email])
        found = self.rows(self.client.get(USERS, {"q": "s2@"}))
        self.assertEqual([u["email"] for u in found], ["s2@example.com"])
        self.assertEqual(self.client.get(USERS, {"role": "WIZARD"}).status_code, 400)
        self.assertEqual(self.client.get(USERS, {"active": "maybe"}).status_code, 400)

    def test_deactivating_an_account_stops_it_logging_in(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.patch(f"{USERS}{self.staff.pk}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

        self.client.force_authenticate(user=None)
        login = self.client.post("/api/auth/login/", {"email": self.staff.email, "password": "Str0ng-pass-123"}, format="json")
        self.assertEqual(login.status_code, 401)

    def test_a_student_can_be_made_staff_but_never_a_manager(self):
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.patch(f"{USERS}{self.s1.pk}/", {"role": "STAFF"}, format="json").data["role"], Role.STAFF)
        self.assertEqual(self.client.patch(f"{USERS}{self.s1.pk}/", {"role": "MANAGER"}, format="json").status_code, 400)

    def test_a_manager_cannot_change_themselves_or_another_manager(self):
        other = self.manager.__class__.objects.create_user(
            email="boss2@example.com", password="Str0ng-pass-123", first_name="B", last_name="Two", role=Role.MANAGER)
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.patch(f"{USERS}{self.manager.pk}/", {"is_active": False}, format="json").status_code, 403)
        self.assertEqual(self.client.patch(f"{USERS}{other.pk}/", {"is_active": False}, format="json").status_code, 403)
        other.refresh_from_db()
        self.assertTrue(other.is_active)

    def test_one_account_can_be_read_and_a_missing_one_is_404(self):
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.get(f"{USERS}{self.s1.pk}/").data["email"], "s1@example.com")
        self.assertEqual(self.client.get(f"{USERS}99999/").status_code, 404)
