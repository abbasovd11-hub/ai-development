from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import ActionLog, Appointment, Car, Mechanic, Service, UserProfile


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

    def test_overlapping_appointments_are_forbidden(self):
        # Существующая запись: self.appointment (CREATED)
        # Создаем вторую запись на то же время с тем же механиком
        mechanic = Mechanic.objects.create(full_name="Ivanov", is_active=True)
        self.appointment.mechanic = mechanic
        self.appointment.save()

        # Новая запись перекрывает существующую
        data = {
            "car": self.car.id,
            "service": self.service.id,
            "mechanic": mechanic.id,
            "scheduled_at": self.appointment.scheduled_at + timezone.timedelta(minutes=10),
        }
        
        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.post(reverse("appointment-list"), data, format="json")
        
        self.assertEqual(response.status_code, 400)
        self.assertIn("scheduled_at", response.data)

    def test_adjacent_appointments_are_allowed(self):
        mechanic = Mechanic.objects.create(full_name="Petrov", is_active=True)
        # Запись 1: 10:00 - 11:00
        start1 = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        self.appointment.mechanic = mechanic
        self.appointment.scheduled_at = start1
        self.appointment.end_at = start1 + timezone.timedelta(minutes=60)
        self.appointment.save()

        # Запись 2: 11:00 - 12:00 (ровно в стык)
        data = {
            "car": self.car.id,
            "service": self.service.id,
            "mechanic": mechanic.id,
            "scheduled_at": self.appointment.end_at,
        }
        
        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.post(reverse("appointment-list"), data, format="json")
        
        self.assertEqual(response.status_code, 201)

    def test_assign_busy_mechanic_via_status_update_fails(self):
        m1 = Mechanic.objects.create(full_name="M1", is_active=True)
        start = timezone.now().replace(hour=14, minute=0, second=0, microsecond=0)
        
        # Запись 1 заняла механика
        Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            mechanic=m1, scheduled_at=start, status=Appointment.Status.CONFIRMED,
            end_at=start + timezone.timedelta(minutes=60)
        )

        # Запись 2 (без механика изначально) пытается назначить m1 на то же время
        a2 = Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            scheduled_at=start + timezone.timedelta(minutes=30), 
            status=Appointment.Status.CREATED,
            end_at=start + timezone.timedelta(minutes=90)
        )

        self.api_client.force_authenticate(user=self.staff_user)
        url = reverse("appointment-set-status", kwargs={"pk": a2.pk})
        response = self.api_client.patch(url, {"status": "confirmed", "mechanic": m1.id}, format="json")

        self.assertEqual(response.status_code, 400)
