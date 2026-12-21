from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

class AuthTests(APITestCase):
    def setUp(self):
        self.username = "testuser"
        self.password = "testpass123"
        self.user = User.objects.create_user(username=self.username, password=self.password)
        self.login_url = reverse("token_obtain_pair")
        self.refresh_url = reverse("token_refresh")
        self.logout_url = reverse("token_blacklist")

    def test_logout_invalidates_refresh_token(self):
        # 1. Login to get tokens
        login_res = self.client.post(self.login_url, {"username": self.username, "password": self.password})
        refresh_token = login_res.data["refresh"]

        # 2. Logout (blacklist the refresh token)
        logout_res = self.client.post(self.logout_url, {"refresh": refresh_token})
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)

        # 3. Try to use blacklisted token to refresh access token
        refresh_res = self.client.post(self.refresh_url, {"refresh": refresh_token})
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(refresh_res.data["code"], "token_not_valid")

    def test_logout_with_invalid_token_fails(self):
        res = self.client.post(self.logout_url, {"refresh": "invalid-token"})
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_token_fails(self):
        res = self.client.post(self.logout_url, {})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
