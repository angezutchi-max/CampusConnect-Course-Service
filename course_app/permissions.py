from rest_framework.permissions import BasePermission


class CourseActorPermission(BasePermission):
    """
    Role rules for Course endpoints; API object ownership is checked separately.
    """

    message = "Votre rôle n'est pas autorisé pour cette opération Course."
    allowed_roles_by_method = {}
    lecturer_owned_methods = set()

    def has_permission(self, request, view):
        if request.method == 'OPTIONS':
            return True
        if not getattr(request.user, 'is_authenticated', False):
            return False

        allowed_roles = getattr(view, 'allowed_roles_by_method', {}).get(
            request.method,
            set(),
        )
        return request.user.role in allowed_roles

    def has_object_permission(self, request, view, obj):
        if request.user.role != 'LECTURER':
            return True
        if request.method not in getattr(view, 'lecturer_owned_methods', set()):
            return True

        assigned_id = getattr(obj, 'assigned_lecturer_id', None) or ''
        return assigned_id.casefold() == request.user.user_id.casefold()
