from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from access_logging.models import LabVisit
from incidents.models import Incident, IncidentStatusHistory

from .forms import AssetForm, BorrowForm, ReturnForm, RoomForm
from .models import (
    Asset,
    CONDITION_CHOICES,
    Condition,
    EquipmentLog,
    Room,
)
from .room_scope import borrow_scope

User = get_user_model()


class EquipmentBehaviorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="labuser",
            email="labuser@cit.edu",
            password="SecurePass123!",
        )
        self.client.force_login(self.user)
        self.room = Room.objects.create(
            name="Computer Lab 1",
            code_prefix="CL1",
        )
        self.visit = LabVisit.objects.create(
            user=self.user,
            lab_location="Computer Lab 1",
            purpose=LabVisit.Purpose.CLASS,
            room=self.room,
        )
        self.asset = Asset.objects.create(
            asset_code="CL1-001",
            name="Microscope",
            room=self.room,
        )

    def test_inventory_and_borrow_templates_resolve(self):
        response = self.client.get(reverse("equipment:inventory"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/inventory.html")

        response = self.client.get(reverse("equipment:borrow"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/borrow.html")

    def test_history_return_and_staff_asset_templates_resolve(self):
        log = EquipmentLog.objects.create(
            visit=self.visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
        )
        self.asset.availability_status = Asset.Availability.BORROWED
        self.asset.save(update_fields=["availability_status"])

        response = self.client.get(reverse("equipment:mine"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/my_equipment.html")

        response = self.client.get(
            reverse("equipment:return", kwargs={"pk": log.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/return.html")

        self.user.role = User.Role.ADMIN
        self.user.save(update_fields=["role"])
        response = self.client.get(reverse("equipment:asset_new"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/asset_form.html")

    def test_borrow_and_return_update_equipment_availability(self):
        response = self.client.post(
            reverse("equipment:borrow"),
            {"asset": self.asset.pk, "pre_condition": Condition.GOOD},
        )

        self.assertRedirects(response, reverse("equipment:mine"))
        log = EquipmentLog.objects.get(asset=self.asset)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.availability_status, Asset.Availability.BORROWED)
        self.assertIsNone(log.returned_at)

        response = self.client.post(
            reverse("equipment:return", kwargs={"pk": log.pk}),
            {"post_condition": Condition.GOOD},
        )

        self.assertRedirects(response, reverse("equipment:mine"))
        log.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertIsNotNone(log.returned_at)
        self.assertEqual(self.asset.availability_status, Asset.Availability.AVAILABLE)

    def test_borrowing_requires_an_active_visit(self):
        self.visit.status = LabVisit.Status.COMPLETED
        self.visit.save(update_fields=["status"])

        response = self.client.get(reverse("equipment:borrow"))

        self.assertRedirects(response, reverse("access_logging:check_in"))
        self.assertFalse(EquipmentLog.objects.exists())

    def test_defective_asset_is_blocked_and_return_defect_updates_status(self):
        for status in (
            Asset.Availability.MAINTENANCE,
            Asset.Availability.MISSING,
        ):
            self.asset.availability_status = status
            self.asset.save(update_fields=["availability_status"])
            response = self.client.post(
                reverse("equipment:borrow"),
                {"asset": self.asset.pk, "pre_condition": Condition.GOOD},
            )
            self.assertEqual(response.status_code, 200)
            self.assertFalse(EquipmentLog.objects.filter(asset=self.asset).exists())

        self.asset.availability_status = Asset.Availability.BORROWED
        self.asset.save(update_fields=["availability_status"])
        log = EquipmentLog.objects.create(
            visit=self.visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
        )
        response = self.client.post(
            reverse("equipment:return", kwargs={"pk": log.pk}),
            {"post_condition": Condition.DAMAGED},
        )
        self.asset.refresh_from_db()
        self.assertEqual(
            self.asset.availability_status,
            Asset.Availability.MAINTENANCE,
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("incidents:new"), response["Location"])

    def test_borrow_and_return_forms_use_the_shared_condition_choices(self):
        borrow_form = BorrowForm()
        return_form = ReturnForm()
        expected = [choice[0] for choice in CONDITION_CHOICES]
        self.assertEqual(
            [choice[0] for choice in borrow_form.fields["pre_condition"].choices
             if choice[0]],
            expected,
        )
        self.assertEqual(
            [choice[0] for choice in return_form.fields["post_condition"].choices
             if choice[0]],
            expected,
        )

    def test_inventory_is_limited_to_active_visit_room(self):
        other_room = Room.objects.create(name="Electronics Lab", code_prefix="EL")
        other_asset = Asset.objects.create(
            asset_code="EL-001",
            name="Oscilloscope",
            room=other_room,
        )

        response = self.client.get(
            reverse("equipment:inventory"),
            {"room": str(other_room.pk)},
        )

        self.assertContains(response, self.asset.name)
        self.assertNotContains(response, other_asset.name)
        self.assertEqual(response.context["scope"].room, self.room)

    def test_borrow_rejects_asset_from_another_room(self):
        other_room = Room.objects.create(name="Electronics Lab", code_prefix="EL")
        other_asset = Asset.objects.create(
            asset_code="EL-001",
            name="Oscilloscope",
            room=other_room,
        )

        response = self.client.post(
            reverse("equipment:borrow"),
            {"asset": other_asset.pk, "pre_condition": Condition.GOOD},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(EquipmentLog.objects.filter(asset=other_asset).exists())
        other_asset.refresh_from_db()
        self.assertEqual(
            other_asset.availability_status,
            Asset.Availability.AVAILABLE,
        )

    def test_student_and_instructor_inventory_hide_room_filter_and_keep_status_filter(self):
        other_room = Room.objects.create(name="Electronics Lab", code_prefix="EL")
        other_asset = Asset.objects.create(
            asset_code="EL-001",
            name="Oscilloscope",
            room=other_room,
        )
        maintenance_asset = Asset.objects.create(
            asset_code="CL1-002",
            name="Broken Microscope",
            room=self.room,
            availability_status=Asset.Availability.MAINTENANCE,
        )

        for role in (User.Role.STUDENT, User.Role.INSTRUCTOR):
            self.user.role = role
            self.user.save(update_fields=["role"])

            response = self.client.get(
                reverse("equipment:inventory"),
                {"room": str(other_room.pk), "status": Asset.Availability.AVAILABLE},
            )

            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["scope"].restricted)
            self.assertContains(response, '<select name="status"')
            self.assertNotContains(response, '<select name="room"')
            self.assertContains(response, self.asset.name)
            self.assertNotContains(response, other_asset.name)
            self.assertNotContains(response, maintenance_asset.name)

    def test_admin_and_superuser_inventory_remain_unrestricted_with_room_filter(self):
        other_room = Room.objects.create(name="Electronics Lab", code_prefix="EL")
        other_asset = Asset.objects.create(
            asset_code="EL-001",
            name="Oscilloscope",
            room=other_room,
        )
        admin_user = User.objects.create_user(
            username="invadmin",
            email="invadmin@cit.edu",
            password="SecurePass123!",
            role=User.Role.ADMIN,
        )
        superuser = User.objects.create_superuser(
            username="invsuper",
            email="invsuper@cit.edu",
            password="SecurePass123!",
        )

        for privileged in (admin_user, superuser):
            self.client.force_login(privileged)
            response = self.client.get(reverse("equipment:inventory"))
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context["scope"].restricted)
            self.assertContains(response, '<select name="status"')
            self.assertContains(response, '<select name="room"')
            self.assertContains(response, self.asset.name)
            self.assertContains(response, other_asset.name)

            filtered = self.client.get(
                reverse("equipment:inventory"),
                {"room": str(other_room.pk)},
            )
            self.assertContains(filtered, other_asset.name)
            self.assertNotContains(filtered, self.asset.name)

    def test_instructor_and_student_cannot_see_or_access_equipment_edit_and_add(self):
        edit_url = reverse("equipment:asset_edit", kwargs={"pk": self.asset.pk})
        new_url = reverse("equipment:asset_new")
        add_room_url = reverse("equipment:room_create")

        for role in (User.Role.STUDENT, User.Role.INSTRUCTOR):
            self.user.role = role
            self.user.save(update_fields=["role"])
            self.client.force_login(self.user)

            inv = self.client.get(reverse("equipment:inventory"))
            self.assertEqual(inv.status_code, 200)
            self.assertNotContains(inv, edit_url)
            self.assertNotContains(inv, new_url)
            self.assertNotContains(inv, add_room_url)

            self.assertEqual(self.client.get(edit_url).status_code, 403)
            self.assertEqual(self.client.get(new_url).status_code, 403)
            post_resp = self.client.post(
                edit_url,
                {
                    "room": self.room.pk,
                    "name": "Tampered Microscope",
                    "availability_status": Asset.Availability.AVAILABLE,
                },
            )
            self.assertEqual(post_resp.status_code, 403)
            self.asset.refresh_from_db()
            self.assertEqual(self.asset.name, "Microscope")

        admin_user = User.objects.create_user(
            username="eqadmin",
            email="eqadmin@cit.edu",
            password="SecurePass123!",
            role=User.Role.ADMIN,
        )
        superuser = User.objects.create_superuser(
            username="eqsuper",
            email="eqsuper@cit.edu",
            password="SecurePass123!",
        )
        for idx, privileged in enumerate((admin_user, superuser), start=1):
            self.client.force_login(privileged)
            inv = self.client.get(reverse("equipment:inventory"))
            self.assertContains(inv, edit_url)
            self.assertContains(inv, new_url)
            self.assertEqual(self.client.get(edit_url).status_code, 200)
            self.assertEqual(self.client.get(new_url).status_code, 200)
            updated_name = f"Updated Microscope {idx}"
            post_resp = self.client.post(
                edit_url,
                {
                    "room": self.room.pk,
                    "name": updated_name,
                    "availability_status": Asset.Availability.AVAILABLE,
                },
            )
            self.assertRedirects(post_resp, reverse("equipment:inventory"))
            self.asset.refresh_from_db()
            self.assertEqual(self.asset.name, updated_name)

    def test_legacy_visit_resolves_room_by_location(self):
        self.visit.room = None
        self.visit.save(update_fields=["room"])

        scope = borrow_scope(self.user)

        self.assertEqual(scope.room, self.room)
        self.assertEqual(scope.visit, self.visit)

    def test_borrowed_asset_cannot_be_borrowed_again(self):
        self.asset.availability_status = Asset.Availability.BORROWED
        self.asset.save(update_fields=["availability_status"])

        response = self.client.post(
            reverse("equipment:borrow"),
            {"asset": self.asset.pk, "pre_condition": Condition.GOOD},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(EquipmentLog.objects.filter(asset=self.asset).exists())
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.availability_status, Asset.Availability.BORROWED)

    def test_equipment_list_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse("equipment:inventory"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("authentication:login"), response["Location"])

    def test_student_cannot_return_other_students_loan(self):
        log = EquipmentLog.objects.create(
            visit=self.visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
        )
        self.asset.availability_status = Asset.Availability.BORROWED
        self.asset.save(update_fields=["availability_status"])

        other_student = User.objects.create_user(
            username="otherstudent",
            email="otherstudent@cit.edu",
            password="SecurePass123!",
            role=User.Role.STUDENT,
        )
        self.client.force_login(other_student)

        return_url = reverse("equipment:return", kwargs={"pk": log.pk})
        self.assertEqual(self.client.get(return_url).status_code, 403)

        post_resp = self.client.post(
            return_url,
            {"post_condition": Condition.GOOD},
        )
        self.assertEqual(post_resp.status_code, 403)
        log.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertIsNone(log.returned_at)
        self.assertEqual(self.asset.availability_status, Asset.Availability.BORROWED)


class RoomAndAssetCodeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="roomadmin",
            email="roomadmin@cit.edu",
            password="SecurePass123!",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.admin)

    def test_room_form_derives_unique_prefix(self):
        form = RoomForm(
            data={
                "name": "Computer Lab 1",
                "code_prefix": "",
                "lab_type": Room.LabType.COMPUTER,
                "building": Room.Building.MAIN,
                "capacity": 30,
                "is_active": True,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        room = form.save()
        self.assertEqual(room.code_prefix, "CL1")

    def test_room_add_view_renders_building_dropdown(self):
        response = self.client.get(reverse("equipment:room_create"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "equipment/room_form.html")
        self.assertContains(response, '<select name="building"')
        for code in Room.Building.values:
            self.assertContains(response, f'value="{code}"')

    def test_cross_building_rooms_allow_duplicate_name_and_prefix(self):
        for building in (Room.Building.NGE, Room.Building.GLE):
            response = self.client.post(
                reverse("equipment:room_create"),
                {
                    "building": building,
                    "name": "Room 201",
                    "code_prefix": "201",
                    "lab_type": Room.LabType.COMPUTER,
                    "capacity": 30,
                    "is_active": True,
                },
            )
            self.assertRedirects(response, reverse("equipment:room_list"))

        self.assertEqual(
            Room.objects.filter(name="Room 201", code_prefix="201").count(),
            2,
        )

    def test_same_building_rejects_duplicate_name_and_prefix(self):
        existing = Room.objects.create(
            building=Room.Building.NGE,
            name="Room 201",
            code_prefix="201",
        )

        dup_name_form = RoomForm(
            data={
                "building": Room.Building.NGE,
                "name": "room 201",
                "code_prefix": "201B",
                "lab_type": Room.LabType.GENERAL,
                "capacity": 25,
                "is_active": True,
            }
        )
        self.assertFalse(dup_name_form.is_valid())
        self.assertIn("name", dup_name_form.errors)

        dup_prefix_form = RoomForm(
            data={
                "building": Room.Building.NGE,
                "name": "Room 202",
                "code_prefix": "201",
                "lab_type": Room.LabType.GENERAL,
                "capacity": 25,
                "is_active": True,
            }
        )
        self.assertFalse(dup_prefix_form.is_valid())
        self.assertIn("code_prefix", dup_prefix_form.errors)

        edit_self_form = RoomForm(
            instance=existing,
            data={
                "building": Room.Building.NGE,
                "name": "Room 201",
                "code_prefix": "201",
                "lab_type": Room.LabType.GENERAL,
                "capacity": 35,
                "is_active": True,
            },
        )
        self.assertTrue(edit_self_form.is_valid(), edit_self_form.errors)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Room.objects.create(
                building=Room.Building.NGE,
                name="Room 201",
                code_prefix="201X",
            )

    def test_asset_codes_are_building_scoped_without_cross_building_collision(self):
        nge_201 = Room.objects.create(
            building=Room.Building.NGE,
            name="Room 201",
            code_prefix="201",
        )
        gle_201 = Room.objects.create(
            building=Room.Building.GLE,
            name="Room 201",
            code_prefix="201",
        )

        nge_form = AssetForm(
            data={
                "room": nge_201.pk,
                "name": "Oscilloscope",
                "availability_status": Asset.Availability.AVAILABLE,
            }
        )
        gle_form = AssetForm(
            data={
                "room": gle_201.pk,
                "name": "Multimeter",
                "availability_status": Asset.Availability.AVAILABLE,
            }
        )
        self.assertTrue(nge_form.is_valid(), nge_form.errors)
        self.assertTrue(gle_form.is_valid(), gle_form.errors)
        nge_asset = nge_form.save()
        gle_asset = gle_form.save()

        self.assertEqual(nge_asset.asset_code, "201-001")
        self.assertEqual(gle_asset.asset_code, "201-001")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Asset.objects.create(
                room=nge_201,
                asset_code="201-001",
                name="Duplicate Scope",
            )

        move_form = AssetForm(
            instance=gle_asset,
            data={
                "room": nge_201.pk,
                "name": "Multimeter",
                "availability_status": Asset.Availability.AVAILABLE,
            },
        )
        self.assertFalse(move_form.is_valid())
        self.assertIn("room", move_form.errors)

    def test_asset_form_generates_sequential_codes_and_filters_by_room(self):
        room = Room.objects.create(
            name="Computer Lab 1",
            code_prefix="CL1",
        )
        other_room = Room.objects.create(
            name="Computer Lab 2",
            code_prefix="CL2",
        )

        first_form = AssetForm(
            data={
                "room": room.pk,
                "name": "Microscope",
                "availability_status": Asset.Availability.AVAILABLE,
            }
        )
        self.assertTrue(first_form.is_valid(), first_form.errors)
        first = first_form.save()

        second_form = AssetForm(
            data={
                "room": room.pk,
                "name": "Projector",
                "availability_status": Asset.Availability.AVAILABLE,
            }
        )
        self.assertTrue(second_form.is_valid(), second_form.errors)
        second = second_form.save()

        other = Asset.objects.create(
            asset_code="CL2-001",
            name="Router",
            room=other_room,
        )

        self.assertEqual(first.asset_code, "CL1-001")
        self.assertEqual(second.asset_code, "CL1-002")
        response = self.client.get(
            reverse("equipment:inventory"),
            {"room": str(room.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Microscope")
        self.assertContains(response, "Projector")
        self.assertNotContains(response, other.name)

    def test_invalid_room_filter_is_safe(self):
        response = self.client.get(
            reverse("equipment:inventory"),
            {"room": "not-a-room"},
        )
        self.assertEqual(response.status_code, 200)

    def test_admin_and_superuser_nav_dropdown_rooms_link_has_svg_icon(self):
        import re

        room_list_url = reverse("equipment:room_list")
        superuser = User.objects.create_superuser(
            username="navsuper",
            email="navsuper@cit.edu",
            password="SecurePass123!",
        )
        pattern = re.compile(
            rf'<a[^>]*href="{re.escape(room_list_url)}"[^>]*>\s*<svg\b[^>]*>.*?</svg>\s*Rooms\s*</a>',
            re.DOTALL,
        )

        for privileged in (self.admin, superuser):
            self.client.force_login(privileged)
            response = self.client.get(reverse("equipment:inventory"))
            self.assertEqual(response.status_code, 200)
            self.assertRegex(response.content.decode(), pattern)

        for role in (User.Role.STUDENT, User.Role.INSTRUCTOR):
            non_admin = User.objects.create_user(
                username=f"nav_{role.lower()}",
                email=f"nav_{role.lower()}@cit.edu",
                password="SecurePass123!",
                role=role,
            )
            self.client.force_login(non_admin)
            response = self.client.get(reverse("equipment:inventory"))
            self.assertNotContains(response, f'href="{room_list_url}"')


class InstructorEquipmentReturnTests(TestCase):
    def setUp(self):
        self.room = Room.objects.create(
            name="Networking Lab",
            building="NGE",
            code_prefix="NL",
        )
        self.student = User.objects.create_user(
            username="student_borrower@cit.edu",
            email="student_borrower@cit.edu",
            password="SecurePass123!",
            first_name="Sam",
            last_name="Student",
            role=User.Role.STUDENT,
        )
        self.instructor = User.objects.create_user(
            username="instructor_closer@cit.edu",
            email="instructor_closer@cit.edu",
            password="SecurePass123!",
            first_name="Ivy",
            last_name="Instructor",
            role=User.Role.INSTRUCTOR,
        )
        self.visit = LabVisit.objects.create(
            user=self.student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
        )
        self.asset = Asset.objects.create(
            asset_code="NL-001",
            name="Protocol Analyzer",
            room=self.room,
            availability_status=Asset.Availability.BORROWED,
        )
        self.log = EquipmentLog.objects.create(
            visit=self.visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
        )

    def test_instructor_can_return_student_borrowed_equipment_and_redirects_to_room(self):
        self.client.force_login(self.instructor)
        url = reverse("equipment:instructor_return", kwargs={"pk": self.log.pk})

        response = self.client.post(
            url,
            {"post_condition": Condition.GOOD, "room": str(self.room.pk)},
            follow=True,
        )

        self.assertRedirects(
            response,
            f"{reverse('access_logging:active')}?room={self.room.pk}",
        )
        self.log.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertIsNotNone(self.log.returned_at)
        self.assertEqual(self.log.post_condition, Condition.GOOD)
        self.assertEqual(self.asset.availability_status, Asset.Availability.AVAILABLE)
        self.assertContains(response, "marked as returned by Ivy Instructor")
        self.assertEqual(Incident.objects.count(), 0)

    def test_instructor_non_good_return_creates_incident_visible_on_incidents_and_updates_equipment(self):
        admin = User.objects.create_user(
            username="admin_viewer@cit.edu",
            email="admin_viewer@cit.edu",
            password="SecurePass123!",
            role=User.Role.ADMIN,
        )
        cases = [
            (
                Condition.DAMAGED,
                Asset.Availability.MAINTENANCE,
                Incident.Category.DAMAGE,
                Incident.Severity.HIGH,
                "Damaged equipment",
            ),
            (
                Condition.MALFUNCTIONING,
                Asset.Availability.MAINTENANCE,
                Incident.Category.MALFUNCTION,
                Incident.Severity.MEDIUM,
                "Malfunctioning equipment",
            ),
            (
                Condition.MISSING,
                Asset.Availability.MISSING,
                Incident.Category.LOSS,
                Incident.Severity.HIGH,
                "Missing equipment",
            ),
        ]

        for idx, (condition, expected_status, expected_cat, expected_sev, title_prefix) in enumerate(cases, start=2):
            asset = Asset.objects.create(
                asset_code=f"NL-{idx:03d}",
                name=f"Device {idx}",
                room=self.room,
                availability_status=Asset.Availability.BORROWED,
            )
            loan = EquipmentLog.objects.create(
                visit=self.visit,
                asset=asset,
                pre_condition=Condition.GOOD,
            )
            self.client.force_login(self.instructor)
            response = self.client.post(
                reverse("equipment:instructor_return", kwargs={"pk": loan.pk}),
                {"post_condition": condition, "room": str(self.room.pk)},
                follow=True,
            )

            self.assertRedirects(
                response,
                f"{reverse('access_logging:active')}?room={self.room.pk}",
            )
            loan.refresh_from_db()
            asset.refresh_from_db()
            self.assertIsNotNone(loan.returned_at)
            self.assertEqual(loan.post_condition, condition)
            self.assertEqual(asset.availability_status, expected_status)

            incident = Incident.objects.get(equipment_log=loan)
            self.assertEqual(incident.reporter, self.instructor)
            self.assertEqual(incident.visit, self.visit)
            self.assertEqual(incident.status, Incident.Status.REPORTED)
            self.assertEqual(incident.category, expected_cat)
            self.assertEqual(incident.severity, expected_sev)
            self.assertTrue(incident.title.startswith(title_prefix))
            self.assertIn(asset.asset_code, incident.title)
            self.assertContains(response, incident.reference)

            history = IncidentStatusHistory.objects.filter(incident=incident)
            self.assertEqual(history.count(), 1)
            self.assertEqual(history.first().to_status, Incident.Status.REPORTED)
            self.assertEqual(history.first().changed_by, self.instructor)

            for staff in (self.instructor, admin):
                self.client.force_login(staff)
                inc_list = self.client.get(reverse("incidents:list"))
                self.assertEqual(inc_list.status_code, 200)
                self.assertContains(inc_list, incident.reference)
                self.assertContains(inc_list, incident.title)

                inc_detail = self.client.get(reverse("incidents:detail", kwargs={"pk": incident.pk}))
                self.assertEqual(inc_detail.status_code, 200)

            self.client.force_login(admin)
            equip_list = self.client.get(
                reverse("equipment:inventory"),
                {"q": asset.asset_code},
            )
            self.assertEqual(equip_list.status_code, 200)
            self.assertContains(equip_list, asset.asset_code)
            self.assertContains(equip_list, asset.get_availability_status_display())

    def test_student_cannot_use_instructor_return_endpoint(self):
        other_student = User.objects.create_user(
            username="other_stu@cit.edu",
            email="other_stu@cit.edu",
            password="SecurePass123!",
            role=User.Role.STUDENT,
        )
        url = reverse("equipment:instructor_return", kwargs={"pk": self.log.pk})

        for actor in (self.student, other_student):
            self.client.force_login(actor)
            response = self.client.post(
                url,
                {"post_condition": Condition.GOOD, "room": str(self.room.pk)},
            )
            self.assertEqual(response.status_code, 403)
            self.log.refresh_from_db()
            self.asset.refresh_from_db()
            self.assertIsNone(self.log.returned_at)
            self.assertEqual(self.asset.availability_status, Asset.Availability.BORROWED)


class EquipmentDeleteTests(TestCase):
    def setUp(self):
        self.room = Room.objects.create(
            name="Instrumentation Lab",
            building="NGE",
            code_prefix="IL",
        )
        self.admin = User.objects.create_user(
            username="del_admin@cit.edu",
            email="del_admin@cit.edu",
            password="SecurePass123!",
            role=User.Role.ADMIN,
        )
        self.instructor = User.objects.create_user(
            username="del_instructor@cit.edu",
            email="del_instructor@cit.edu",
            password="SecurePass123!",
            role=User.Role.INSTRUCTOR,
        )
        self.student = User.objects.create_user(
            username="del_student@cit.edu",
            email="del_student@cit.edu",
            password="SecurePass123!",
            role=User.Role.STUDENT,
        )
        self.asset = Asset.objects.create(
            asset_code="IL-001",
            name="Digital Oscilloscope",
            room=self.room,
        )

    def test_admin_can_delete_unused_equipment_via_post(self):
        self.client.force_login(self.admin)
        delete_url = reverse("equipment:asset_delete", kwargs={"pk": self.asset.pk})

        inventory_resp = self.client.get(reverse("equipment:inventory"))
        self.assertEqual(inventory_resp.status_code, 200)
        self.assertContains(inventory_resp, f'href="{delete_url}"')

        edit_resp = self.client.get(
            reverse("equipment:asset_edit", kwargs={"pk": self.asset.pk})
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertContains(edit_resp, f'href="{delete_url}"')

        confirm_resp = self.client.get(delete_url)
        self.assertEqual(confirm_resp.status_code, 200)
        self.assertTemplateUsed(confirm_resp, "equipment/asset_confirm_delete.html")

        post_resp = self.client.post(delete_url, follow=True)
        self.assertRedirects(post_resp, reverse("equipment:inventory"))
        self.assertContains(post_resp, "deleted.")
        self.assertFalse(Asset.objects.filter(pk=self.asset.pk).exists())

    def test_delete_blocked_for_equipment_with_active_borrow(self):
        visit = LabVisit.objects.create(
            user=self.student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
        )
        EquipmentLog.objects.create(
            visit=visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
        )
        self.asset.availability_status = Asset.Availability.BORROWED
        self.asset.save(update_fields=["availability_status"])

        self.client.force_login(self.admin)
        delete_url = reverse("equipment:asset_delete", kwargs={"pk": self.asset.pk})

        resp = self.client.post(delete_url, follow=True)
        self.assertRedirects(resp, reverse("equipment:inventory"))
        self.assertContains(resp, "active borrow")
        self.assertTrue(Asset.objects.filter(pk=self.asset.pk).exists())

    def test_delete_blocked_for_equipment_with_open_incident_or_referenced_logs(self):
        visit = LabVisit.objects.create(
            user=self.student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
        )
        log = EquipmentLog.objects.create(
            visit=visit,
            asset=self.asset,
            pre_condition=Condition.GOOD,
            post_condition=Condition.DAMAGED,
            returned_at=visit.check_in_time,
        )
        incident = Incident.objects.create(
            reporter=self.instructor,
            visit=visit,
            equipment_log=log,
            title="Damaged equipment on return",
            description="Screen cracked.",
            category=Incident.Category.DAMAGE,
            severity=Incident.Severity.HIGH,
            status=Incident.Status.REPORTED,
        )

        self.client.force_login(self.admin)
        delete_url = reverse("equipment:asset_delete", kwargs={"pk": self.asset.pk})

        open_inc_resp = self.client.post(delete_url, follow=True)
        self.assertRedirects(open_inc_resp, reverse("equipment:inventory"))
        self.assertContains(open_inc_resp, "open or unresolved incident")
        self.assertTrue(Asset.objects.filter(pk=self.asset.pk).exists())

        incident.status = Incident.Status.CLOSED
        incident.save(update_fields=["status"])

        history_resp = self.client.post(delete_url, follow=True)
        self.assertRedirects(history_resp, reverse("equipment:inventory"))
        self.assertContains(history_resp, "existing borrow records")
        self.assertTrue(Asset.objects.filter(pk=self.asset.pk).exists())

    def test_student_and_instructor_cannot_see_or_access_equipment_delete(self):
        delete_url = reverse("equipment:asset_delete", kwargs={"pk": self.asset.pk})
        visit = LabVisit.objects.create(
            user=self.student,
            lab_location=self.room.name,
            room=self.room,
            purpose=LabVisit.Purpose.CLASS,
        )
        LabVisit.objects.filter(pk=visit.pk).update(status=LabVisit.Status.ACTIVE)

        for actor in (self.student, self.instructor):
            if actor == self.instructor:
                LabVisit.objects.create(
                    user=self.instructor,
                    lab_location=self.room.name,
                    room=self.room,
                    purpose=LabVisit.Purpose.CLASS,
                )
            self.client.force_login(actor)
            inv_resp = self.client.get(reverse("equipment:inventory"))
            self.assertEqual(inv_resp.status_code, 200)
            self.assertNotContains(inv_resp, delete_url)

            get_resp = self.client.get(delete_url)
            self.assertEqual(get_resp.status_code, 403)

            post_resp = self.client.post(delete_url)
            self.assertEqual(post_resp.status_code, 403)
            self.assertTrue(Asset.objects.filter(pk=self.asset.pk).exists())

    def test_rooms_have_no_delete_button_or_route(self):
        self.client.force_login(self.admin)

        room_list_resp = self.client.get(reverse("equipment:room_list"))
        self.assertEqual(room_list_resp.status_code, 200)
        self.assertNotContains(room_list_resp, "Delete")

        room_edit_resp = self.client.get(
            reverse("equipment:room_edit", kwargs={"pk": self.room.pk})
        )
        self.assertEqual(room_edit_resp.status_code, 200)
        self.assertNotContains(room_edit_resp, "Delete")

        with self.assertRaises(NoReverseMatch):
            reverse("equipment:room_delete", kwargs={"pk": self.room.pk})
