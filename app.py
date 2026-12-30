"""Flask web application for Meeting Room Booking System."""

from __future__ import annotations

import hmac
import os
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import booking
from database import get_db, init_app, init_db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("MRBS_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("MRBS_DATABASE", str(Path(app.instance_path) / "meeting_rooms.sqlite3")),
        ADMIN_USERNAME=os.environ.get("MRBS_ADMIN_USERNAME", "admin"),
        ADMIN_PASSWORD=os.environ.get("MRBS_ADMIN_PASSWORD"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    init_app(app)

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            expected = session.get("csrf_token", "")
            supplied = request.form.get("csrf_token", "")
            if not expected or not hmac.compare_digest(expected, supplied):
                abort(400, description="Invalid form token. Reload the page and try again.")

    @app.context_processor
    def inject_template_values():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return {"csrf_token": session["csrf_token"], "current_user": g.get("current_user")}

    @app.before_request
    def load_user():
        user_id = session.get("user_id")
        g.current_user = get_db().execute(
            "SELECT id, username, role, active FROM users WHERE id = ?", (user_id,)
        ).fetchone() if user_id else None
        if g.current_user is not None and not g.current_user["active"]:
            session.clear()
            g.current_user = None

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.current_user is None:
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    def roles_required(*roles):
        def decorate(view):
            @wraps(view)
            @login_required
            def wrapped(*args, **kwargs):
                if g.current_user["role"] not in roles:
                    abort(403)
                return view(*args, **kwargs)
            return wrapped
        return decorate

    @app.route("/")
    def index():
        if g.current_user:
            return redirect(url_for({"Employee": "employee_rooms", "Approver": "approver_requests", "Administrator": "admin_rooms"}[g.current_user["role"]]))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = get_db().execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("index"))
            flash("Username or password was not accepted.", "error")
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/employee/rooms", methods=["GET"])
    @roles_required("Employee")
    def employee_rooms():
        rooms = []
        search = None
        if request.args.get("starts_at") or request.args.get("ends_at"):
            search = {"starts_at": request.args.get("starts_at", ""), "ends_at": request.args.get("ends_at", ""), "capacity": request.args.get("capacity", "1")}
            try:
                rooms = booking.find_available_rooms(search["starts_at"], search["ends_at"], int(search["capacity"]))
            except (booking.BookingError, ValueError) as exc:
                flash(str(exc) if isinstance(exc, booking.BookingError) else "People count must be a whole number.", "error")
        default_start = (datetime.now().replace(second=0, microsecond=0) + timedelta(days=1)).replace(hour=10, minute=0)
        default_end = default_start + timedelta(hours=1)
        return render_template("rooms.html", rooms=rooms, search=search,
                               default_start=default_start.strftime("%Y-%m-%dT%H:%M"),
                               default_end=default_end.strftime("%Y-%m-%dT%H:%M"))

    @app.post("/employee/bookings")
    @roles_required("Employee")
    def employee_book():
        try:
            booking_id = booking.create_booking(
                g.current_user["id"], int(request.form.get("room_id", "0")),
                request.form.get("starts_at", ""), request.form.get("ends_at", ""),
            )
            flash(f"Booking #{booking_id} submitted for approval.", "success")
        except (booking.BookingError, ValueError) as exc:
            flash(str(exc) if isinstance(exc, booking.BookingError) else "Choose a valid room.", "error")
        return redirect(url_for("employee_bookings"))

    @app.route("/employee/bookings")
    @roles_required("Employee")
    def employee_bookings():
        rows = get_db().execute(
            """SELECT b.*, r.name AS room_name FROM bookings b JOIN rooms r ON r.id = b.room_id
               WHERE b.user_id = ? ORDER BY b.starts_at DESC""", (g.current_user["id"],)
        ).fetchall()
        return render_template("my_bookings.html", bookings=rows)

    @app.post("/employee/bookings/<int:booking_id>/cancel")
    @roles_required("Employee")
    def employee_cancel(booking_id):
        try:
            booking.cancel_booking(booking_id, g.current_user["id"])
            flash("Booking cancelled.", "success")
        except booking.BookingError as exc:
            flash(str(exc), "error")
        return redirect(url_for("employee_bookings"))

    @app.post("/employee/bookings/<int:booking_id>/reschedule")
    @roles_required("Employee")
    def employee_reschedule(booking_id):
        try:
            booking.reschedule_booking(booking_id, g.current_user["id"], request.form.get("starts_at", ""), request.form.get("ends_at", ""))
            flash("Pending booking rescheduled.", "success")
        except booking.BookingError as exc:
            flash(str(exc), "error")
        return redirect(url_for("employee_bookings"))

    @app.route("/approver/requests")
    @roles_required("Approver")
    def approver_requests():
        rows = get_db().execute(
            """SELECT b.*, r.name AS room_name, u.username FROM bookings b
               JOIN rooms r ON r.id = b.room_id JOIN users u ON u.id = b.user_id
               WHERE b.status = 'Pending' ORDER BY b.starts_at"""
        ).fetchall()
        return render_template("requests.html", bookings=rows)

    @app.post("/approver/requests/<int:booking_id>/decision")
    @roles_required("Approver")
    def approver_decide(booking_id):
        try:
            decision = request.form.get("decision", "")
            booking.decide_booking(booking_id, g.current_user["id"], decision)
            flash(f"Request {decision.lower()}.", "success")
        except booking.BookingError as exc:
            flash(str(exc), "error")
        return redirect(url_for("approver_requests"))

    @app.route("/admin/rooms", methods=["GET", "POST"])
    @roles_required("Administrator")
    def admin_rooms():
        db = get_db()
        if request.method == "POST":
            action = request.form.get("action", "create")
            name = request.form.get("name", "").strip()
            details = request.form.get("details", "").strip()
            try:
                capacity = int(request.form.get("capacity", "0"))
                if not name or capacity < 1:
                    raise ValueError
                if action == "update":
                    room_id = int(request.form.get("room_id", "0"))
                    cursor = db.execute(
                        "UPDATE rooms SET name = ?, capacity = ?, details = ? WHERE id = ? AND active = 1",
                        (name, capacity, details, room_id),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError
                    flash("Room updated.", "success")
                elif action == "create":
                    db.execute("INSERT INTO rooms(name, capacity, details) VALUES (?, ?, ?)", (name, capacity, details))
                    flash("Room added.", "success")
                else:
                    raise ValueError
                db.commit()
            except (ValueError, sqlite3.IntegrityError):
                db.rollback()
                flash("Enter a valid room name and capacity, and use a unique name.", "error")
            return redirect(url_for("admin_rooms"))
        rows = db.execute("SELECT * FROM rooms ORDER BY active DESC, name").fetchall()
        return render_template("admin_rooms.html", rooms=rows)

    @app.post("/admin/rooms/<int:room_id>/deactivate")
    @roles_required("Administrator")
    def admin_deactivate_room(room_id):
        db = get_db()
        cursor = db.execute("UPDATE rooms SET active = 0 WHERE id = ?", (room_id,))
        db.commit()
        flash("Room deactivated." if cursor.rowcount else "Room not found.", "success" if cursor.rowcount else "error")
        return redirect(url_for("admin_rooms"))

    @app.route("/admin/users", methods=["GET", "POST"])
    @roles_required("Administrator")
    def admin_users():
        db = get_db()
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            role = request.form.get("role", "")
            if not username or len(password) < 8 or role not in ("Employee", "Approver", "Administrator"):
                flash("Enter a username, password of at least 8 characters, and valid role.", "error")
            else:
                try:
                    db.execute("INSERT INTO users(username, password_hash, role) VALUES (?, ?, ?)",
                               (username, generate_password_hash(password), role))
                    db.commit()
                    flash("User added.", "success")
                except Exception:
                    db.rollback()
                    flash("That username is already in use.", "error")
            return redirect(url_for("admin_users"))
        rows = db.execute("SELECT id, username, role, active, created_at FROM users ORDER BY username").fetchall()
        return render_template("admin_users.html", users=rows)

    @app.post("/admin/users/<int:user_id>/deactivate")
    @roles_required("Administrator")
    def admin_deactivate_user(user_id):
        if user_id == g.current_user["id"]:
            flash("You cannot deactivate your own account.", "error")
            return redirect(url_for("admin_users"))
        db = get_db()
        cursor = db.execute("UPDATE users SET active = 0 WHERE id = ?", (user_id,))
        db.commit()
        flash("User deactivated." if cursor.rowcount else "User not found.", "success" if cursor.rowcount else "error")
        return redirect(url_for("admin_users"))

    @app.route("/admin/report")
    @roles_required("Administrator")
    def admin_report():
        db = get_db()
        rows = db.execute(
            """SELECT r.name, COUNT(b.id) AS total,
               SUM(CASE WHEN b.status='Pending' THEN 1 ELSE 0 END) AS pending,
               SUM(CASE WHEN b.status='Approved' THEN 1 ELSE 0 END) AS approved,
               SUM(CASE WHEN b.status='Rejected' THEN 1 ELSE 0 END) AS rejected,
               SUM(CASE WHEN b.status='Cancelled' THEN 1 ELSE 0 END) AS cancelled
               FROM rooms r LEFT JOIN bookings b ON b.room_id = r.id
               GROUP BY r.id ORDER BY r.name"""
        ).fetchall()
        bookings = db.execute(
            """SELECT b.id, b.starts_at, b.ends_at, b.status, r.name AS room_name, u.username
               FROM bookings b JOIN rooms r ON r.id = b.room_id JOIN users u ON u.id = b.user_id
               ORDER BY b.starts_at DESC, b.id DESC"""
        ).fetchall()
        return render_template("report.html", rows=rows, bookings=bookings)

    @app.cli.command("init-db")
    def init_db_cli():
        init_db()
        print("Database initialized.")

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("error.html", title="Access denied", message="This role cannot open that page."), 403

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", title="Bad request", message=getattr(error, "description", "Please check the submitted form.")), 400

    return app


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=os.environ.get("MRBS_DEBUG") == "1")
