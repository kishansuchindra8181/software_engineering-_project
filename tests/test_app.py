from __future__ import annotations

import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

import booking
from app import create_app
from database import get_db, init_db


class MeetingRoomBookingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp_dir.name) / "test.sqlite3")
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": self.database,
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": "administrator-pass",
        })
        with self.app.app_context():
            init_db()
            db = get_db()
            for username, role in (("employee", "Employee"), ("employee2", "Employee"), ("approver", "Approver")):
                db.execute(
                    "INSERT INTO users(username, password_hash, role) VALUES (?, ?, ?)",
                    (username, generate_password_hash("correct-horse-battery"), role),
                )
            db.commit()
            self.users = {
                row["username"]: row["id"]
                for row in db.execute("SELECT id, username FROM users")
            }
            self.rooms = {
                row["name"]: row["id"]
                for row in db.execute("SELECT id, name FROM rooms")
            }
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def csrf_token(self) -> str:
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def post(self, path: str, **data: str):
        return self.client.post(path, data={"csrf_token": self.csrf_token(), **data})

    def login(self, username: str, password: str = "correct-horse-battery"):
        return self.post("/login", username=username, password=password)

    @staticmethod
    def slot(days: int = 2, hour: int = 10) -> tuple[str, str]:
        start = (datetime.now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=1)
        return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")

    def create_booking(self, username: str = "employee", room: str = "Ganga", days: int = 2, hour: int = 10) -> int:
        start, end = self.slot(days, hour)
        with self.app.app_context():
            return booking.create_booking(self.users[username], self.rooms[room], start, end)

    def booking_row(self, booking_id: int):
        with self.app.app_context():
            return get_db().execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()

    def test_fr01_login_accepts_valid_and_rejects_invalid_credentials(self) -> None:
        response = self.login("employee")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")
        self.client.get("/logout")
        wrong = self.login("employee", "wrong-password")
        self.assertEqual(wrong.status_code, 200)
        self.assertIn(b"Username or password was not accepted", wrong.data)

    def test_fr02_role_guards_and_csrf_protect_state_changes(self) -> None:
        self.assertEqual(self.client.get("/employee/rooms").status_code, 302)
        role_paths = {
            "employee": ("/employee/rooms", "/approver/requests", "/admin/rooms"),
            "approver": ("/approver/requests", "/employee/rooms", "/admin/rooms"),
            "admin": ("/admin/rooms", "/employee/rooms", "/approver/requests"),
        }
        for username, (allowed, *denied_paths) in role_paths.items():
            with self.subTest(username=username):
                self.login(username, "administrator-pass" if username == "admin" else "correct-horse-battery")
                self.assertEqual(self.client.get(allowed).status_code, 200)
                for path in denied_paths:
                    self.assertEqual(self.client.get(path).status_code, 403)
        rejected = self.client.post("/admin/rooms", data={"name": "Nope", "capacity": "2"})
        self.assertEqual(rejected.status_code, 400)
        with self.app.app_context():
            self.assertIsNone(get_db().execute("SELECT 1 FROM rooms WHERE name = 'Nope'").fetchone())

    def test_fr03_search_filters_capacity_and_overlapping_bookings(self) -> None:
        self.login("employee")
        start, end = self.slot()
        self.create_booking(room="Yamuna")
        response = self.client.get("/employee/rooms", query_string={
            "starts_at": start, "ends_at": end, "capacity": "7",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Narmada", response.data)
        self.assertNotIn(b"Yamuna", response.data)
        self.assertNotIn(b"Ganga", response.data)

    def test_fr04_fr05_valid_booking_conflict_adjacency_and_invalid_slots(self) -> None:
        start, end = self.slot()
        self.login("employee")
        submitted = self.post("/employee/bookings", room_id=str(self.rooms["Ganga"]), starts_at=start, ends_at=end)
        self.assertEqual(submitted.status_code, 302)
        with self.app.app_context():
            first = get_db().execute(
                "SELECT id FROM bookings WHERE user_id = ? ORDER BY id DESC LIMIT 1", (self.users["employee"],)
            ).fetchone()[0]
        self.assertEqual(self.booking_row(first)["status"], "Pending")
        self.assertIn(b"Ganga", self.client.get("/employee/bookings").data)
        self.login("approver")
        self.assertIn(b"Ganga", self.client.get("/approver/requests").data)
        with self.app.app_context(), self.assertRaises(booking.BookingError):
            booking.create_booking(self.users["employee2"], self.rooms["Ganga"], start, end)
        adjacent_start, adjacent_end = self.slot(hour=11)
        with self.app.app_context():
            adjacent = booking.create_booking(self.users["employee2"], self.rooms["Ganga"], adjacent_start, adjacent_end)
            self.assertNotEqual(first, adjacent)
            for values in (("invalid", end), (end, start), ("2000-01-01T10:00", "2000-01-01T11:00"),
                           ("2030-01-01T10:00+02:00", "2030-01-01T11:00+02:00")):
                with self.subTest(values=values), self.assertRaises(booking.BookingError):
                    booking.parse_slot(*values)
        self.assertEqual(self.booking_row(first)["status"], "Pending")

    def test_fr06_owner_isolation_and_pending_cancellation(self) -> None:
        booking_id = self.create_booking()
        self.login("employee2")
        page = self.client.get("/employee/bookings")
        self.assertNotIn(b"Ganga", page.data)
        self.post(f"/employee/bookings/{booking_id}/cancel")
        self.assertEqual(self.booking_row(booking_id)["status"], "Pending")
        self.client.get("/logout")
        self.login("employee")
        self.post(f"/employee/bookings/{booking_id}/cancel")
        self.assertEqual(self.booking_row(booking_id)["status"], "Cancelled")

    def test_fr07_reschedule_keeps_identity_and_rejects_conflict(self) -> None:
        booking_id = self.create_booking()
        blocker = self.create_booking(username="employee2", days=3)
        old = self.booking_row(booking_id)
        start, end = self.slot(days=4)
        self.login("employee")
        self.post(f"/employee/bookings/{booking_id}/reschedule", starts_at=start, ends_at=end)
        updated = self.booking_row(booking_id)
        self.assertEqual(updated["id"], old["id"])
        self.assertEqual(updated["starts_at"], start)
        blocked_start, blocked_end = self.slot(days=3)
        self.post(f"/employee/bookings/{booking_id}/reschedule", starts_at=blocked_start, ends_at=blocked_end)
        self.assertEqual(self.booking_row(booking_id)["starts_at"], start)
        self.assertEqual(self.booking_row(blocker)["status"], "Pending")

    def test_fr08_approver_records_decisions_and_rejects_repeats(self) -> None:
        booking_id = self.create_booking()
        self.login("approver")
        response = self.post(f"/approver/requests/{booking_id}/decision", decision="Approved")
        self.assertEqual(response.status_code, 302)
        decided = self.booking_row(booking_id)
        self.assertEqual(decided["status"], "Approved")
        self.assertEqual(decided["decided_by"], self.users["approver"])
        self.assertIsNotNone(decided["decided_at"])
        self.post(f"/approver/requests/{booking_id}/decision", decision="Rejected")
        self.assertEqual(self.booking_row(booking_id)["status"], "Approved")

    def test_fr09_admin_can_create_edit_and_deactivate_rooms(self) -> None:
        self.login("admin", "administrator-pass")
        created = self.post("/admin/rooms", action="create", name="Orchid", capacity="8", details="Board")
        self.assertEqual(created.status_code, 302)
        with self.app.app_context():
            room_id = get_db().execute("SELECT id FROM rooms WHERE name = 'Orchid'").fetchone()[0]
            room_start, room_end = self.slot(days=2, hour=13)
            history_id = booking.create_booking(self.users["employee"], room_id, room_start, room_end)
        self.post("/admin/rooms", action="update", room_id=str(room_id), name="Orchid East", capacity="10", details="Screen")
        self.assertEqual(self.client.get("/admin/rooms").status_code, 200)
        self.post(f"/admin/rooms/{room_id}/deactivate")
        with self.app.app_context():
            room = get_db().execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        self.assertEqual(room["name"], "Orchid East")
        self.assertEqual(room["active"], 0)
        with self.app.app_context():
            history = get_db().execute("SELECT room_id FROM bookings WHERE id = ?", (history_id,)).fetchone()
        self.assertEqual(history["room_id"], room_id)

    def test_fr10_admin_manages_users_without_exposing_hashes_or_disabling_self(self) -> None:
        self.login("admin", "administrator-pass")
        response = self.post("/admin/users", username="newstaff", password="a-secure-password", role="Employee")
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/admin/users")
        self.assertIn(b"newstaff", page.data)
        self.assertNotIn(b"scrypt:", page.data)
        with self.app.app_context():
            user = get_db().execute("SELECT * FROM users WHERE username = 'newstaff'").fetchone()
            self.assertTrue(check_password_hash(user["password_hash"], "a-secure-password"))
            newstaff_id = user["id"]
        self.post(f"/admin/users/{newstaff_id}/deactivate")
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT active FROM users WHERE id = ?", (newstaff_id,)).fetchone()[0], 0)
        self.post(f"/admin/users/{self.users['admin']}/deactivate")
        with self.app.app_context():
            admin = get_db().execute("SELECT active FROM users WHERE username = 'admin'").fetchone()
        self.assertEqual(admin["active"], 1)

    def test_fr11_report_counts_each_booking_status(self) -> None:
        pending = self.create_booking()
        cancelled = self.create_booking(username="employee2", hour=11)
        with self.app.app_context():
            get_db().execute("UPDATE bookings SET status = 'Cancelled' WHERE id = ?", (cancelled,))
            get_db().execute("UPDATE bookings SET status = 'Rejected' WHERE id = ?", (pending,))
            get_db().commit()
        self.login("admin", "administrator-pass")
        response = self.client.get("/admin/report")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Ganga", response.data)
        self.assertIn(b"Rejected", response.data)
        self.assertIn(b"Cancelled", response.data)

    def test_fr12_database_persists_after_app_restart(self) -> None:
        booking_id = self.create_booking()
        restarted = create_app({
            "TESTING": True, "SECRET_KEY": "restart-secret", "DATABASE": self.database,
            "ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "administrator-pass",
        })
        with restarted.app_context():
            init_db()
            persisted = get_db().execute("SELECT status FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            users = get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(persisted["status"], "Pending")
        self.assertEqual(users, 4)


if __name__ == "__main__":
    unittest.main()
