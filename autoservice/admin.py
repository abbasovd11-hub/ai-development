from django.contrib import admin

from .models import ActionLog, Appointment, Car, Mechanic, Service, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "role", "phone", "created_at")
    list_filter = ("role",)
    search_fields = ("user__username", "user__email", "phone")


@admin.register(Car)
class CarAdmin(admin.ModelAdmin):
    list_display = ("id", "make", "model", "year", "license_plate", "owner")
    search_fields = ("make", "model", "license_plate", "vin", "owner__username")


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "duration_minutes", "price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Mechanic)
class MechanicAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "specialization", "phone", "is_active")
    list_filter = ("is_active",)
    search_fields = ("full_name", "specialization", "phone")


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "client",
        "car",
        "service",
        "mechanic",
        "scheduled_at",
        "status",
    )
    list_filter = ("status", "scheduled_at")
    search_fields = (
        "client__username",
        "car__license_plate",
        "service__name",
        "mechanic__full_name",
    )


@admin.register(ActionLog)
class ActionLogAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "actor", "action", "target_model", "target_id")
    list_filter = ("action", "target_model")
    search_fields = ("action", "actor__username", "target_model")
    readonly_fields = ("created_at",)
