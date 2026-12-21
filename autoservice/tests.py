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

    def test_appointment_date_filtering(self):
        # Создаем записи на разные даты
        base_date = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        
        # Вчерашняя запись
        Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            scheduled_at=base_date - timezone.timedelta(days=1),
            status=Appointment.Status.CREATED
        )
        # Завтрашняя запись
        Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            scheduled_at=base_date + timezone.timedelta(days=1),
            status=Appointment.Status.CREATED
        )

        url = reverse("appointment-list")
        
        # Тест date_from
        today_str = base_date.strftime("%Y-%m-%d")
        response = self.api_client.get(url, {"date_from": today_str})
        # Должны увидеть сегодняшнюю (из setUp) и завтрашнюю
        self.assertEqual(len(response.data), 2)

        # Тест date_to
        response = self.api_client.get(url, {"date_to": today_str})
        # Должны увидеть вчерашнюю и сегодняшнюю
        self.assertEqual(len(response.data), 2)

        # Тест диапазона (только сегодня)
        response = self.api_client.get(url, {"date_from": today_str, "date_to": today_str})
        self.assertEqual(len(response.data), 1)
        
        # Тест неверного формата даты
        response = self.api_client.get(url, {"date_from": "invalid-date"})
        self.assertEqual(response.status_code, 400)

    def test_client_cannot_filter_others_appointments(self):
        other_user = User.objects.create_user(username="other", password="pass")
        UserProfile.objects.create(user=other_user, role=UserProfile.Role.CLIENT)
        
        # Запись другого клиента на сегодня
        Appointment.objects.create(
            client=other_user, car=self.car, service=self.service,
            scheduled_at=self.appointment.scheduled_at,
            status=Appointment.Status.CREATED
        )

        self.api_client.force_authenticate(user=self.client_user)
        url = reverse("appointment-list")
        today_str = self.appointment.scheduled_at.strftime("%Y-%m-%d")
        
        response = self.api_client.get(url, {"date_from": today_str})
        # Клиент видит только 1 свою запись, даже если у других тоже есть записи на эту дату
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["client"], self.client_user.id)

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


class AppointmentExportTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(
            username="staff_export", password="pass"
        )
        UserProfile.objects.create(
            user=self.staff_user, role=UserProfile.Role.STAFF
        )
        self.client_user = User.objects.create_user(
            username="client_export", password="pass"
        )
        UserProfile.objects.create(
            user=self.client_user, role=UserProfile.Role.CLIENT
        )

        self.car = Car.objects.create(
            owner=self.client_user, make="T", model="C", year=2020,
            license_plate="EXP001", vin="12345678901234567"
        )
        self.service = Service.objects.create(
            name="S1", duration_minutes=30, price=100
        )
        
        self.date = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        self.appointment = Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            scheduled_at=self.date, status=Appointment.Status.CREATED
        )

        self.api_client = APIClient()
        self.export_url = reverse("appointment-export-csv")

    def test_client_cannot_export_csv(self):
        self.api_client.force_authenticate(user=self.client_user)
        response = self.api_client.get(self.export_url)
        self.assertEqual(response.status_code, 403)

    def test_staff_can_export_csv_with_filters(self):
        # Создаем еще одну запись на другой день
        Appointment.objects.create(
            client=self.client_user, car=self.car, service=self.service,
            scheduled_at=self.date + timezone.timedelta(days=2),
            status=Appointment.Status.CREATED
        )

        self.api_client.force_authenticate(user=self.staff_user)
        
        # Фильтр на сегодня
        today_str = self.date.strftime("%Y-%m-%d")
        response = self.api_client.get(self.export_url, {"date_from": today_str, "date_to": today_str})
        
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        
        content = response.content.decode("utf-8-sig") # Пропускаем BOM
        lines = content.strip().split("\r\n")
        
        # Заголовок + 1 строка данных
        self.assertEqual(len(lines), 2)
        self.assertIn("Клиент;Автомобиль;Услуга", lines[0])
        self.assertIn("client_export", lines[1])
