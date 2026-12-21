from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from autoservice.models import Appointment, Car, Mechanic, Service, UserProfile


class Command(BaseCommand):
    help = "Создаёт демонстрационные данные автосервиса"

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default="",
            help="Пароль для демо-пользователей (если требуется для входа)",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        password = options.get("password")

        client, client_created = User.objects.get_or_create(
            username="demo_client",
            defaults={"email": "demo-client@example.com"},
        )
        if client_created:
            if password:
                client.set_password(password)
            else:
                client.set_unusable_password()
            client.save(update_fields=["password"])
        elif password:
            client.set_password(password)
            client.save(update_fields=["password"])

        staff, staff_created = User.objects.get_or_create(
            username="demo_staff",
            defaults={"email": "demo-staff@example.com"},
        )
        if staff_created:
            if password:
                staff.set_password(password)
            else:
                staff.set_unusable_password()
            staff.save(update_fields=["password"])
        elif password:
            staff.set_password(password)
            staff.save(update_fields=["password"])

        UserProfile.objects.update_or_create(
            user=client,
            defaults={"role": UserProfile.Role.CLIENT},
        )
        UserProfile.objects.update_or_create(
            user=staff,
            defaults={"role": UserProfile.Role.STAFF},
        )

        services_data = [
            ("Демонстрационная диагностика", 45, "12000.00"),
            ("Демонстрационная замена масла", 60, "18000.00"),
            ("Демонстрационная проверка тормозов", 30, "9000.00"),
        ]

        services = []
        for name, duration, price in services_data:
            service, _ = Service.objects.get_or_create(
                name=name,
                defaults={
                    "duration_minutes": duration,
                    "price": price,
                    "description": "Демонстрационная услуга",
                    "is_active": True,
                },
            )
            services.append(service)

        car, _ = Car.objects.get_or_create(
            license_plate="DEMO001",
            defaults={
                "owner": client,
                "make": "Toyota",
                "model": "Camry",
                "year": 2020,
                "vin": "JTNB11HK503000009",
            },
        )

        mechanic, _ = Mechanic.objects.get_or_create(
            user=staff,
            defaults={
                "full_name": "Демонстрационный механик",
                "specialization": "Диагностика и ремонт",
                "is_active": True,
            },
        )

        appointment_date = timezone.localdate()
        local_timezone = timezone.get_current_timezone()

        for index, service in enumerate(services):
            scheduled_at = timezone.make_aware(
                datetime.combine(
                    appointment_date,
                    time(hour=9 + index),
                ),
                local_timezone,
            )

            Appointment.objects.update_or_create(
                client=client,
                car=car,
                service=service,
                defaults={
                    "scheduled_at": scheduled_at,
                    "mechanic": mechanic,
                    "status": Appointment.Status.CREATED,
                },
            )

        self.stdout.write(
            self.style.SUCCESS("Демонстрационные данные готовы.")
        )
