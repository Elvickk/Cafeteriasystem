from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.users.models import Role
from apps.users.permissions import IsCafeteriaStaff, IsManager, IsStudent

User = get_user_model()
factory = APIRequestFactory()


# Tiny stand-in views, only to test the permission classes in isolation.
class StudentOnlyView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response({"ok": True})


class StaffAreaView(APIView):
    permission_classes = [IsCafeteriaStaff]

    def get(self, request):
        return Response({"ok": True})


class ManagerOnlyView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        return Response({"ok": True})


def make_user(role):
    return User.objects.create_user(
        email=f"{role.lower()}@example.com", password="Str0ng-pass-123",
        first_name="Test", last_name="User", phone_number="254712345678", role=role,
    )


def status_of(view_class, user=None):
    request = factory.get("/")
    if user is not None:
        force_authenticate(request, user=user)
    return view_class.as_view()(request).status_code


class RolePermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = make_user(Role.STUDENT)
        cls.staff = make_user(Role.STAFF)
        cls.manager = make_user(Role.MANAGER)

    def test_student_only_view(self):
        self.assertEqual(status_of(StudentOnlyView, self.student), 200)
        self.assertEqual(status_of(StudentOnlyView, self.staff), 403)
        self.assertEqual(status_of(StudentOnlyView, self.manager), 403)
        self.assertEqual(status_of(StudentOnlyView), 401)

    def test_staff_area_allows_staff_and_manager_only(self):
        self.assertEqual(status_of(StaffAreaView, self.student), 403)
        self.assertEqual(status_of(StaffAreaView, self.staff), 200)
        self.assertEqual(status_of(StaffAreaView, self.manager), 200)
        self.assertEqual(status_of(StaffAreaView), 401)

    def test_manager_only_view(self):
        self.assertEqual(status_of(ManagerOnlyView, self.student), 403)
        self.assertEqual(status_of(ManagerOnlyView, self.staff), 403)
        self.assertEqual(status_of(ManagerOnlyView, self.manager), 200)
        self.assertEqual(status_of(ManagerOnlyView), 401)

    def test_inactive_user_is_refused_even_with_the_right_role(self):
        self.manager.is_active = False
        self.assertEqual(status_of(ManagerOnlyView, self.manager), 403)