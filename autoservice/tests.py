from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import ActionLog, Appointment, Car, Service, UserProfile


User = get_user_model()


class AppointmentStatusTests(TestCase):
    def setUp(self):
        self.client_user = User.objects.create_user(
            username="test_client",
            password="test_password_123",
        )
        self.staff_user = User.objects.create_user(
            username="test_staff",
            password="test_password_123",
        )

        UserProfile.objects.update_or_create(
            user=self.client_user,
            defaults={"role": UserProfile.Role.CLIENT},
        )
        UserProfile.objects.update_or_create(
            user=self.staff_user,
            defaults={"role": UserProfile.Role.STAFF},
        )

        self.car = Car.objects.create(
            owner=self.client_user,
            make="Toyota",
            model="Camry",
            year=2020,
            license_plate="TEST001",
            vin="JTNB11HK503000001",
        )

        self.service = Service.objects.create(
            name="Тестовая диагностика",
            duration_minutes=60,
            price="10000.00",
            is_active=True,
        )

        self.appointment = Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=timezone.now(),
            status=Appointment.Status.CREATED,
        )

        self.api_client = APIClient()
        self.api_client.force_authenticate(user=self.staff_user)
        self.status_url = reverse(
            "appointment-set-status",
            kwargs={"pk": self.appointment.pk},
        )

    def test_invalid_status_transition_returns_409(self):
        self.appointment.status = Appointment.Status.COMPLETED
        self.appointment.save(update_fields=["status"])

        response = self.api_client.post(
            self.status_url,
            {"status": Appointment.Status.CONFIRMED},
            format="json",
        )

        self.assertEqual(response.status_code, 409)

        self.appointment.refresh_from_db()
        self.assertEqual(
            self.appointment.status,
            Appointment.Status.COMPLETED,
        )
        self.assertFalse(
            ActionLog.objects.filter(
                action="appointment_status_changed",
                appointment=self.appointment,
            ).exists()
        )

    def test_valid_status_transition_updates_status_and_creates_log(self):
        response = self.api_client.post(
            self.status_url,
            {"status": Appointment.Status.CONFIRMED},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.appointment.refresh_from_db()
        self.assertEqual(
            self.appointment.status,
            Appointment.Status.CONFIRMED,
        )
        self.assertTrue(
            ActionLog.objects.filter(
                action="appointment_status_changed",
                appointment=self.appointment,
                actor=self.staff_user,
            ).exists()
        )