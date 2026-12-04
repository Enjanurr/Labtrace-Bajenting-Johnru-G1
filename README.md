# Johnru I. Bajenting — CSIT327-G1

# LabTrace

- **Live Deployment:** https://labtrace.onrender.com/
- **GitHub Repository:** https://github.com/Enjanurr/Labtrace-Bajenting-Johnru-G1

LabTrace is a Django web application for laboratory access logging, room-scoped
equipment borrowing and condition tracking, incident reporting, and
administrative audit trails.

## Test accounts and sample data

Use these test accounts to evaluate each role on the live site or locally
(test passwords only):

| Role | Email / Username | Password |
|---|---|---|
| **Admin** | `super@cit.edu` | `super12345678` |
| **Instructor** | `dirk@cit.edu` | `dirk12345678` |
| **Student** | `janurr@cit.edu` | `jab12345678` |

Run `python manage.py seed_demo_data` locally to populate sample rooms,
room-scoped assets, active/completed visits, equipment loans, and incidents for
testing the core workflows.

## How to use (role walkthrough)

- **Student (`janurr@cit.edu`)**
  1. Check in to an active lab room (`/visits/check-in/`). Only one active
     visit is allowed at a time (`one_active_visit_per_user`).
  2. Open **Equipment** (`/equipment/`) or **Borrow** (`/equipment/borrow/`).
     Available equipment is strictly scoped to your checked-in room.
  3. Return borrowed items via **My Equipment** (`/equipment/mine/`) with a
     structured condition (`GOOD`, `DAMAGED`, `MALFUNCTIONING`, `MISSING`).
     Check-out (`/visits/mine/`) is blocked while any item remains unreturned.
  4. Non-good returns mark the asset `MAINTENANCE` or `MISSING` and redirect to
     a prefilled incident report (`/incidents/new/`).

- **Instructor (`dirk@cit.edu`)**
  1. Open the unified **Room Monitor** (`/visits/active/`) to view and manage
     both **currently checked-in occupants** and **active room-scoped borrowed
     equipment** on the same screen (with room filtering and 30-second AJAX
     auto-refresh).
  2. Monitor attendance, check out occupants, and mark student equipment loans
     as returned directly from the Room Monitor without leaving the session.
  3. Returning an item as `DAMAGED`, `MALFUNCTIONING`, or `MISSING` from the
     Room Monitor automatically updates asset availability and creates a linked
     `Incident` + `IncidentStatusHistory` record atomically.

- **Admin (`super@cit.edu`)**
  1. Access the Admin-only **Central Dashboard** (`/dashboard/central/`) and
     filterable **Audit Trail** (`/dashboard/audit/` and `/dashboard/audit/api/`).
  2. Manage users (`/users/manage/`) — update roles (`Student`, `Instructor`,
     `Admin`) and soft-deactivate accounts while preserving relational history.
  3. Manage rooms (`/equipment/rooms/`) and equipment (`/equipment/`): create or
     edit assets, or delete unused assets (`/equipment/manage/<pk>/delete/`) via
     confirmation `POST` (blocked automatically if the asset has active
     borrows, open incidents, or historical loan logs).
  4. Triage, investigate, resolve, and close incidents (`/incidents/`).

## What is implemented & architecture

- **Landing & Auth (`labtrace`, `authentication`):** Public landing page at
  `/`, custom `AbstractUser` model with strictly three roles (`STUDENT`,
  `INSTRUCTOR`, `ADMIN`), institutional `@cit.edu` email validation, unique
  non-blank `institutional_id`, rate-limited login/registration, and POST logout.
- **User Management & RBAC (`users`):** Text-only profiles, authenticated
  password change (`LabTracePasswordChangeView`), Admin role/activation
  controls, and global `RoleBasedAccessMiddleware` (email password reset and
  image/file uploads are out of scope).
- **Lab Visits (`access_logging`):** Room-picker check-in, visit history,
  equipment-guarded check-out, and the unified Instructor/Admin Room Monitor.
- **Equipment & Rooms (`equipment`):** Building-scoped rooms (no room delete),
  room-scoped borrowing/returning with structured condition choices, Instructor
  Room Monitor returns, and Admin-only confirmation-guarded asset delete.
- **Incidents (`incidents`):** Incident reporting, append-only status timeline
  (`REPORTED` → `INVESTIGATION` → `RESOLVED` → `CLOSED`), and automatic
  defective-return incident logging (`incidents/services.py`).
- **Dashboards & Audit (`dashboard`):** Role dashboards, Admin-only central
  dashboard, indexed audit trail + JSON API, and `seed_demo_data`.
- **Relational Integrity:** Core foreign keys use `on_delete=models.PROTECT`,
  multi-step state changes run inside `transaction.atomic()` with row locks,
  and all forms are text/dropdown-only with zero media uploads.

For the full repository layout, see [FILETREE.md](FILETREE.md).

## Database behavior (Supabase primary + local SQLite fallback)

`labtrace/settings.py` selects the database automatically at startup:

- **Primary (Supabase PostgreSQL):** When `USE_SQLITE` is `False` and either
  `DATABASE_URL`, `CONNECTION_STRING`, or discrete `DB_HOST` / `DB_USER` /
  `DB_PASSWORD` / `DB_NAME` (or `Database`) / `DB_PORT` are configured and
  reachable (`DB_SSLMODE=require`, `DB_CONNECT_TIMEOUT=3`,
  `DB_CONN_MAX_AGE=60`), Django connects to Supabase PostgreSQL.
- **Automatic Local SQLite Fallback:** If `USE_SQLITE=True`, connection vars
  are blank, or the PostgreSQL host is unreachable locally, Django logs a
  warning and falls back to local SQLite (`db.sqlite3`) so local runs and tests
  work without a local PostgreSQL server.

## Local setup & testing

Requirements in `requirements.txt`: `Django>=5.2,<7.0`,
`psycopg[binary]>=3.2,<4.0`, `python-dotenv>=1.0,<2.0`,
`whitenoise>=6.7,<7.0`, and `gunicorn>=22.0,<24.0`.

1. Create and activate a Python 3.11+ virtual environment, then install
   dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   *(On macOS/Linux: `source .venv/bin/activate`)*

2. Copy `.env.example` to `.env`. The defaults in `.env.example` run locally
   over HTTP using SQLite fallback out of the box (`DEBUG=True`, `SECURE_*=False`,
   `USE_SQLITE=False` with blank PostgreSQL host). Fill in Supabase credentials
   if connecting to a remote PostgreSQL instance:

   ```dotenv
   SECRET_KEY=replace-with-a-50-plus-char-random-secret-key-for-production
   DEBUG=True
   ALLOWED_HOSTS=127.0.0.1,localhost
   CSRF_TRUSTED_ORIGINS=

   DATABASE_URL=
   CONNECTION_STRING=
   USE_SQLITE=False
   DB_SSLMODE=require
   DB_CONNECT_TIMEOUT=3
   DB_CONN_MAX_AGE=60
   DB_NAME=postgres
   Database=postgres
   DB_USER=
   DB_PASSWORD=
   DB_HOST=
   DB_PORT=5432
   ```

3. Run migrations, optionally seed demo data, and start the dev server:

   ```shell
   python manage.py migrate
   python manage.py seed_demo_data
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/`.

4. Verify system checks and automated tests:

   ```shell
   python manage.py check
   python manage.py test --noinput --keepdb
   ```

## Production deployment (Render + Supabase PostgreSQL)

Live deployment at https://labtrace.onrender.com/ uses **Render**, **Supabase
PostgreSQL**, **WhiteNoise**, and **Gunicorn**:

1. **Hosted Database:** Configure Supabase PostgreSQL via `DATABASE_URL` or
   `CONNECTION_STRING` (or `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`,
   `DB_PORT`) with `DB_SSLMODE=require` and `USE_SQLITE=False`.
2. **Environment Variables on Render:**
   - `SECRET_KEY` — 50+ character random production secret
   - `DEBUG=False` (enables `SECURE_SSL_REDIRECT`, HSTS, and secure cookies by
     default unless overridden)
   - `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` (Render's `RENDER` and
     `RENDER_EXTERNAL_HOSTNAME` are also auto-detected in `labtrace/settings.py`)
   - `AUTH_RATE_LIMIT_MAX_ATTEMPTS=5`, `AUTH_RATE_LIMIT_WINDOW_SECONDS=300`
3. **Build Command:**

   ```shell
   pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate
   ```

   WhiteNoise (`CompressedStaticFilesStorage`) serves static assets from
   `STATIC_ROOT` (`staticfiles/`).
4. **Start Command:**

   ```shell
   gunicorn labtrace.wsgi:application
   ```

5. **Error Pages & Styling:** With `DEBUG=False`, Django renders custom
   [templates/403.html](templates/403.html), [templates/404.html](templates/404.html),
   and [templates/500.html](templates/500.html). After editing Tailwind utility
   classes locally, run `npm run build:css` to update `static/css/tailwind.css`
   (`templates/base.html` currently also loads Tailwind CSS and Google Fonts via
   CDN links).
