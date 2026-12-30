# System Design

## Architecture

The system uses a small layered Flask application:

```text
Browser templates/forms
        | HTTP requests
Flask routes (authentication, role checks, validation)
        | service operations
SQLite repository (parameterized SQL + transactions)
        |
SQLite database file
```

Templates render server-side. Business rules are enforced in Python, not only in the browser. The browser is treated as untrusted input.

## Main modules

- `app.py`: application factory, routes, session handling, CSRF checks and role guards.
- `booking.py`: booking validation, overlap checks, state transitions and booking service operations.
- `database.py`: SQLite connection, schema initialization and seed setup.
- `templates/`: login, employee, approver and administrator views.
- `tests/`: route, authorization, persistence and booking-rule tests using an isolated temporary database.

## Data model

```text
User(user_id PK, username UNIQUE, password_hash, role, active, created_at)
Room(room_id PK, name, capacity, details, active, created_at)
Booking(booking_id PK, user_id FK, room_id FK, starts_at, ends_at, status,
        created_at, decided_by FK NULL, decided_at NULL)
```

Indexes support room/time/status and user booking lookups. Room and user deactivation is soft deactivation so booking history is preserved.

## Booking decision flow

1. Validate the session role and submitted room/time/capacity.
2. Start a database transaction and verify the room and employee are active.
3. Check for a Pending or Approved booking where `existing.starts_at < requested.ends_at` and `existing.ends_at > requested.starts_at`.
4. If one exists, return a conflict without writing. Otherwise insert/update a Pending booking and commit.
5. Approver transitions Pending to Approved or Rejected. Repeated or invalid transitions are rejected.

## Security and error handling

Passwords use Werkzeug's password hashing helpers. CSRF tokens protect POST forms. SQL uses bound parameters. Role guards run on every protected route. User-facing errors are concise; unexpected exceptions are logged server-side and returned as a generic error page.

## Traceability

Requirements are in `SRS.md`; test mapping and procedures are in `TEST_PLAN.md`; measured quality indicators are in `METRICS.md`. Each requirement ID is referenced by at least one test case before release.
