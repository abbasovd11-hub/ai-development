import csv
import io
from django.contrib.auth import get_user_model
from django.core.management import call_command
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
        mechanic = Mechanic.objects.create(
            full_name="Ivanov",
            is_active=True,
        )
        self.appointment.mechanic = mechanic
        self.appointment.save()

        data = {
            "car": self.car.id,
            "service": self.service.id,
            "mechanic": mechanic.id,
            "scheduled_at": (
                self.appointment.scheduled_at
                + timezone.timedelta(minutes=10)
            ),
        }

        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.post(
            reverse("appointment-list"),
            data,
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_appointment_date_filtering(self):
        base_date = timezone.now().replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )

        Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=base_date - timezone.timedelta(days=1),
            status=Appointment.Status.CREATED,
        )
        Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=base_date + timezone.timedelta(days=1),
            status=Appointment.Status.CREATED,
        )

        url = reverse("appointment-list")
        today_str = base_date.strftime("%Y-%m-%d")

        response = self.api_client.get(
            url,
            {"date_from": today_str},
        )
        self.assertEqual(len(response.data), 2)

        response = self.api_client.get(
            url,
            {"date_to": today_str},
        )
        self.assertEqual(len(response.data), 2)

        response = self.api_client.get(
            url,
            {
                "date_from": today_str,
                "date_to": today_str,
            },
        )
        self.assertEqual(len(response.data), 1)

        response = self.api_client.get(
            url,
            {"date_from": "invalid-date"},
        )
        self.assertEqual(response.status_code, 400)

    def test_client_cannot_filter_others_appointments(self):
        other_user = User.objects.create_user(
            username="other",
            password="pass",
        )
        UserProfile.objects.create(
            user=other_user,
            role=UserProfile.Role.CLIENT,
        )

        Appointment.objects.create(
            client=other_user,
            car=self.car,
            service=self.service,
            scheduled_at=self.appointment.scheduled_at,
            status=Appointment.Status.CREATED,
        )

        self.api_client.force_authenticate(user=self.client_user)
        url = reverse("appointment-list")
        today_str = self.appointment.scheduled_at.strftime("%Y-%m-%d")

        response = self.api_client.get(
            url,
            {"date_from": today_str},
        )

        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["client"],
            self.client_user.id,
        )

    def test_adjacent_appointments_are_allowed(self):
        mechanic = Mechanic.objects.create(
            full_name="Petrov",
            is_active=True,
        )
        start = timezone.now().replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )

        self.appointment.mechanic = mechanic
        self.appointment.scheduled_at = start
        self.appointment.end_at = start + timezone.timedelta(minutes=60)
        self.appointment.save()

        data = {
            "car": self.car.id,
            "service": self.service.id,
            "mechanic": mechanic.id,
            "scheduled_at": self.appointment.end_at,
        }

        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.post(
            reverse("appointment-list"),
            data,
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_assign_busy_mechanic_via_status_update_fails(self):
        mechanic = Mechanic.objects.create(
            full_name="M1",
            is_active=True,
        )
        start = timezone.now().replace(
            hour=14,
            minute=0,
            second=0,
            microsecond=0,
        )

        Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            mechanic=mechanic,
            scheduled_at=start,
            status=Appointment.Status.CONFIRMED,
            end_at=start + timezone.timedelta(minutes=60),
        )

        appointment = Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=start + timezone.timedelta(minutes=30),
            status=Appointment.Status.CREATED,
            end_at=start + timezone.timedelta(minutes=90),
        )

        self.api_client.force_authenticate(user=self.staff_user)
        url = reverse(
            "appointment-set-status",
            kwargs={"pk": appointment.pk},
        )
        response = self.api_client.patch(
            url,
            {
                "status": Appointment.Status.CONFIRMED,
                "mechanic": mechanic.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)


class AppointmentExportTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(
            username="staff_export",
            password="pass",
        )
        UserProfile.objects.create(
            user=self.staff_user,
            role=UserProfile.Role.STAFF,
        )

        self.client_user = User.objects.create_user(
            username="client_export",
            password="pass",
        )
        UserProfile.objects.create(
            user=self.client_user,
            role=UserProfile.Role.CLIENT,
        )

        self.car = Car.objects.create(
            owner=self.client_user,
            make="T",
            model="C",
            year=2020,
            license_plate="EXP001",
            vin="12345678901234567",
        )
        self.service = Service.objects.create(
            name="S1",
            duration_minutes=30,
            price=100,
        )

        self.date = timezone.now().replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )
        Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=self.date,
            status=Appointment.Status.CREATED,
        )

        self.api_client = APIClient()
        self.export_url = reverse("appointment-export-csv")

    def test_client_cannot_export_csv(self):
        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.get(self.export_url)

        self.assertEqual(response.status_code, 403)

    def test_staff_can_export_csv_with_filters(self):
        Appointment.objects.create(
            client=self.client_user,
            car=self.car,
            service=self.service,
            scheduled_at=self.date + timezone.timedelta(days=2),
            status=Appointment.Status.CREATED,
        )

        self.api_client.force_authenticate(user=self.staff_user)
        today_str = self.date.strftime("%Y-%m-%d")

        response = self.api_client.get(
            self.export_url,
            {
                "date_from": today_str,
                "date_to": today_str,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")

        content = response.content.decode("utf-8-sig")
        lines = content.strip().split("\r\n")

        self.assertEqual(len(lines), 2)
        self.assertIn("Клиент;Автомобиль;Услуга", lines[0])
        self.assertIn("client_export", lines[1])

    def test_csv_formula_injection_escaping(self):
        dangerous_client = User.objects.create_user(
            username="=SUM(1+1)",
            password="pass",
        )
        UserProfile.objects.create(
            user=dangerous_client,
            role=UserProfile.Role.CLIENT,
        )
        safe_car = Car.objects.create(
            owner=dangerous_client,
            make="SafeMake",
            model="SafeModel",
            year=2021,
            license_plate="SAFE01",
            vin="76543210987654321",
        )
        Appointment.objects.create(
            client=dangerous_client,
            car=safe_car,
            service=self.service,
            scheduled_at=self.date + timezone.timedelta(days=5),
            status=Appointment.Status.CREATED,
        )

        self.api_client.force_authenticate(user=self.staff_user)
        response = self.api_client.get(self.export_url)
        self.assertEqual(response.status_code, 200)

        content = response.content.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(content), delimiter=";")
        rows = list(reader)

        found_dangerous = False
        found_safe = False
        for row in rows:
            for field in row:
                if field == "'=SUM(1+1)":
                    found_dangerous = True
                if "SafeMake" in field and not field.startswith("'"):
                    found_safe = True

        self.assertTrue(found_dangerous, "Опасное значение не было экранировано кавычкой.")
        self.assertTrue(found_safe, "Обычное значение не должно экранироваться.")


class SeedDemoCommandTests(TestCase):
    def test_running_command_twice_does_not_create_duplicates(self):
        call_command("seed_demo")

        first_counts = (
            User.objects.count(),
            UserProfile.objects.count(),
            Service.objects.count(),
            Mechanic.objects.count(),
            Car.objects.count(),
            Appointment.objects.count(),
        )

        call_command("seed_demo")

        second_counts = (
            User.objects.count(),
            UserProfile.objects.count(),
            Service.objects.count(),
            Mechanic.objects.count(),
            Car.objects.count(),
            Appointment.objects.count(),
        )

        self.assertEqual(first_counts, second_counts)
