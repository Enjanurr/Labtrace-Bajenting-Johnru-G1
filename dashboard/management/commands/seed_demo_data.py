from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from access_logging.models import LabVisit
from dashboard.choices import pick
from equipment.models import Asset, EquipmentLog, Room
from incidents.models import Incident
from incidents.services import change_status, open_incident

User = get_user_model()

DOMAIN = "cit.edu"
ASSET_PREFIX = "DEMO-"

ROOMS = [
    ("Computer Lab 1", Room.Building.NGE, "CL1", Room.LabType.COMPUTER, 40),
    ("Computer Lab 2", Room.Building.NGE, "CL2", Room.LabType.COMPUTER, 40),
    ("Electronics Lab", Room.Building.GLE, "EL1", Room.LabType.ELECTRONICS, 30),
]

USERS = [  # (local part, role, first, last, department)
    ("demo.admin", "ADMIN", "Alex", "Admin", "Administration"),
    ("demo.instructor", "INSTRUCTOR", "Ines", "Villanueva", "CCS"),
    ("demo.instructor2", "INSTRUCTOR", "Rafael", "Mendoza", "CCS"),
    ("demo.student1", "STUDENT", "Sofia", "Santos", "CCS"),
    ("demo.student2", "STUDENT", "Miguel", "Reyes", "CCS"),
    ("demo.student3", "STUDENT", "Ana", "Cruz", "CCS"),
    ("demo.student4", "STUDENT", "Luis", "Garcia", "CCS"),
]

# Test accounts documented in README.md for evaluator/local login
README_TEST_USERS = [  # (email, password, role, first, last, department, institutional_id, is_superuser)
    ("super@cit.edu", "super12345678", "ADMIN", "Super", "Admin", "Administration", "ADM-0001", True),
    ("dirk@cit.edu", "dirk12345678", "INSTRUCTOR", "Dirk", "Instructor", "CCS", "INS-0001", False),
    ("janurr@cit.edu", "jab12345678", "STUDENT", "Johnru", "Bajenting", "CCS", "STU-0001", False),
]

ASSETS = [  # (name, room_index)
    ("Laptop Dell 5420", 0),
    ("Projector Epson X06", 0),
    ("Arduino Starter Kit", 1),
    ("Oscilloscope Rigol", 2),
    ("Raspberry Pi 4", 1),
    ("Network Switch 24-port", 2),
    ("Webcam Logitech C920", 0),
    ("Soldering Station", 1),
    ("Multimeter Fluke", 0),
    ("HDMI Cable Set", 1),
]


def demo_emails():
    return [f"{u[0]}@{DOMAIN}" for u in USERS]


class Command(BaseCommand):
    help = "Create test accounts, active rooms, demo users, assets, visits, loans and incidents."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Delete existing demo operational data first, then re-create it.")
        parser.add_argument("--password", default="Demo12345!",
                            help="Password for demo.* accounts.")
        parser.add_argument("--force", action="store_true",
                            help="Allow running when DEBUG is off.")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("Refusing to run with DEBUG off. Use --force if you really mean it.")

        with transaction.atomic():
            if opts["reset"]:
                self.wipe()
            users = self.ensure_users(opts["password"])
            rooms = self.ensure_rooms()
            if Asset.objects.filter(asset_code__startswith=ASSET_PREFIX).exists():
                self.stdout.write(self.style.WARNING(
                    "Demo operational data already exists. Use --reset to rebuild it."))
            else:
                self.build_operational_data(users, rooms)

        self.report(opts["password"])

    # ---- cleanup -------------------------------------------------------
    def wipe(self):
        demo_users = User.objects.filter(email__in=demo_emails())
        Incident.objects.filter(reporter__in=demo_users).delete()       # cascades history
        EquipmentLog.objects.filter(asset__asset_code__startswith=ASSET_PREFIX).delete()
        LabVisit.objects.filter(user__in=demo_users).delete()
        Asset.objects.filter(asset_code__startswith=ASSET_PREFIX).delete()
        demo_users.delete()

    # ---- users & rooms -------------------------------------------------
    def ensure_users(self, password):
        for email, test_pw, role, first, last, dept, inst_id, is_super in README_TEST_USERS:
            if User.objects.filter(email=email).exists():
                continue
            safe_id = "" if User.objects.filter(institutional_id=inst_id).exists() else inst_id
            User.objects.create_user(
                username=email,
                email=email,
                password=test_pw,
                role=role,
                first_name=first,
                last_name=last,
                department=dept,
                institutional_id=safe_id,
                is_staff=is_super,
                is_superuser=is_super,
            )

        users = {}
        for i, (local, role, first, last, dept) in enumerate(USERS, start=1):
            email = f"{local}@{DOMAIN}"
            user = User.objects.filter(email=email).first()
            if not user:
                inst_id = f"DEMO-{i:04d}"
                safe_id = "" if User.objects.filter(institutional_id=inst_id).exists() else inst_id
                user = User.objects.create_user(
                    username=email, email=email, password=password, role=role,
                    first_name=first, last_name=last, department=dept,
                    institutional_id=safe_id,
                )
            users[local] = user
        return users

    def ensure_rooms(self):
        rooms = []
        for name, building, code_prefix, lab_type, capacity in ROOMS:
            room = (
                Room.objects.filter(building=building, name=name).first()
                or Room.objects.filter(name=name).first()
            )
            if room:
                if not room.is_active:
                    room.is_active = True
                    room.save(update_fields=["is_active"])
            else:
                prefix = code_prefix
                suffix = 1
                while Room.objects.filter(building=building, code_prefix=prefix).exists():
                    prefix = f"{code_prefix[:6]}{suffix}"
                    suffix += 1
                room = Room.objects.create(
                    name=name,
                    building=building,
                    code_prefix=prefix,
                    lab_type=lab_type,
                    capacity=capacity,
                    is_active=True,
                )
            rooms.append(room)
        return rooms

    # ---- visits / loans / incidents -----------------------------------
    def build_operational_data(self, u, rooms):
        now = timezone.now()
        purposes = [pick(LabVisit, "purpose", k, default=k.title())
                    for k in ("class", "research", "project", "test")]
        closed = pick(LabVisit, "status", "out", "clos", "complet", "done", "end")

        available = pick(Asset, "availability_status", "avail")
        borrowed = pick(Asset, "availability_status", "borrow", "loan", "in use")
        repair = pick(Asset, "availability_status", "repair", "maint", "damag")
        good = pick(EquipmentLog, "pre_condition", "good")
        post_good = pick(EquipmentLog, "post_condition", "good")
        post_damaged = pick(EquipmentLog, "post_condition", "damag", "broken")

        assets = {}
        for i, (name, room_idx) in enumerate(ASSETS, start=1):
            assets[name] = Asset.objects.create(
                name=name,
                asset_code=f"{ASSET_PREFIX}{i:03d}",
                room=rooms[room_idx],
                availability_status=available,
            )

        def visit(user, room, purpose, started, ended=None):
            v = LabVisit.objects.create(
                user=user, room=room, lab_location=room.name, purpose=purpose
            )
            fields = {"check_in_time": started}
            if ended:
                fields.update(check_out_time=ended,
                              duration_minutes=int((ended - started).total_seconds() // 60))
                if closed is not None:
                    fields["status"] = closed
            LabVisit.objects.filter(pk=v.pk).update(**fields)
            v.refresh_from_db()
            return v

        def loan(vis, asset, borrowed_at, returned_at=None, post=None):
            log = EquipmentLog.objects.create(visit=vis, asset=asset, pre_condition=good)
            fields = {"borrowed_at": borrowed_at}
            if returned_at:
                fields.update(returned_at=returned_at, post_condition=post)
            EquipmentLog.objects.filter(pk=log.pk).update(**fields)
            log.refresh_from_db()
            return log

        # History first (closed), so the "one active visit per user" rule is never in the way.
        h1 = visit(u["demo.student1"], rooms[0], purposes[0], now - timedelta(days=3, hours=3), now - timedelta(days=3, hours=1))
        h2 = visit(u["demo.student2"], rooms[1], purposes[2], now - timedelta(days=2, hours=5), now - timedelta(days=2, hours=2))
        h3 = visit(u["demo.student3"], rooms[0], purposes[0], now - timedelta(days=1, hours=4), now - timedelta(days=1, hours=2))
        visit(u["demo.instructor2"], rooms[2], purposes[1], now - timedelta(days=1, hours=8), now - timedelta(days=1, hours=1))
        visit(u["demo.student4"], rooms[1], purposes[3], now - timedelta(hours=30), now - timedelta(hours=28))

        loan(h1, assets["Webcam Logitech C920"], now - timedelta(days=3, hours=3),
             now - timedelta(days=3, hours=1), post_good)
        loan(h2, assets["Soldering Station"], now - timedelta(days=2, hours=5),
             now - timedelta(days=2, hours=2), post_good)
        damaged_log = loan(h3, assets["Multimeter Fluke"], now - timedelta(days=1, hours=4),
                           now - timedelta(days=1, hours=2), post_damaged)
        assets["Multimeter Fluke"].availability_status = repair
        assets["Multimeter Fluke"].save(update_fields=["availability_status"])

        # Active visits: this is what the live dashboard and Room Monitor show.
        a1 = visit(u["demo.student1"], rooms[0], purposes[0], now - timedelta(minutes=95))
        a2 = visit(u["demo.student2"], rooms[0], purposes[2], now - timedelta(minutes=40))
        a3 = visit(u["demo.student3"], rooms[1], purposes[0], now - timedelta(minutes=20))
        visit(u["demo.instructor2"], rooms[2], purposes[1], now - timedelta(hours=3))

        # Active loans (matched to each borrower's checked-in room).
        laptop_log = loan(a1, assets["Laptop Dell 5420"], now - timedelta(minutes=85))
        loan(a3, assets["Arduino Starter Kit"], now - timedelta(minutes=15))
        for name in ("Laptop Dell 5420", "Arduino Starter Kit"):
            assets[name].availability_status = borrowed
            assets[name].save(update_fields=["availability_status"])

        # Incidents, one per status.
        admin, instructor = u["demo.admin"], u["demo.instructor"]
        S, C, V = Incident.Status, Incident.Category, Incident.Severity

        def incident(reporter, title, text, cat, sev, vis=None, log=None, steps=()):
            inc = Incident.objects.create(reporter=reporter, title=title, description=text,
                                          category=cat, severity=sev, visit=vis, equipment_log=log)
            open_incident(inc, reporter)
            for actor, status, note in steps:
                change_status(inc, actor, status, note)
            return inc

        incident(u["demo.student3"], "Multimeter reads incorrectly after use",
                 "Display shows random values and the probe cable is frayed.",
                 C.DAMAGE, V.HIGH, h3, damaged_log)
        incident(u["demo.student1"], "Laptop screen flickers",
                 "Screen flickers every few minutes on battery power.",
                 C.MALFUNCTION, V.MEDIUM, a1, laptop_log,
                 steps=[(instructor, S.INVESTIGATION, "Checking the display cable.")])
        incident(u["demo.student2"], "Mouse scroll wheel stuck",
                 "Scroll wheel does not turn on workstation 6.",
                 C.MALFUNCTION, V.LOW, a2,
                 steps=[(instructor, S.INVESTIGATION, ""),
                        (admin, S.RESOLVED, "Replaced the mouse with a spare.")])
        incident(u["demo.instructor2"], "Aircon too loud in Electronics Lab",
                 "Rattling noise from the ceiling unit.",
                 C.OTHER, V.LOW,
                 steps=[(instructor, S.INVESTIGATION, ""),
                        (admin, S.RESOLVED, "Maintenance tightened the unit."),
                        (admin, S.CLOSED, "Confirmed fixed.")])

    def report(self, password):
        self.stdout.write(self.style.SUCCESS("\nDemo data ready.\n"))
        self.stdout.write(f"{'Role':<12} {'Email':<28} Password")
        for email, test_pw, role, *_ in README_TEST_USERS:
            self.stdout.write(f"{role:<12} {email:<28} {test_pw}")
        for local, role, *_ in USERS:
            self.stdout.write(f"{role:<12} {local + '@' + DOMAIN:<28} {password}")
        self.stdout.write(
            f"\nActive rooms: {Room.objects.filter(is_active=True).count()}"
            f" | Active visits: {LabVisit.objects.filter(check_out_time__isnull=True).count()}"
            f" | Active loans: {EquipmentLog.objects.filter(returned_at__isnull=True).count()}"
            f" | Incidents: {Incident.objects.count()}\n")
