from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import ActionLog, Appointment, Car, Mechanic, Service, UserProfile

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = UserProfile
        fields = ["id", "username", "email", "role", "phone", "created_at"]
        read_only_fields = ["id", "username", "email", "role", "created_at"]


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, min_length=6)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")

    def validate_username(self, value: str) -> str:
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("Пользователь с таким именем уже существует.")
        return value

    def create(self, validated_data: dict):
        phone = validated_data.pop("phone", "")
        user = User.objects.create_user(
            username=validated_data["username"],
            password=validated_data["password"],
            email=validated_data.get("email", ""),
        )
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                "role": UserProfile.Role.CLIENT,
                "phone": phone,
            },
        )
        return user


class CarSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="owner.username", read_only=True)

    class Meta:
        model = Car
        fields = [
            "id",
            "owner",
            "owner_username",
            "make",
            "model",
            "year",
            "license_plate",
            "vin",
            "created_at",
        ]
        read_only_fields = ["id", "owner", "owner_username", "created_at"]


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = [
            "id",
            "name",
            "description",
            "duration_minutes",
            "price",
            "is_active",
        ]
        read_only_fields = ["id"]


class MechanicSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mechanic
        fields = [
            "id",
            "full_name",
            "specialization",
            "phone",
            "is_active",
        ]
        read_only_fields = ["id"]


class AppointmentSerializer(serializers.ModelSerializer):
    client_username = serializers.CharField(source="client.username", read_only=True)
    car_plate = serializers.CharField(source="car.license_plate", read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)
    mechanic_name = serializers.CharField(
        source="mechanic.full_name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Appointment
        fields = [
            "id",
            "client",
            "client_username",
            "car",
            "car_plate",
            "service",
            "service_name",
            "mechanic",
            "mechanic_name",
            "scheduled_at",
            "end_at",
            "status",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "client",
            "client_username",
            "end_at",
            "status",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs: dict) -> dict:
        request = self.context.get("request")
        car = attrs.get("car", getattr(self.instance, "car", None))
        service = attrs.get("service", getattr(self.instance, "service", None))

        if request and car is not None:
            role = UserProfile.Role.CLIENT
            if hasattr(request.user, "profile"):
                role = request.user.profile.role
            elif request.user.is_superuser:
                role = UserProfile.Role.ADMIN
            if role == UserProfile.Role.CLIENT and car.owner_id != request.user.id:
                raise serializers.ValidationError({"car": "Можно выбрать только свой автомобиль."})

        if service is not None and not service.is_active:
            raise serializers.ValidationError({"service": "Эта услуга сейчас неактивна."})

        return attrs


class AppointmentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Appointment.Status.choices)
    mechanic = serializers.PrimaryKeyRelatedField(
        queryset=Mechanic.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )


class ActionLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(
        source="actor.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = ActionLog
        fields = [
            "id",
            "actor",
            "actor_username",
            "action",
            "target_model",
            "target_id",
            "appointment",
            "details",
            "created_at",
        ]
        read_only_fields = fields