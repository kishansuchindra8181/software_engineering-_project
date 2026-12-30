"""Booking rules and transactional persistence operations."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from database import get_db

ACTIVE_STATUSES = ("Pending", "Approved")


class BookingError(ValueError):
    """A booking request violates a user-visible rule."""


def parse_slot(starts_at: str, ends_at: str) -> tuple[str, str]:
    try:
        start = datetime.fromisoformat(starts_at)
        end = datetime.fromisoformat(ends_at)
    except (TypeError, ValueError):
        raise BookingError("Enter a valid start and end time.") from None
    if start.tzinfo is not None or end.tzinfo is not None:
        raise BookingError("Enter times in local time without a timezone offset.")
    if end <= start:
        raise BookingError("End time must be after start time.")
    if start <= datetime.now():
        raise BookingError("Choose a start time in the future.")
    return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")


def find_available_rooms(starts_at: str, ends_at: str, capacity: int) -> list[sqlite3.Row]:
    start, end = parse_slot(starts_at, ends_at)
    if capacity < 1:
        raise BookingError("People count must be at least 1.")
    return get_db().execute(
        """SELECT r.* FROM rooms r
           WHERE r.active = 1 AND r.capacity >= ? AND NOT EXISTS (
             SELECT 1 FROM bookings b WHERE b.room_id = r.id
               AND b.status IN ('Pending', 'Approved')
               AND b.starts_at < ? AND b.ends_at > ?
           ) ORDER BY r.capacity, r.name""",
        (capacity, end, start),
    ).fetchall()


def create_booking(user_id: int, room_id: int, starts_at: str, ends_at: str) -> int:
    start, end = parse_slot(starts_at, ends_at)
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        room_row = db.execute("SELECT id FROM rooms WHERE id = ? AND active = 1", (room_id,)).fetchone()
        if room_row is None:
            raise BookingError("That room is unavailable.")
        clash = db.execute(
            """SELECT 1 FROM bookings WHERE room_id = ? AND status IN ('Pending', 'Approved')
               AND starts_at < ? AND ends_at > ? LIMIT 1""",
            (room_id, end, start),
        ).fetchone()
        if clash:
            raise BookingError("That room is already booked for this time.")
        cursor = db.execute(
            "INSERT INTO bookings(user_id, room_id, starts_at, ends_at, status) VALUES (?, ?, ?, ?, 'Pending')",
            (user_id, room_id, start, end),
        )
        db.commit()
        return int(cursor.lastrowid)
    except Exception:
        db.rollback()
        raise


def reschedule_booking(booking_id: int, user_id: int, starts_at: str, ends_at: str) -> None:
    start, end = parse_slot(starts_at, ends_at)
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        booking = db.execute(
            "SELECT room_id, status FROM bookings WHERE id = ? AND user_id = ?", (booking_id, user_id)
        ).fetchone()
        if booking is None:
            raise BookingError("Booking not found.")
        if booking["status"] != "Pending":
            raise BookingError("Only pending bookings can be rescheduled.")
        clash = db.execute(
            """SELECT 1 FROM bookings WHERE room_id = ? AND id <> ?
               AND status IN ('Pending', 'Approved') AND starts_at < ? AND ends_at > ? LIMIT 1""",
            (booking["room_id"], booking_id, end, start),
        ).fetchone()
        if clash:
            raise BookingError("That room is already booked for this time.")
        db.execute("UPDATE bookings SET starts_at = ?, ends_at = ? WHERE id = ?", (start, end, booking_id))
        db.commit()
    except Exception:
        db.rollback()
        raise


def cancel_booking(booking_id: int, user_id: int) -> None:
    db = get_db()
    cursor = db.execute(
        "UPDATE bookings SET status = 'Cancelled' WHERE id = ? AND user_id = ? AND status = 'Pending'",
        (booking_id, user_id),
    )
    if cursor.rowcount != 1:
        raise BookingError("Only your pending bookings can be cancelled.")
    db.commit()


def decide_booking(booking_id: int, approver_id: int, decision: str) -> None:
    if decision not in ("Approved", "Rejected"):
        raise BookingError("Choose approve or reject.")
    db = get_db()
    cursor = db.execute(
        """UPDATE bookings SET status = ?, decided_by = ?, decided_at = CURRENT_TIMESTAMP
           WHERE id = ? AND status = 'Pending'""",
        (decision, approver_id, booking_id),
    )
    if cursor.rowcount != 1:
        raise BookingError("That request is no longer pending.")
    db.commit()
