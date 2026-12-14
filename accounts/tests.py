from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse


class AccountTests(TestCase):
    password = "Clover-owl-87!moss"

    def test_register_login_logout(self):
        response = self.client.post(reverse("register"), {
            "username": "owl", "email": "OWl@Example.Test",
            "password1": self.password, "password2": self.password,
        })
        self.assertRedirects(response, reverse("workspace"))
        user = User.objects.get(username="owl")
        self.assertTrue(user.check_password(self.password))
        self.assertEqual(user.email, "owl@example.test")
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertEqual(user.first_name, "")
        self.assertEqual(user.last_name, "")
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.assertRedirects(
            self.client.post(reverse("login"), {"username": "owl", "password": self.password}),
            reverse("workspace"),
        )

    def test_rejects_weak_password_and_duplicate_login(self):
        for username, password in [("owl", "123"), ("taken", self.password)]:
            with self.subTest(username=username):
                User.objects.get_or_create(username="taken")
                response = self.client.post(reverse("register"), {
                    "username": username, "email": "owl@example.test",
                    "password1": password, "password2": password,
                })
                self.assertIn("password2" if username == "owl" else "username", response.context["form"].errors)
                self.assertEqual(User.objects.count(), 1)

    def test_email_and_password_validation(self):
        User.objects.create_user(username="taken", email="OWL@example.test")
        payload = {"username": "new-user", "email": "new@example.test",
                   "password1": self.password, "password2": self.password}
        for fields, error_field in [
            ({"email": "owl@example.test"}, "email"),
            ({"email": "OWL@EXAMPLE.TEST"}, "email"),
            ({"email": "not-an-address"}, "email"),
            ({"email": ""}, "email"),
            ({"password2": self.password + "x"}, "password2"),
        ]:
            with self.subTest(fields=fields):
                response = self.client.post(reverse("register"), {**payload, **fields})
                self.assertIn(error_field, response.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_sqlite_unique_email_keeps_empty_legacy_values(self):
        User.objects.create_user(username="legacy-one")
        User.objects.create_user(username="legacy-two")
        User.objects.create_user(username="taken", email="Owl@example.test")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="different", email="owl@example.test")
        self.assertEqual(User.objects.filter(email="").count(), 2)

    def test_invalid_credentials_leave_client_signed_out(self):
        response = self.client.post(reverse("login"), {"username": "unknown", "password": self.password})
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertNotIn("_auth_user_id", self.client.session)
