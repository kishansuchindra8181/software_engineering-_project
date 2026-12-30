# Software Requirements Specification

## 1. Purpose and scope

Meeting Room Booking System (MRBS) is a small web application for employees to find and request rooms, approvers to decide requests, and administrators to manage rooms and accounts. This specification defines the release scope and the checks used to accept it.

## 2. Users and roles

- **Employee:** sign in, search rooms by date/time/capacity, create a booking, view own bookings, and cancel or reschedule a pending booking.
- **Approver:** view pending requests and approve or reject them.
- **Administrator:** manage rooms and user accounts, view all bookings, and view booking counts by status.

An account has exactly one role. A user can only access actions allowed to that role. The first administrator is created from documented setup configuration; there is no public registration.

## 3. Functional requirements

| ID | Requirement | Acceptance condition |
|---|---|---|
| FR-01 | The system shall authenticate users with username and password. | Correct credentials open the role home page; wrong credentials show a generic error. |
| FR-02 | The system shall enforce role-based access on the server. | An unauthorised role receives HTTP 403 and cannot change data. |
| FR-03 | Employees shall search active rooms by capacity and time slot. | Results exclude too-small rooms and rooms with overlapping active bookings. |
| FR-04 | Employees shall request a room booking. | A valid request is stored as Pending and visible to its owner and approvers. |
| FR-05 | The system shall reject invalid dates/times and overlapping bookings. | End must be after start, booking must be in the future, and concurrent requests cannot reserve the same room/time. |
| FR-06 | Employees shall view their own bookings and cancel eligible requests. | An employee cannot view or change another employee's booking. |
| FR-07 | Employees shall reschedule a pending booking. | The changed slot is validated atomically and retains the booking identity. |
| FR-08 | Approvers shall approve or reject pending requests. | Only Pending requests can be decided; decision time and approver are recorded. |
| FR-09 | Administrators shall create, edit, deactivate and list rooms. | Room data is validated; historical bookings remain referentially valid. |
| FR-10 | Administrators shall create, deactivate and list accounts. | Passwords are not returned by the application; administrator cannot remove own active account. |
| FR-11 | Administrators shall view all bookings and a status summary. | Counts match stored bookings for each room and status. |
| FR-12 | The system shall persist application data. | Users, rooms and bookings survive application restart in SQLite. |

## 4. Data and business rules

- Room capacity is a positive integer; room name is required and unique among active rooms.
- A booking has one room, one employee, a start and end, a status (`Pending`, `Approved`, `Rejected`, `Cancelled`), and decision metadata where applicable.
- Pending and Approved bookings occupy a room. Intervals use half-open semantics `[start, end)`, so a booking ending at 11:00 does not conflict with one starting at 11:00.
- A booking must start in the future when created or rescheduled. Only its owner can cancel/reschedule it; only an approver can decide it; administrators may inspect all bookings.
- Usernames are unique. Passwords are stored as salted hashes using a standard password hashing function.

## 5. Quality requirements

- **Security:** password hashes, session-backed authentication, server-side authorization, CSRF protection on state-changing forms, parameterized SQL, and no secrets committed to source control.
- **Usability:** role-specific navigation, clear validation messages, responsive pages, and labels on form controls.
- **Reliability:** failed validation or database operations must not leave partial changes. SQLite transactions protect booking conflict checks and writes.
- **Maintainability:** separate routes, persistence, templates, and tests; use named requirements and traceable tests.
- **Portability:** Python 3.11+ and SQLite; run locally on Windows, macOS or Linux.
- **Performance target:** for a local demo dataset of 1,000 bookings, room search and summary requests should complete within 1 second at the 95th percentile on the development machine. Record actual measurement before claiming the target is met.

## 6. Out of scope

Email notifications, external calendar integration, cloud deployment, SSO, payments, and multi-organization tenancy are not part of this student release.

## 7. Assumptions and constraints

The application is a local academic project. SQLite is sufficient for a single-instance demonstration. A production multi-instance service would need a managed database, TLS, secret management and operational monitoring.

## 8. Acceptance criteria

The release is accepted when requirements FR-01 through FR-12 have a traceable implementation and automated test, all automated tests pass, the app can be started from documented commands, role restrictions and overlap prevention are verified, and the report records test and metric results without claiming unmeasured outcomes.
