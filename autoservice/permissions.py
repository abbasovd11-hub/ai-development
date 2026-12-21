from rest_framework.permissions import SAFE_METHODS, BasePermission
from .models import UserProfile


def get_user_role(user) -> str:
    if not user or not getattr(user, "is_authenticated", False):
        return UserProfile.Role.CLIENT
    profile = getattr(user, "profile", None)
    if profile and getattr(profile, "role", None):
        return profile.role
    if getattr(user, "is_superuser", False):
        return UserProfile.Role.ADMIN
    if getattr(user, "is_staff", False):
        return UserProfile.Role.STAFF
    return UserProfile.Role.CLIENT


class IsAdmin(BasePermission):
    def has_permission(self, request, view):
        return get_user_role(request.user) == UserProfile.Role.ADMIN


class IsStaffOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return get_user_role(request.user) in (
            UserProfile.Role.STAFF,
            UserProfile.Role.ADMIN,
        )


class IsStaffOrAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return get_user_role(request.user) in (
            UserProfile.Role.STAFF,
            UserProfile.Role.ADMIN,
        )


class IsCarOwnerOrStaffAdmin(BasePermission):
    def has_object_permission(self, request, view, obj):
        if get_user_role(request.user) in (
            UserProfile.Role.STAFF,
            UserProfile.Role.ADMIN,
        ):
            return True
        return obj.owner_id == request.user.id


class IsAppointmentParticipantOrStaffAdmin(BasePermission):
    def has_object_permission(self, request, view, obj):
        if get_user_role(request.user) in (
            UserProfile.Role.STAFF,
            UserProfile.Role.ADMIN,
        ):
            return True
        return obj.client_id == request.user.id
