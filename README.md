# Meeting Room Booking System

A Flask and SQLite application for room requests, approval, and basic administration.

## Run locally

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:MRBS_ADMIN_USERNAME = "admin"
$env:MRBS_ADMIN_PASSWORD = "change-this-demo-password"
python -m flask --app app init-db
python -m flask --app app run
```

For the automated suite and development metrics tools, install `requirements-dev.txt`, run `python -m unittest discover -s tests -v`, and use `python tools/measure_metrics.py` for the local 1,000-booking route benchmark.

Open <http://127.0.0.1:5000>. Sign in with the configured administrator account, then create Employee and Approver accounts from **Users**. The database is stored in `instance/meeting_rooms.sqlite3` by default. Set `MRBS_DATABASE` to change its path and set `MRBS_SECRET_KEY` to a stable random secret when sessions must survive restarts. Keep both values out of source control.

## Roles

- Employees search rooms and request, cancel, or reschedule their pending bookings.
- Approvers approve or reject pending requests.
- Administrators manage rooms and accounts and view the booking summary.

The application seeds three sample rooms when the database is first initialized. It does not create default employee or approver credentials.

## Project notes

See [docs/SRS.md](docs/SRS.md), [docs/DESIGN.md](docs/DESIGN.md), [docs/TEST_PLAN.md](docs/TEST_PLAN.md), and [docs/METRICS.md](docs/METRICS.md). The test plan records the automated suite and manual acceptance checks; metrics are reported only after they have been measured.
