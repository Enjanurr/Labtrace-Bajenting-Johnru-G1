# Johnru I. Bajenting CSIT327-G1

# LabTrace

LabTrace is a Django application for laboratory user accounts, room-scoped lab
visit check-ins, equipment loans, incident reporting, and administrative audit
trails. The repository is organized as modular Django apps, with shared project
templates and static assets served via WhiteNoise.

## What is implemented

- **Landing page (`labtrace`)** — public landing page at `/` for guests;
  authenticated users redirect automatically to their dashboard.
- **Authentication (`authentication`)** — custom `AbstractUser` model with
  strictly three roles (`STUDENT`, `INSTRUCTOR`, `ADMIN`), institutional
  `@cit.edu` email validation, unique non-blank `institutional_id`, rate-limited
  login/registration, and logout.
- **User management (`users`)** — text-only profile viewing and editing,
  enhanced password change form (`LabTracePasswordChangeView`), Admin role
  changes and account activation/deactivation, and global
  `RoleBasedAccessMiddleware` (password-reset routes and templates are not
  exposed).
- **Lab visits (`access_logging`)** — room-picker check-in (at most one active
  visit per user), visit history, check-out (blocked while equipment is
  unreturned), and an Instructor/Admin active-visits and occupancy monitor with
  AJAX refresh, room filtering, and active equipment loans panel.
- **Equipment & rooms (`equipment`)** — room-scoped inventory, building/room
  management (Admin-only create/edit; no room delete), borrowing and returning
  with structured condition choices (`GOOD`, `DAMAGED`, `MALFUNCTIONING`,
  `MISSING`), Instructor/Admin room-monitor returns with automatic incident
  creation on non-good returns, Admin-only asset create/edit, and Admin-only
  asset delete with explicit confirmation and dependency guards (`ProtectedError`
  / active borrows / open incidents / loan history).
- **Incidents (`incidents`)** — incident reporting, append-only status
  transition history (`REPORTED` → `INVESTIGATION` → `RESOLVED` → `CLOSED`),
  automatic incident logging service (`incidents/services.py`) for defective
  instructor returns, and staff audit/management views.
- **Dashboards & audit trails (`dashboard`)** — role-specific dashboards
  (`Student`, `Instructor`, `Admin`), Admin-only central operations dashboard,
  filterable audit trail UI and JSON API, and a `seed_demo_data` management
  command.

## Architecture and current file layout

This tree reflects the tracked project files as of 2026-12-01, excluding `.git`,
Python cache directories, `node_modules/`, `staticfiles/`, and generated
contents of `sent_emails/`. `.env` and `db.sqlite3` are local/untracked; do not
commit credentials or local database data.

```text
lab/
├── .env                              # Local settings; not tracked
├── .env.example                      # Template for environment variables
├── .gitignore
├── README.md
├── manage.py                         # Django command entry point
├── db.sqlite3                        # Local artifact; not the configured backend
├── requirements.txt                  # Django, psycopg, python-dotenv, whitenoise, gunicorn
├── package.json                      # Tailwind CSS development dependency
├── package-lock.json
├── tailwind.config.js
├── tailwindcss.exe                   # Local Tailwind executable
├── context/                          # Internal project notes and WBS/context docs
├── docs/                             # Project deliverables (PDF/DOCX)
├── labtrace/                         # Django project configuration
│   ├── __init__.py
│   ├── asgi.py
│   ├── email_backends.py             # Brevo HTTPS API email backend
│   ├── settings.py                   # Apps, PostgreSQL, auth, email, security, WhiteNoise
│   ├── urls.py                       # Root routes and app includes
│   ├── views.py                      # Public landing view
│   └── wsgi.py
├── authentication/                   # Custom user model and authentication
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── forms.py
│   ├── models.py
│   ├── ratelimit.py                  # Auth rate-limiting helpers
│   ├── tests.py
│   ├── urls.py
│   ├── views.py
│   └── migrations/
│       ├── __init__.py
│       ├── 0001_initial.py
│       ├── 0002_alter_user_options_alter_user_email_and_more.py
│       ├── 0003_user_contact_number_user_department.py
│       ├── 0004_user_institutional_id.py
│       ├── 0005_alter_user_role.py
│       └── 0006_user_unique_non_blank_institutional_id.py
├── users/                            # Profiles, role controls, password change, RBAC
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── decorators.py
│   ├── forms.py
│   ├── middleware.py                 # Global login & ROLE_RULES enforcement
│   ├── models.py
│   ├── permissions.py
│   ├── tests.py
│   ├── urls.py
│   ├── views.py
│   └── migrations/
│       └── __init__.py
├── access_logging/                   # Visit check-in/out and room occupancy monitor
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── forms.py
│   ├── models.py
│   ├── room_picker.py                # Active room & building helpers
│   ├── tests.py
│   ├── tests_room_checkin.py
│   ├── urls.py
│   ├── views.py
│   └── migrations/
│       ├── __init__.py
│       ├── 0001_initial.py
│       └── 0002_labvisit_room.py
├── equipment/                        # Rooms, asset inventory, and loan records
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── filters.py
│   ├── forms.py
│   ├── models.py
│   ├── room_scope.py                 # Room-scoped borrow/inventory rules
│   ├── room_views.py
│   ├── tests.py
│   ├── urls.py
│   ├── views.py
│   ├── templatetags/
│   │   ├── __init__.py
│   │   └── severity_tags.py
│   └── migrations/
│       ├── __init__.py
│       ├── 0001_initial.py
│       ├── 0002_remove_equipmentlog_post_condition_img_and_more.py
│       ├── 0003_room_asset_room.py
│       ├── 0004_alter_room_options_alter_asset_asset_code_and_more.py
│       └── 0005_alter_room_lab_type.py
├── incidents/                        # Incident reporting and append-only status lifecycle
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   ├── forms.py
│   ├── models.py
│   ├── services.py                   # Auto-incident creation for defective returns
│   ├── tests.py
│   ├── urls.py
│   ├── views.py
│   └── migrations/
│       ├── __init__.py
│       ├── 0001_initial.py
│       └── 0002_delete_incidentattachment.py
├── dashboard/                        # Role dashboards, central overview, audit trails
│   ├── __init__.py
│   ├── access.py                     # Admin-only @staff_required guard
│   ├── admin.py
│   ├── apps.py
│   ├── audit.py                      # Audit event builder, filters, JSON serializer
│   ├── central.py                    # Central dashboard, audit UI & JSON API views
│   ├── choices.py
│   ├── fieldmap.py
│   ├── models.py
│   ├── selectors.py
│   ├── tests.py
│   ├── tests_performance.py
│   ├── tests_seed.py
│   ├── urls.py
│   ├── views.py
│   ├── management/
│   │   └── commands/
│   │       └── seed_demo_data.py
│   └── migrations/
│       ├── __init__.py
│       └── 0001_audit_indexes.py
├── templates/                        # Shared/project-level Django templates
│   ├── 403.html
│   ├── 404.html
│   ├── 500.html
│   ├── base.html
│   ├── landing.html
│   ├── access_logging/
│   │   ├── _active_rows.html
│   │   ├── active_visits.html
│   │   ├── check_in.html
│   │   └── my_visits.html
│   ├── authentication/
│   │   ├── _field.html
│   │   └── register.html
│   ├── dashboard/
│   │   ├── admin.html
│   │   ├── audit.html
│   │   ├── central.html
│   │   ├── instructor.html
│   │   └── student.html
│   ├── equipment/
│   │   ├── _severity_badge.html
│   │   ├── asset_confirm_delete.html
│   │   ├── asset_form.html
│   │   ├── borrow.html
│   │   ├── equipment_list.html
│   │   ├── inventory.html
│   │   ├── my_equipment.html
│   │   ├── return.html
│   │   ├── room_form.html
│   │   └── room_list.html
│   ├── incidents/
│   │   ├── _status_badge.html
│   │   ├── incident_detail.html
│   │   ├── incident_form.html
│   │   └── incident_list.html
│   ├── registration/
│   │   ├── _field.html
│   │   ├── login.html
│   │   └── register.html
│   └── users/
│       ├── deactivate.html
│       ├── password_change.html
│       ├── profile.html
│       ├── profile_edit.html
│       └── user_list.html
├── static/                           # Static assets
│   ├── css/
│   │   └── tailwind.css
│   ├── img/
│   │   └── favicon.svg
│   └── js/
│       ├── jquery.min.js
│       ├── live_refresh.js
│       └── main.js
└── tailwind/
    └── input.css                     # Tailwind source stylesheet
```

### How the pieces fit together

- `labtrace/settings.py` installs the six project apps (`authentication`,
  `users`, `access_logging`, `equipment`, `incidents`, `dashboard`) and selects
  `authentication.User` as `AUTH_USER_MODEL`. `labtrace/urls.py` mounts the
  public landing page (`/`), admin, account, dashboard, user, visit, equipment,
  and incident routes.
- `authentication.User` extends Django's `AbstractUser` with strictly three
  roles: `STUDENT`, `INSTRUCTOR`, and `ADMIN`. New registrations receive
  `STUDENT`. `@cit.edu` is the configured allowed institutional email domain. The
  profile form syncs username to the saved email; login accepts username or
  email.
- `access_logging.LabVisit` records room-linked visits and enforces at most one
  active visit per user (`one_active_visit_per_user`). `equipment.EquipmentLog`
  links loans to visits and assets (`one_open_log_per_asset`) and records
  structured pre-/post-return conditions (`GOOD`, `DAMAGED`, `MALFUNCTIONING`,
  `MISSING`). An active visit cannot be checked out while it has unreturned
  equipment.
- Borrowing for non-Admin users (`Student` and `Instructor`) is strictly scoped
  to the room of their active visit (`equipment/room_scope.py`).
- Relational history is preserved via `on_delete=models.PROTECT` on visits,
  equipment logs, and incidents. Equipment deletion is restricted to `Admin`
  users via confirmation (`equipment:asset_delete`) and is blocked whenever an
  asset has active borrows, open incidents, or historical loan records.
- The application is text/UI-only with no uploaded media storage (`MEDIA_*` is
  not configured).

## Requirements and local setup

Requirements are listed in `requirements.txt`: `Django>=5.2,<6.0`,
`psycopg[binary]>=3.2,<4.0`, `python-dotenv>=1.0,<2.0`,
`whitenoise>=6.7,<7.0`, and `gunicorn>=22.0,<24.0`. A PostgreSQL server that
accepts SSL connections (`sslmode=require`) is required by `labtrace/settings.py`;
the local `db.sqlite3` file is **not** used.

1. Use Python 3.11 or newer and create/activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   On macOS/Linux, activate with `source .venv/bin/activate`.

2. Install Python requirements:

   ```shell
   python -m pip install -r requirements.txt
   ```

3. Configure environment variables by copying `.env.example` to `.env` and
   filling in your values (keep real secrets out of source control):

   ```dotenv
   SECRET_KEY=replace-with-a-50-plus-char-random-secret-key-for-production
   DEBUG=True
   ALLOWED_HOSTS=127.0.0.1,localhost
   CSRF_TRUSTED_ORIGINS=
   DB_NAME=your_database
   DB_USER=your_database_user
   DB_PASSWORD=your_database_password
   DB_HOST=your_database_host
   DB_PORT=5432
   ```

   Optional email variables (`BREVO_API_KEY` or `EMAIL_HOST` / `EMAIL_PORT` /
   `EMAIL_USE_TLS` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` /
   `DEFAULT_FROM_EMAIL`) are also documented in `.env.example`.

4. Apply migrations, optionally seed demo data, and start the server:

   ```shell
   python manage.py migrate
   python manage.py seed_demo_data   # optional demo rooms, assets, visits, incidents
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/`.

When changing models, create and review migrations with `python manage.py
makemigrations` before applying them. Before relying on a change, run system
checks and the 109-test suite against a configured, reachable test database:

```shell
python manage.py check
python manage.py test --noinput --keepdb
```

## Deployment and static-asset notes

- Static files are served with WhiteNoise (`CompressedStaticFilesStorage`) from
  `STATIC_ROOT` (`staticfiles/`). Local assets (`static/css/tailwind.css`,
  `static/js/jquery.min.js`, `static/js/live_refresh.js`, `static/js/main.js`,
  `static/img/favicon.svg`) live under `static/`; `templates/base.html` currently
  also loads Tailwind CSS and Google Fonts via CDN links.
- After changing Tailwind utility classes locally, run `npm run build:css` to
  update `static/css/tailwind.css` using the bundled Tailwind v3.4.17
  executable.
- Production security settings in `labtrace/settings.py` (`SECURE_SSL_REDIRECT`,
  `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD`,
  `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`) default to enabled when
  `DEBUG=False` and disabled when `DEBUG=True`.
- When `RENDER` or `RENDER_EXTERNAL_HOSTNAME` is present in the environment,
  `labtrace/settings.py` automatically appends the Render hostname and
  `.onrender.com` to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.
- Email backend selection prioritizes explicit `EMAIL_BACKEND`, then
  `BREVO_API_KEY` (`labtrace.email_backends.BrevoHTTPSEmailBackend`), then SMTP
  (`EMAIL_HOST`), falling back to `console` when `DEBUG=False` or `filebased`
  (`sent_emails/`) in development.
