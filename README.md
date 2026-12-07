# Johnru I. Bajenting — CSIT327-G1

# LabTrace

- **Live Deployment:** https://labtrace.onrender.com/
- **GitHub Repository:** https://github.com/Enjanurr/Labtrace-Bajenting-Johnru-G1

LabTrace is a Django web application for laboratory access logging, room-scoped
equipment borrowing and condition tracking, incident reporting, and
administrative audit trails.

---

## 1. Test Accounts

Use these accounts to evaluate each role on the live site or on a freshly seeded
local setup (test credentials only):

| Role | Email / Username | Password |
|---|---|---|
| **Admin** | `super@cit.edu` | `super12345678` |
| **Instructor** | `dirk@cit.edu` | `dirk12345678` |
| **Student** | `janurr@cit.edu` | `jab12345678` |

> Running `python manage.py seed_demo_data` locally creates all three accounts
> above (plus additional `demo.*@cit.edu` accounts with password `Demo12345!`),
> active laboratory rooms, room-scoped equipment, visits, loans, and sample
> incidents.

---

## 2. How to Use (Role Walkthrough)

- **Student (`janurr@cit.edu`)**
  1. Check in to an active lab room (`/visits/check-in/`). Only one active
     visit is allowed per user at a time.
  2. Open **Equipment** (`/equipment/`) or **Borrow** (`/equipment/borrow/`).
     Available items are strictly scoped to your checked-in room.
  3. Return borrowed items under **My Equipment** (`/equipment/mine/`) with a
     structured condition (`GOOD`, `DAMAGED`, `MALFUNCTIONING`, `MISSING`).
     Visit check-out (`/visits/mine/`) is blocked while any borrowed item
     remains unreturned.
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
  1. Open the Admin-only **Central Dashboard** (`/dashboard/central/`) and
     filterable **Audit Trail** (`/dashboard/audit/` and `/dashboard/audit/api/`).
  2. Manage users (`/users/manage/`) — update roles (`Student`, `Instructor`,
     `Admin`) and soft-deactivate accounts while preserving relational history.
  3. Manage rooms (`/equipment/rooms/`) and equipment (`/equipment/`): create or
     edit assets, or delete unused assets (`/equipment/manage/<pk>/delete/`) via
     confirmation `POST` (blocked automatically if the asset has active
     borrows, open incidents, or historical loan logs).
  4. Triage, investigate, resolve, and close incidents (`/incidents/`).

---

## 3. Local Setup & Quick Start

Requirements in `requirements.txt`: `Django>=5.2,<7.0`,
`psycopg[binary]>=3.2,<4.0`, `python-dotenv>=1.0,<2.0`,
`whitenoise>=6.7,<7.0`, and `gunicorn>=22.0,<24.0`.

1. **Clone the repository and enter the project folder:**

   ```shell
   git clone https://github.com/Enjanurr/Labtrace-Bajenting-Johnru-G1.git
   cd Labtrace-Bajenting-Johnru-G1
   ```

2. **Create and activate a Python 3.11+ virtual environment, then install dependencies:**

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   *(On macOS/Linux: `source .venv/bin/activate`)*

3. **Create `.env` from `.env.example`:**

   ```powershell
   Copy-Item .env.example .env   # macOS/Linux: cp .env.example .env
   ```

   The default values in `.env.example` work out of the box over local HTTP
   using local SQLite (`USE_SQLITE=True`, `DEBUG=True`,
   `ALLOWED_HOSTS=127.0.0.1,localhost`, `SECURE_*=False` — no local
   PostgreSQL server required). To connect to Supabase PostgreSQL instead,
   set `USE_SQLITE=False` and fill in `CONNECTION_STRING` (or `DB_HOST` /
   `DB_USER` / `DB_PASSWORD` / `DB_NAME`).

4. **Apply migrations, seed sample data, and run the server:**

   ```shell
   python manage.py migrate
   python manage.py seed_demo_data
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/` and sign in with any account from Section 1.

---

## 4. Running Checks & Tests

Run Django system checks and the 111-test automated suite:

```shell
python manage.py check
python manage.py test --noinput
```

*(When running tests against a remote Supabase PostgreSQL database instead of
local SQLite, pass `--keepdb` so Django preserves the remote test database.)*

---

## 5. Database Behavior (Supabase Primary + Local SQLite Fallback)

`labtrace/settings.py` selects the database automatically at startup:

- **Primary (Supabase PostgreSQL):** When `USE_SQLITE` is `False` and either
  `DATABASE_URL`, `CONNECTION_STRING`, or discrete `DB_HOST` / `DB_USER` /
  `DB_PASSWORD` / `DB_NAME` (or `Database`) / `DB_PORT` are set and reachable
  (`DB_SSLMODE=require`, `DB_CONNECT_TIMEOUT=3`, `DB_CONN_MAX_AGE=60`), Django
  connects to Supabase PostgreSQL.
- **Automatic Local SQLite Fallback:** If `USE_SQLITE=True`, PostgreSQL values
  are blank, or the PostgreSQL host is unreachable locally, Django logs a
  warning and falls back automatically to local SQLite (`db.sqlite3`).

---

## 6. Production Deployment (Render + Supabase PostgreSQL)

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
   classes locally, run `npm run build:css` to rebuild `static/css/tailwind.css`
   (`templates/base.html` currently also loads Tailwind CSS and Google Fonts via
   CDN links).

---

## 7. Architecture & File Structure

LabTrace is organized into six modular Django apps under `labtrace/settings.py`:

- **`labtrace` & `authentication`:** Public landing page (`/`), custom
  `AbstractUser` model with strictly three roles (`STUDENT`, `INSTRUCTOR`,
  `ADMIN`), institutional `@cit.edu` email validation, unique non-blank
  `institutional_id`, rate-limited login/registration, and POST logout.
- **`users`:** Text-only profiles, authenticated password change
  (`LabTracePasswordChangeView`), Admin role/activation controls, and global
  `RoleBasedAccessMiddleware` (email password reset and image/file uploads are
  out of scope).
- **`access_logging`:** Room-picker check-in (`one_active_visit_per_user`),
  visit history, equipment-guarded check-out, and the unified Instructor/Admin
  Room Monitor.
- **`equipment`:** Building-scoped rooms (no room delete), room-scoped
  borrowing/returning (`one_open_log_per_asset`) with structured condition
  choices, Instructor Room Monitor returns, and Admin-only confirmation-guarded
  asset delete.
- **`incidents`:** Incident reporting, append-only status timeline
  (`REPORTED` → `INVESTIGATION` → `RESOLVED` → `CLOSED`), and automatic
  defective-return incident logging (`incidents/services.py`).
- **`dashboard`:** Role dashboards, Admin-only central dashboard, indexed
  audit trail + JSON API, and `seed_demo_data`.
- **Data Integrity:** Core foreign keys use `on_delete=models.PROTECT`,
  multi-step writes run inside `transaction.atomic()` with `select_for_update()`,
  and all forms are text/dropdown-only with zero media uploads (`MEDIA_*` is
  not configured).

Project documentation (SRS, PD1, PD3, and Progress Report PDFs) lives in `docs/`.
For the complete repository directory tree, see [FILETREE.md](FILETREE.md).
