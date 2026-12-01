from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from equipment.models import Asset, Condition, EquipmentLog, Room

from .models import LabVisit

User = get_user_model()


class VisitBehaviorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="labuser",
            email="labuser@cit.edu",
            password="SecurePass123!",
        )
        self.client.force_login(self.user)
        self.room = Room.objects.create(
            name="Computer Lab 1",
            building="NGE",
        )

    def test_check_in_and_visit_history_templates_resolve(self):
        response = self.client.get(reverse("access_logging:check_in"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "access_logging/check_in.html")

        response = self.client.get(reverse("access_logging:my_visits"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "access_logging/my_visits.html")

    def test_check_in_creates_a_single_active_visit(self):
        response = self.client.post(
            reverse("access_logging:check_in"),
            {"room": self.room.pk, "purpose": LabVisit.Purpose.CLASS},
        )

        self.assertRedirects(response, reverse("access_logging:my_visits"))
        self.assertEqual(
            LabVisit.objects.filter(
                user=self.user, status=LabVisit.Status.ACTIVE
            ).count(),
            1,
        )

        response = self.client.post(
            reverse("access_logging:check_in"),
            {"room": self.room.pk, "purpose": LabVisit.Purpose.RESEARCH},
        )
        self.assertRedirects(response, reverse("access_logging:my_visits"))
        self.assertEqual(
            LabVisit.objects.filter(
                user=self.user, status=LabVisit.Status.ACTIVE
            ).count(),
            1,
        )

    def test_students_cannot_view_staff_active_visits(self):
        response = self.client.get(reverse("access_logging:active"))

        self.assertEqual(response.status_code, 403)

    def test_staff_active_visit_template_and_ajax_partial_resolve(self):
        self.user.role = User.Role.INSTRUCTOR
        self.user.save(update_fields=["role"])

        response = self.client.get(reverse("access_logging:active"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "access_logging/active_visits.html")

        response = self.client.get(
            reverse("access_logging:active"),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("html", response.json())

    def test_check_out_completes_the_active_visit(self):
        visit = LabVisit.objects.create(
            user=self.user,
            lab_location="Computer Lab 1",
            purpose=LabVisit.Purpose.CLASS,
        )

        response = self.client.post(
            reverse("access_logging:check_out", kwargs={"pk": visit.pk}),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        visit.refresh_from_db()
        self.assertEqual(visit.status, LabVisit.Status.COMPLETED)
        self.assertIsNotNone(visit.check_out_time)

    def test_checkout_blocked_with_unreturned_item(self):
        visit = LabVisit.objects.create(
            user=self.user,
            lab_location="Computer Lab 1",
            purpose=LabVisit.Purpose.CLASS,
            room=self.room,
        )
        asset = Asset.objects.create(
            asset_code="NGE-001",
            name="Multimeter",
            room=self.room,
            availability_status=Asset.Availability.BORROWED,
        )
        EquipmentLog.objects.create(
            visit=visit,
            asset=asset,
            pre_condition=Condition.GOOD,
        )

        response = self.client.post(
            reverse("access_logging:check_out", kwargs={"pk": visit.pk}),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 409)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertIn("borrowed item", data["error"])
        visit.refresh_from_db()
        self.assertEqual(visit.status, LabVisit.Status.ACTIVE)
        self.assertIsNone(visit.check_out_time)

    def test_instructor_room_monitor_shows_only_active_occupants_not_historical_visits(self):
        instructor = User.objects.create_user(
            username="instructor_monitor@cit.edu",
            email="instructor_monitor@cit.edu",
            password="SecurePass123!",
            role=User.Role.INSTRUCTOR,
        )
        other_room = Room.objects.create(name="Electronics Lab", building="GLE")
        active_student = User.objects.create_user(
            username="active_student@cit.edu",
            email="active_student@cit.edu",
            password="SecurePass123!",
            first_name="Active",
            last_name="Student",
            institutional_id="STU-1001",
            role=User.Role.STUDENT,
        )
        past_student = User.objects.create_user(
            username="past_student@cit.edu",
            email="past_student@cit.edu",
            password="SecurePass123!",
            first_name="Past",
            last_name="Visitor",
            institutional_id="STU-2002",
            role=User.Role.STUDENT,
        )
        other_student = User.objects.create_user(
            username="other_room_student@cit.edu",
            email="other_room_student@cit.edu",
            password="SecurePass123!",
            first_name="Other",
            last_name="RoomUser",
            institutional_id="STU-3003",
            role=User.Role.STUDENT,
        )
        LabVisit.objects.create(
            user=active_student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
            status=LabVisit.Status.ACTIVE,
        )
        past_visit = LabVisit.objects.create(
            user=past_student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
            status=LabVisit.Status.ACTIVE,
        )
        past_visit.check_out()
        LabVisit.objects.create(
            user=other_student,
            lab_location=other_room.name,
            room=other_room,
            purpose=LabVisit.Purpose.CLASS,
            status=LabVisit.Status.ACTIVE,
        )

        self.client.force_login(instructor)
        response = self.client.get(reverse("access_logging:active"), {"room": self.room.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Active Student")
        self.assertContains(response, "STU-1001")
        self.assertNotContains(response, "Past Visitor")
        self.assertNotContains(response, "STU-2002")
        self.assertNotContains(response, "Other RoomUser")
        self.assertNotContains(response, "STU-3003")

    def test_instructor_room_monitor_shows_active_borrowed_equipment_for_room(self):
        instructor = User.objects.create_user(
            username="instructor_loans@cit.edu",
            email="instructor_loans@cit.edu",
            password="SecurePass123!",
            role=User.Role.INSTRUCTOR,
        )
        other_room = Room.objects.create(name="Electronics Lab", building="GLE")
        student = User.objects.create_user(
            username="borrower_student@cit.edu",
            email="borrower_student@cit.edu",
            password="SecurePass123!",
            first_name="Borrower",
            last_name="One",
            institutional_id="STU-4004",
            role=User.Role.STUDENT,
        )
        visit_here = LabVisit.objects.create(
            user=student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
        )
        active_asset = Asset.objects.create(
            asset_code="NGE-010",
            name="Digital Oscilloscope",
            room=self.room,
            availability_status=Asset.Availability.BORROWED,
        )
        active_log = EquipmentLog.objects.create(
            visit=visit_here,
            asset=active_asset,
            pre_condition=Condition.GOOD,
        )
        returned_asset = Asset.objects.create(
            asset_code="NGE-011",
            name="Already Returned Meter",
            room=self.room,
            availability_status=Asset.Availability.AVAILABLE,
        )
        returned_log = EquipmentLog.objects.create(
            visit=visit_here,
            asset=returned_asset,
            pre_condition=Condition.GOOD,
        )
        from django.utils import timezone
        returned_log.returned_at = timezone.now()
        returned_log.post_condition = Condition.GOOD
        returned_log.save(update_fields=["returned_at", "post_condition"])

        visit_elsewhere = LabVisit.objects.create(
            user=self.user,
            lab_location=other_room.name,
            room=other_room,
            purpose=LabVisit.Purpose.CLASS,
        )
        other_asset = Asset.objects.create(
            asset_code="GLE-001",
            name="Other Lab Kit",
            room=other_room,
            availability_status=Asset.Availability.BORROWED,
        )
        EquipmentLog.objects.create(
            visit=visit_elsewhere,
            asset=other_asset,
            pre_condition=Condition.GOOD,
        )

        self.client.force_login(instructor)
        response = self.client.get(reverse("access_logging:active"), {"room": self.room.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Digital Oscilloscope")
        self.assertContains(response, "NGE-010")
        self.assertContains(
            response,
            reverse("equipment:instructor_return", kwargs={"pk": active_log.pk}),
        )
        self.assertContains(response, "Mark as Returned")
        self.assertNotContains(response, "Already Returned Meter")
        self.assertNotContains(response, "Other Lab Kit")
