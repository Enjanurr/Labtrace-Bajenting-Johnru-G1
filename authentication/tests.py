from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from access_logging.models import LabVisit
from equipment.models import Asset, Condition, EquipmentLog

from .forms import RegistrationForm

User = get_user_model()


class LoginBehaviorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="labuser",
            email="labuser@cit.edu",
            password="SecurePass123!",
        )

    def test_login_template_resolves_and_accepts_email(self):
        response = self.client.get(reverse("authentication:login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/login.html")

        response = self.client.post(
            reverse("authentication:login"),
            {"username": self.user.email, "password": "SecurePass123!"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("dashboard:home"))
        self.assertEqual(
            self.client.session.get("_auth_user_id"), str(self.user.pk)
        )

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("authentication:login"),
            {"username": self.user.username, "password": "SecurePass123!"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_is_blocked_for_active_visit_or_unreturned_equipment(self):
        self.client.force_login(self.user)
        visit = LabVisit.objects.create(
            user=self.user,
            lab_location="Computer Lab 1",
            purpose=LabVisit.Purpose.CLASS,
        )
        asset = Asset.objects.create(asset_code="EQ-TEST", name="Test Meter")
        EquipmentLog.objects.create(
            visit=visit,
            asset=asset,
            pre_condition=Condition.GOOD,
        )
        asset.availability_status = Asset.Availability.BORROWED
        asset.save(update_fields=["availability_status"])

        response = self.client.post(
            reverse("authentication:logout"),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, "Logout blocked")

    def test_login_rate_limits_after_five_failed_attempts_and_resets_on_success(self):
        login_url = reverse("authentication:login")
        for _ in range(5):
            r = self.client.post(
                login_url,
                {"username": self.user.email, "password": "WrongPassword123!"},
            )
            self.assertEqual(r.status_code, 200)

        blocked = self.client.post(
            login_url,
            {"username": self.user.email, "password": "SecurePass123!"},
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        self.assertContains(
            blocked,
            "Too many attempts. Please try again in 5 minutes.",
            status_code=429,
        )
        self.assertFalse(blocked.wsgi_request.user.is_authenticated)

        # After cooldown/clear, a valid login clears the failed-attempt counter.
        cache.clear()
        for _ in range(3):
            self.client.post(
                login_url,
                {"username": self.user.email, "password": "WrongPassword123!"},
            )
        ok = self.client.post(
            login_url,
            {"username": self.user.email, "password": "SecurePass123!"},
        )
        self.assertEqual(ok.status_code, 302)
        self.client.logout()
        for _ in range(5):
            r = self.client.post(
                login_url,
                {"username": self.user.email, "password": "WrongPassword123!"},
            )
            self.assertEqual(r.status_code, 200)


class RegistrationBehaviorTests(TestCase):
    def setUp(self):
        cache.clear()
    def _payload(self, **overrides):
        data = {
            "username": "newuser",
            "first_name": "New",
            "last_name": "User",
            "email": "newuser@cit.edu",
            "role": User.Role.STUDENT,
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
        }
        data.update(overrides)
        return data

    def test_register_page_offers_only_student_and_instructor_roles(self):
        response = self.client.get(reverse("authentication:register"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/register.html")
        form = response.context["form"]
        role_values = [choice[0] for choice in form.fields["role"].choices]
        self.assertEqual(role_values, [User.Role.STUDENT, User.Role.INSTRUCTOR])
        self.assertNotIn(User.Role.ADMIN, role_values)

    def test_register_student_and_home_routing(self):
        response = self.client.post(
            reverse("authentication:register"),
            self._payload(
                username="studentreg",
                email="studentreg@cit.edu",
                role=User.Role.STUDENT,
            ),
        )

        self.assertRedirects(response, reverse("authentication:login"))
        user = User.objects.get(username="studentreg")
        self.assertEqual(user.role, User.Role.STUDENT)

        self.client.force_login(user)
        home_response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(home_response, reverse("dashboard:student"))

    def test_register_instructor_and_home_routing(self):
        response = self.client.post(
            reverse("authentication:register"),
            self._payload(
                username="instructorreg",
                email="instructorreg@cit.edu",
                role=User.Role.INSTRUCTOR,
            ),
        )

        self.assertRedirects(response, reverse("authentication:login"))
        user = User.objects.get(username="instructorreg")
        self.assertEqual(user.role, User.Role.INSTRUCTOR)

        self.client.force_login(user)
        home_response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(home_response, reverse("dashboard:instructor"))

    def test_register_rejects_admin_and_invalid_roles(self):
        for forbidden_role in (User.Role.ADMIN, "INVALID_ROLE"):
            response = self.client.post(
                reverse("authentication:register"),
                self._payload(
                    username=f"bad_{forbidden_role.lower()}",
                    email=f"bad_{forbidden_role.lower()}@cit.edu",
                    role=forbidden_role,
                ),
            )
            self.assertEqual(response.status_code, 200)
            self.assertFormError(
                response.context["form"],
                "role",
                f"Select a valid choice. {forbidden_role} is not one of the available choices.",
            )
            self.assertFalse(
                User.objects.filter(username=f"bad_{forbidden_role.lower()}").exists()
            )

            form = RegistrationForm()
            form.cleaned_data = {"role": forbidden_role}
            with self.assertRaises(ValidationError):
                form.clean_role()

    def test_register_rate_limits_after_five_attempts(self):
        register_url = reverse("authentication:register")
        for idx in range(5):
            r = self.client.post(
                register_url,
                self._payload(
                    username=f"rluser{idx}",
                    email=f"rluser{idx}@cit.edu",
                    password1="short",
                    password2="short",
                ),
            )
            self.assertEqual(r.status_code, 200)

        blocked = self.client.post(
            register_url,
            self._payload(username="rluser6", email="rluser6@cit.edu"),
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        self.assertContains(
            blocked,
            "Too many attempts. Please try again in 5 minutes.",
            status_code=429,
        )


class LandingPageTests(TestCase):
    def test_anonymous_root_renders_landing_page_without_researcher(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "landing.html")
        self.assertContains(response, reverse("authentication:login"))
        self.assertContains(response, reverse("authentication:register"))
        self.assertContains(response, "Student")
        self.assertContains(response, "Instructor")
        self.assertContains(response, "Admin")
        self.assertNotContains(response, "Researcher", html=False)

    def test_authenticated_root_redirects_to_dashboard_home(self):
        user = User.objects.create_user(
            username="landinguser",
            email="landinguser@cit.edu",
            password="SecurePass123!",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("landing"))

        self.assertRedirects(
            response,
            reverse("dashboard:home"),
            fetch_redirect_response=False,
        )
