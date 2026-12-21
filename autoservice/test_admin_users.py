from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from autoservice.models import UserProfile

User = get_user_model()

class AdminUserListTests(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(username="admin_test", password="password123")
        UserProfile.objects.update_or_create(user=self.admin_user, defaults={"role": UserProfile.Role.ADMIN})
        
        self.staff_user = User.objects.create_user(username="staff_test", password="password123")
        UserProfile.objects.update_or_create(user=self.staff_user, defaults={"role": UserProfile.Role.STAFF})
        
        self.client_user = User.objects.create_user(username="client_test", password="password123")
        UserProfile.objects.update_or_create(user=self.client_user, defaults={"role": UserProfile.Role.CLIENT})
        
        self.url = reverse("user-list")

    def test_admin_can_list_users(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(len(response.data) >= 3)

    def test_staff_cannot_list_users(self):
        self.client.force_authenticate(user=self.staff_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_client_cannot_list_users(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_cannot_list_users(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
