"""Role-based permissions. Each class says which roles may call an endpoint."""
from rest_framework.permissions import BasePermission

from .models import Role


class RolePermission(BasePermission):
    allowed_roles = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in self.allowed_roles
        )


class IsStudent(RolePermission):
    allowed_roles = (Role.STUDENT,)


class IsCafeteriaStaff(RolePermission):
    """Kitchen staff and managers."""
    allowed_roles = (Role.STAFF, Role.MANAGER)


class IsManager(RolePermission):
    allowed_roles = (Role.MANAGER,)