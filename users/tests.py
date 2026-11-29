import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from labtrace.email_backends import BrevoHTTPSEmailBackend

User = get_user_model()


class PasswordResetRoutingTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_login_page_links_to_reset_form(self):
        response = self.client.get("/accounts/login/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/users/password-reset/"')

    def test_reset_form_is_available_without_authentication(self):
        response = self.client.get("/users/password-reset/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reset your password")


class UserManagementRoutingTests(SimpleTestCase):
    def test_management_urls_are_registered(self):
        self.assertEqual(reverse("users:manage_list"), "/users/manage/")
        self.assertEqual(
            reverse("users:manage_role", kwargs={"pk": 12}),
            "/users/manage/12/role/",
        )
        self.assertEqual(
            reverse("users:manage_toggle", kwargs={"pk": 12}),
            "/users/manage/12/toggle-active/",
        )


class ProfileBehaviorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="labuser",
            email="labuser@cit.edu",
            password="SecurePass123!",
        )
        self.client.force_login(self.user)

    def test_profile_and_edit_templates_resolve(self):
        response = self.client.get(reverse("users:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/profile.html")

        response = self.client.get(reverse("users:profile_edit"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/profile_edit.html")
        self.assertContains(response, "Institution / Department")
        self.assertContains(response, "institutional department or affiliation")
        self.assertContains(
            response,
            'placeholder="e.g., Engineering or Student Affairs"',
        )
        self.assertContains(response, "Institutional ID")
        self.assertContains(
            response,
            "Enter your student or employee institutional ID.",
        )

    def test_profile_shows_fallback_for_missing_institutional_detail(self):
        response = self.client.get(reverse("users:profile"))

        self.assertContains(response, "Institution / Department")
        self.assertContains(response, "Not provided")
        self.assertContains(response, "Institutional ID")
        self.assertContains(response, "—")

    def test_profile_update_changes_only_the_signed_in_user(self):
        response = self.client.post(
            reverse("users:profile_edit"),
            {
                "first_name": "Lab",
                "last_name": "Member",
                "email": "newaddress@cit.edu",
                "contact_number": "555-0100",
                "department": "  Chemistry  ",
                "institutional_id": "  STU-12345  ",
            },
        )

        self.assertRedirects(response, reverse("users:profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Lab")
        self.assertEqual(self.user.email, "newaddress@cit.edu")
        self.assertEqual(self.user.username, "newaddress@cit.edu")
        self.assertEqual(self.user.department, "Chemistry")
        self.assertEqual(self.user.institutional_id, "STU-12345")

        profile_response = self.client.get(reverse("users:profile"))
        self.assertContains(profile_response, "Institution / Department")
        self.assertContains(profile_response, "Chemistry")
        self.assertContains(profile_response, "Institutional ID")
        self.assertContains(profile_response, "STU-12345")

    def test_password_change_template_and_route_resolve(self):
        response = self.client.get(reverse("users:password_change"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/password_change.html")

        response = self.client.post(
            reverse("users:password_change"),
            {
                "old_password": "SecurePass123!",
                "new_password1": "A-different-password-234!",
                "new_password2": "A-different-password-234!",
            },
        )

        self.assertRedirects(response, reverse("users:profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("A-different-password-234!"))

    def test_duplicate_non_blank_institutional_id_rejected_and_blank_allowed(self):
        # Multiple users with blank institutional_id are allowed.
        second = User.objects.create_user(
            username="second@cit.edu",
            email="second@cit.edu",
            password="SecurePass123!",
            institutional_id="",
        )
        third = User.objects.create_user(
            username="third@cit.edu",
            email="third@cit.edu",
            password="SecurePass123!",
            institutional_id="",
        )
        self.assertEqual(second.institutional_id, "")
        self.assertEqual(third.institutional_id, "")

        # Assign a non-blank ID to self.user.
        self.user.institutional_id = "STU-99999"
        self.user.save(update_fields=["institutional_id"])

        # ProfileForm rejects duplicate non-blank institutional_id gracefully.
        self.client.force_login(second)
        resp = self.client.post(
            reverse("users:profile_edit"),
            {
                "first_name": "Second",
                "last_name": "User",
                "email": "second@cit.edu",
                "contact_number": "",
                "department": "CCS",
                "institutional_id": "STU-99999",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFormError(
            resp.context["form"],
            "institutional_id",
            "This institutional ID is already registered to another account.",
        )
        second.refresh_from_db()
        self.assertEqual(second.institutional_id, "")

        # Database-level conditional unique constraint also blocks duplicates.
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                username="dupinst@cit.edu",
                email="dupinst@cit.edu",
                password="SecurePass123!",
                institutional_id="STU-99999",
            )

    def test_password_reset_rate_limits_after_five_attempts(self):
        cache.clear()
        self.client.logout()
        url = reverse("users:password_reset")
        for _ in range(5):
            r = self.client.post(url, {"email": "nobody@cit.edu"})
            self.assertEqual(r.status_code, 302)

        blocked = self.client.post(url, {"email": "nobody@cit.edu"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        self.assertContains(
            blocked,
            "Too many attempts. Please try again in 5 minutes.",
            status_code=429,
        )


class BrevoEmailBackendTests(SimpleTestCase):
    @override_settings(
        BREVO_API_KEY="xkeysib-test-key",
        EMAIL_TIMEOUT=7,
        DEFAULT_FROM_EMAIL="LabTrace <noreply@cit.edu>",
    )
    @patch("urllib.request.urlopen")
    def test_brevo_https_email_backend_sends_expected_payload(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 201
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        msg = EmailMultiAlternatives(
            subject="Reset password",
            body="Click the link to reset.",
            from_email="LabTrace <noreply@cit.edu>",
            to=["johnru.bajenting@cit.edu"],
        )
        msg.attach_alternative("<p>Click the link</p>", "text/html")

        sent = BrevoHTTPSEmailBackend().send_messages([msg])

        self.assertEqual(sent, 1)
        mock_urlopen.assert_called_once()
        req, kwargs = mock_urlopen.call_args[0][0], mock_urlopen.call_args[1]
        self.assertEqual(req.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(kwargs["timeout"], 7)
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers["api-key"], "xkeysib-test-key")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["sender"], {"email": "noreply@cit.edu", "name": "LabTrace"})
        self.assertEqual(body["to"], [{"email": "johnru.bajenting@cit.edu"}])
        self.assertEqual(body["subject"], "Reset password")
        self.assertEqual(body["textContent"], "Click the link to reset.")
        self.assertEqual(body["htmlContent"], "<p>Click the link</p>")
