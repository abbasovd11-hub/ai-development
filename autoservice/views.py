import csv
from datetime import datetime, timedelta

from django.db import transaction
from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import log_action
from .models import ActionLog, Appointment, Car, Mechanic, Service, UserProfile
from .permissions import (
    IsAdmin,
    IsAppointmentParticipantOrStaffAdmin,
    IsCarOwnerOrStaffAdmin,
    IsStaffOrAdmin,
    IsStaffOrAdminOrReadOnly,
    get_user_role,
)
from .serializers import (
    ActionLogSerializer,
    AppointmentSerializer,
    AppointmentStatusSerializer,
    CarSerializer,
    MechanicSerializer,
    RegisterSerializer,
    ServiceSerializer,
    UserProfileSerializer,
)


ACTIVE_APPOINTMENT_STATUSES = (
    Appointment.Status.CREATED,
    Appointment.Status.CONFIRMED,
)

ALLOWED_TRANSITIONS = {
    Appointment.Status.CREATED: {
        Appointment.Status.CONFIRMED,
        Appointment.Status.CANCELLED,
    },
    Appointment.Status.CONFIRMED: {
        Appointment.Status.COMPLETED,
        Appointment.Status.CANCELLED,
    },
    Appointment.Status.COMPLETED: set(),
    Appointment.Status.CANCELLED: set(),
}


def sanitize_csv_value(value) -> str:
    """Экранирует опасные символы для защиты от CSV Injection (формул)."""
    s = str(value) if value is not None else ""
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def lock_and_check_mechanic(
    mechanic,
    scheduled_at,
    end_at,
    exclude_appointment_id=None,
):
    """Блокирует механика и проверяет, свободен ли он в это время."""
    locked_mechanic = Mechanic.objects.select_for_update().get(
        pk=mechanic.pk
    )

    conflicts = Appointment.objects.filter(
        mechanic=locked_mechanic,
        status__in=ACTIVE_APPOINTMENT_STATUSES,
        scheduled_at__lt=end_at,
        end_at__gt=scheduled_at,
    )

    if exclude_appointment_id is not None:
        conflicts = conflicts.exclude(pk=exclude_appointment_id)

    if conflicts.exists():
        raise ValidationError(
            {
                "scheduled_at": (
                    "У этого механика уже есть запись "
                    "на выбранное время."
                )
            }
        )

    return locked_mechanic


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        log_action(
            actor=user,
            action="user_registered",
            target_model="User",
            target_id=user.id,
            details={"username": user.username},
        )

        profile = user.profile

        return Response(
            UserProfileSerializer(profile).data,
            status=status.HTTP_201_CREATED,
        )


class MeProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(
            user=request.user,
            defaults={"role": get_user_role(request.user)},
        )

        return Response(UserProfileSerializer(profile).data)

    def patch(self, request):
        profile, _ = UserProfile.objects.get_or_create(
            user=request.user,
            defaults={"role": get_user_role(request.user)},
        )

        serializer = UserProfileSerializer(
            profile,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        log_action(
            actor=request.user,
            action="profile_updated",
            target_model="UserProfile",
            target_id=profile.id,
            details={"fields": list(serializer.validated_data.keys())},
        )

        return Response(serializer.data)


class CarViewSet(viewsets.ModelViewSet):
    serializer_class = CarSerializer
    permission_classes = [IsAuthenticated, IsCarOwnerOrStaffAdmin]

    def get_queryset(self):
        role = get_user_role(self.request.user)

        if role in (UserProfile.Role.STAFF, UserProfile.Role.ADMIN):
            return Car.objects.select_related("owner").all()

        return Car.objects.select_related("owner").filter(
            owner=self.request.user
        )

    def perform_create(self, serializer):
        car = serializer.save(owner=self.request.user)

        log_action(
            actor=self.request.user,
            action="car_created",
            target_model="Car",
            target_id=car.id,
            details={"license_plate": car.license_plate},
        )

    def perform_update(self, serializer):
        car = serializer.save()

        log_action(
            actor=self.request.user,
            action="car_updated",
            target_model="Car",
            target_id=car.id,
            details={"license_plate": car.license_plate},
        )

    def perform_destroy(self, instance):
        car_id = instance.id
        plate = instance.license_plate
        instance.delete()

        log_action(
            actor=self.request.user,
            action="car_deleted",
            target_model="Car",
            target_id=car_id,
            details={"license_plate": plate},
        )


class ServiceViewSet(viewsets.ModelViewSet):
    queryset = Service.objects.all()
    serializer_class = ServiceSerializer
    permission_classes = [IsStaffOrAdminOrReadOnly]

    def get_queryset(self):
        qs = super().get_queryset()

        if get_user_role(self.request.user) == UserProfile.Role.CLIENT:
            return qs.filter(is_active=True)

        return qs

    def perform_create(self, serializer):
        service = serializer.save()

        log_action(
            actor=self.request.user,
            action="service_created",
            target_model="Service",
            target_id=service.id,
            details={"name": service.name},
        )


class MechanicViewSet(viewsets.ModelViewSet):
    queryset = Mechanic.objects.all()
    serializer_class = MechanicSerializer
    permission_classes = [IsStaffOrAdminOrReadOnly]

    def get_queryset(self):
        qs = super().get_queryset()

        if get_user_role(self.request.user) == UserProfile.Role.CLIENT:
            return qs.filter(is_active=True)

        return qs

    def perform_create(self, serializer):
        mechanic = serializer.save()

        log_action(
            actor=self.request.user,
            action="mechanic_created",
            target_model="Mechanic",
            target_id=mechanic.id,
            details={"full_name": mechanic.full_name},
        )


class AppointmentViewSet(viewsets.ModelViewSet):
    serializer_class = AppointmentSerializer
    permission_classes = [
        IsAuthenticated,
        IsAppointmentParticipantOrStaffAdmin,
    ]

    def get_queryset(self):
        role = get_user_role(self.request.user)

        qs = Appointment.objects.select_related(
            "client",
            "car",
            "service",
            "mechanic",
        )

        if role not in (UserProfile.Role.STAFF, UserProfile.Role.ADMIN):
            qs = qs.filter(client=self.request.user)

        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")

        try:
            if date_from:
                dt_from = datetime.strptime(date_from, "%Y-%m-%d")
                qs = qs.filter(scheduled_at__date__gte=dt_from.date())
            if date_to:
                dt_to = datetime.strptime(date_to, "%Y-%m-%d")
                qs = qs.filter(scheduled_at__date__lte=dt_to.date())
        except ValueError:
            raise ValidationError(
                {"detail": "Неверный формат даты. Используйте YYYY-MM-DD."}
            )

        return qs

    def perform_create(self, serializer):
        service = serializer.validated_data["service"]
        scheduled_at = serializer.validated_data["scheduled_at"]
        end_at = scheduled_at + timedelta(
            minutes=service.duration_minutes
        )
        mechanic = serializer.validated_data.get("mechanic")

        with transaction.atomic():
            if mechanic is not None:
                mechanic = lock_and_check_mechanic(
                    mechanic=mechanic,
                    scheduled_at=scheduled_at,
                    end_at=end_at,
                )

            appointment = serializer.save(
                client=self.request.user,
                status=Appointment.Status.CREATED,
                end_at=end_at,
                mechanic=mechanic,
            )

            log_action(
                actor=self.request.user,
                action="appointment_created",
                target_model="Appointment",
                target_id=appointment.id,
                appointment=appointment,
                details={
                    "status": appointment.status,
                    "service_id": service.id,
                },
            )

    @action(detail=True, methods=["post", "patch"], url_path="status")
    def set_status(self, request, pk=None):
        appointment = self.get_object()
        self.check_object_permissions(request, appointment)

        serializer = AppointmentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data["status"]
        role = get_user_role(request.user)

        with transaction.atomic():
            appointment = Appointment.objects.select_for_update().get(
                pk=appointment.pk
            )

            if new_status not in ALLOWED_TRANSITIONS.get(
                appointment.status,
                set(),
            ):
                return Response(
                    {
                        "detail": (
                            f"Переход из статуса '{appointment.status}' "
                            f"в '{new_status}' запрещён."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            if (
                role == UserProfile.Role.CLIENT
                and new_status != Appointment.Status.CANCELLED
            ):
                return Response(
                    {
                        "detail": (
                            "Клиент может только отменить свою запись."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            old_status = appointment.status
            mechanic = serializer.validated_data.get(
                "mechanic",
                appointment.mechanic,
            )

            if (
                new_status in ACTIVE_APPOINTMENT_STATUSES
                and mechanic is not None
            ):
                mechanic = lock_and_check_mechanic(
                    mechanic=mechanic,
                    scheduled_at=appointment.scheduled_at,
                    end_at=appointment.end_at,
                    exclude_appointment_id=appointment.pk,
                )

            appointment.status = new_status

            if "mechanic" in serializer.validated_data:
                appointment.mechanic = mechanic

            appointment.save()

            log_action(
                actor=request.user,
                action="appointment_status_changed",
                target_model="Appointment",
                target_id=appointment.id,
                appointment=appointment,
                details={
                    "from": old_status,
                    "to": new_status,
                },
            )

        return Response(AppointmentSerializer(appointment).data)

    @action(detail=False, methods=["get"], url_path="export-csv")
    def export_csv(self, request):
        if get_user_role(request.user) not in (
            UserProfile.Role.STAFF,
            UserProfile.Role.ADMIN,
        ):
            return Response(status=status.HTTP_403_FORBIDDEN)

        queryset = self.get_queryset()

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            'attachment; filename="appointments.csv"'
        )

        # BOM для корректного открытия в Excel (UTF-8)
        response.write("\ufeff".encode("utf8"))

        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "ID",
                "Клиент",
                "Автомобиль",
                "Услуга",
                "Механик",
                "Время записи",
                "Статус",
            ]
        )

        for app in queryset:
            writer.writerow(
                [
                    sanitize_csv_value(app.id),
                    sanitize_csv_value(app.client.username),
                    sanitize_csv_value(str(app.car)),
                    sanitize_csv_value(app.service.name),
                    sanitize_csv_value(app.mechanic.full_name if app.mechanic else "-"),
                    sanitize_csv_value(app.scheduled_at.strftime("%Y-%m-%d %H:%M")),
                    sanitize_csv_value(app.get_status_display()),
                ]
            )

        return response


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = UserProfile.objects.select_related("user").all()
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated, IsAdmin]


class ActionLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ActionLog.objects.select_related(
        "actor",
        "appointment",
    ).all()
    serializer_class = ActionLogSerializer
    permission_classes = [IsAuthenticated, IsStaffOrAdmin]
