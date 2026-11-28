# Timetable Request Portal

A Django web application for managing timetable change requests at a university — room changes, makeup classes, and schedule adjustments — with role-based review, approval, and a full audit trail, plus integration with a university timetable system for final confirmation.

## What the system does

Lecturers submit requests for their own programme (e.g. a room change for a specific lecture). Timetable managers and programme administrators review, request clarification if needed, assign an alternative room, and approve or reject. Approved requests are finally confirmed once the change has been applied in Uthe university timetable system. Every step is logged in an audit history.

## User roles

Access is controlled per programme, via a `StaffProgrammeAssignment` linking a user to a programme with a role:

| Role | Can do |
|---|---|
| **Lecturer** | Submit requests for programmes they're assigned to; view and cancel their own requests |
| **Timetable Manager** | Review, request clarification, select a room, approve/reject, and confirm in UniTime — for their assigned programme(s) |
| **Programme Administrator** | Same as Timetable Manager, except cannot confirm in UniTime |
| **Superuser** | Full access to everything, including the Django admin |

A user with no assignment can log in but cannot submit or review anything.

## The request lifecycle

```
Pending Review → Under Review → (Needs Clarification) → Approved Pending Update → Confirmed in UniTime
                                       |
                                       +-----------------------------------------> Rejected
```
Illegal transitions (e.g. approving a request that hasn't been reviewed) are rejected by the model itself, not just the UI — so the rule holds even from the Django admin or the shell.

## Project structure

```
ict_service_system/       Project settings and root URLs
timetable_requests/       Main app: models, views, forms, permissions, templates
rooms/                    Earlier room-listing app (being consolidated)
```

Key files in `timetable_requests/`:

| File | Purpose |
|---|---|
| `models.py` | `Programme`, `Room`, `StaffProgrammeAssignment`, `TimetableRequest`, `TimetableRequestHistory` — the workflow state machine and validation live here |
| `permissions.py` | Every access rule (who can submit/review/approve/confirm), in one place |
| `forms.py` | Request submission form, review-note form, room-selection form |
| `views.py` | Submit, My Requests, request detail, review queue, and the review action endpoints |
| `admin.py` | Django admin configuration, including bulk workflow actions and the PDF room import |
| `room_import.py` | Parses a UniTime room-timetable PDF export and imports rooms with an editable preview |
| `tests.py` | Automated test suite (model validation, workflow, permissions, views, auth) |

## Getting it running

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply migrations
python manage.py migrate

# 4. Create an admin account
python manage.py createsuperuser

# 5. Run the test suite (should finish with OK)
python manage.py test

# 6. Start the server
python manage.py runserver
```

Then open `http://127.0.0.1:8000/` in a browser.

## Setting up test data

The Django admin (`/admin/`) is the quickest way to get started:

1. Log in as the superuser.
2. Create a **Programme** (e.g. `BBIT`).
3. Create a couple of **Rooms** (or use **Rooms → Import from PDF** to bulk-import from a room-timeimetable pdf from the university timetable system export).
4. Create regular user accounts, or let people register via the **Register** page.
5. Under **Staff programme assignments**, assign each user a role on a programme (e.g. lecturer on BBIT).

## Walking through the workflow

1. Log in as a lecturer → **Submit a request** → only programmes you're assigned to appear in the dropdown.
2. Submit a room change or makeup class. Validation runs both in the form and in the model (`clean()`), so a lecture with an end time before its start time, or a makeup class missing a proposed slot, is rejected either way.
3. Log in as a timetable manager → **Review queue** → open the request.
4. **Start review**, optionally select a room or request clarification, then **Approve** or **Reject** (a reason is required to reject).
5. Once approved, **Confirm in university timetable systen** closes the loop.
6. The **History** section on the request's detail page shows every step, who performed it, and when.

Trying to skip a step (e.g. approving before review) is blocked with a clear message — this is enforced in `TimetableRequest`'s workflow methods, not just hidden in the UI.

## Authentication

Login and logout use Django's built-in `django.contrib.auth` views. After logging in, users are routed automatically to the page relevant to their role (lecturer → My Requests, manager/administrator → Review queue, superuser → admin) via a small router view (`post_login_router`) that reads `permissions.landing_url_name()`.

## Importing rooms from a PDF

Under **Rooms** in the admin, **Import from PDF** accepts a University timetable system  room-timetable export, reads each room's code and capacity, and shows an editable preview before anything is saved. Existing rooms are flagged and left unticked by default, so re-importing never silently overwrites data.

## Testing

```bash
python manage.py test
```

The suite covers model validation, the full approval workflow (including illegal transitions and permission checks for every role), the submission and cancellation views, login/logout behaviour, the PDF import, and the post-login router. Run it after any change before committing.

## Known limitations / planned next steps

This was built incrementally as a coursework project, and these are deliberate scope decisions rather than oversights:

- **Clarification replies**: the model and backend support a lecturer responding to a clarification request; a dedicated UI for it (beyond the detail page) is not yet built.
- **Notifications**: no email alerts are sent on status changes yet.
- **Dashboard**: no summary/analytics view for managers yet.
- **The `rooms` app**: an earlier experiment that predates the `timetable_requests` app's own `Room` model; it's a candidate for retirement or consolidation.
- **Deployment hardening**: `DEBUG`, `SECRET_KEY`, and database credentials should move to environment variables before any real deployment; the project currently runs with development settings.

## Author

Fidel Omondi (`fiddel-cmd`) — BBIT, Strathmore University.
