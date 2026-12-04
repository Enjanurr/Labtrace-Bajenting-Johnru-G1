# LabTrace Repository Directory Tree

This tree reflects the project layout as of 2026-12-04, excluding `.git/`,
Python cache directories (`__pycache__/`, `*.pyc`), `node_modules/`,
`staticfiles/`, and generated contents of `sent_emails/`. `.env` and
`*.sqlite3` are local/untracked; do not commit credentials or local database
files.

```text
lab/
├── .env                              # Local settings; not tracked
├── .env.example                      # Template for environment variables
├── .gitignore
├── FILETREE.md                       # Repository layout map
├── README.md                         # Setup, test accounts, walkthrough, and deploy guide
├── manage.py                         # Django command entry point
├── db.sqlite3                        # Local SQLite fallback DB; not tracked
├── requirements.txt                  # Django, psycopg, python-dotenv, whitenoise, gunicorn
├── package.json                      # Tailwind CSS development dependency
├── package-lock.json
├── tailwind.config.js
├── tailwindcss.exe                   # Local Tailwind executable
├── context/                          # Internal project notes and WBS/context docs
├── docs/                             # Deliverables (SRS, PD1, PD3, Progress Report PDFs)
├── labtrace/                         # Django project configuration
│   ├── __init__.py
│   ├── asgi.py
│   ├── email_backends.py             # Legacy/optional Brevo HTTPS email backend
│   ├── settings.py                   # Apps, Supabase/SQLite DB fallback, auth, security, WhiteNoise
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
