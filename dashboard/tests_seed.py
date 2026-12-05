from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from access_logging.models import LabVisit
from equipment.models import Asset, EquipmentLog, Room
from incidents.models import Incident

User = get_user_model()


def seed(*extra):
    call_command("seed_demo_data", "--force", *extra, stdout=StringIO())


class SeedCommandTests(TestCase):
    def test_creates_all_roles_and_data(self):
        seed()
        roles = set(User.objects.filter(email__startswith="demo.").values_list("role", flat=True))
        self.assertEqual(roles, {"ADMIN", "INSTRUCTOR", "STUDENT"})
        self.assertEqual(LabVisit.objects.filter(check_out_time__isnull=True).count(), 4)
        self.assertEqual(EquipmentLog.objects.filter(returned_at__isnull=True).count(), 2)
        self.assertEqual(
            set(Incident.objects.values_list("status", flat=True)),
            {"REPORTED", "INVESTIGATION", "RESOLVED", "CLOSED"},
        )

    def test_second_run_does_not_duplicate(self):
        seed()
        before = (User.objects.count(), Room.objects.count(), LabVisit.objects.count(), Incident.objects.count())
        seed()
        self.assertEqual(before, (User.objects.count(), Room.objects.count(), LabVisit.objects.count(), Incident.objects.count()))

    def test_reset_rebuilds_cleanly(self):
        seed()
        seed("--reset")
        self.assertEqual(User.objects.filter(email__startswith="demo.").count(), 7)
        self.assertEqual(Incident.objects.count(), 4)

    def test_creates_active_rooms_and_room_scoped_assets_and_visits(self):
        seed()
        self.assertGreaterEqual(Room.objects.filter(is_active=True).count(), 3)
        self.assertFalse(Asset.objects.filter(asset_code__startswith="DEMO-", room__isnull=True).exists())
        self.assertFalse(LabVisit.objects.filter(room__isnull=True).exists())

    def test_readme_test_accounts_work_end_to_end_on_fresh_db(self):
        seed()
        login_url = reverse("authentication:login")
        room = Room.objects.filter(name="Computer Lab 1", is_active=True).first()
        self.assertIsNotNone(room)

        # Student logs in, checks in to a seeded room, and sees room-scoped equipment
        self.assertTrue(self.client.login(username="janurr@cit.edu", password="jab12345678"))
        checkin_resp = self.client.post(
            reverse("access_logging:check_in"),
            {"room": room.pk, "purpose": LabVisit.Purpose.CLASS},
            follow=True,
        )
        self.assertEqual(checkin_resp.status_code, 200)
        inv_resp = self.client.get(reverse("equipment:inventory"))
        self.assertContains(inv_resp, "Projector Epson X06")
        self.assertNotContains(inv_resp, "Oscilloscope Rigol")  # scoped to Electronics Lab

        # Instructor logs in and views unified Room Monitor (active visits + active loans)
        self.client.logout()
        resp = self.client.post(
            login_url, {"username": "dirk@cit.edu", "password": "dirk12345678"}, follow=True
        )
        self.assertEqual(resp.status_code, 200)
        monitor_resp = self.client.get(reverse("access_logging:active"))
        self.assertEqual(monitor_resp.status_code, 200)
        self.assertContains(monitor_resp, "Laptop Dell 5420")

        # Admin logs in and opens central dashboard and audit trail
        self.client.logout()
        self.assertTrue(self.client.login(username="super@cit.edu", password="super12345678"))
        self.assertEqual(self.client.get(reverse("dashboard:central")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:audit")).status_code, 200)
