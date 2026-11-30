class ReadOnlyAdminMixin:
    """Lets people view records in the admin site, but not add, edit or delete them.
    Orders and payments must change only through the API's checked rules."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False