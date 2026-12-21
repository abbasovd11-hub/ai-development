from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import (
    ActionLogViewSet,
    AppointmentViewSet,
    CarViewSet,
    MeProfileView,
    MechanicViewSet,
    RegisterView,
    ServiceViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("cars", CarViewSet, basename="car")
router.register("services", ServiceViewSet, basename="service")
router.register("mechanics", MechanicViewSet, basename="mechanic")
router.register("appointments", AppointmentViewSet, basename="appointment")
router.register("logs", ActionLogViewSet, basename="actionlog")
router.register("users", UserViewSet, basename="user")

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("me/", MeProfileView.as_view(), name="me-profile"),
    path("", include(router.urls)),
]
