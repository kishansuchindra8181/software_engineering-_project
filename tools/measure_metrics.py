"""Reproducible local route benchmark with a 1,000-row demo booking dataset."""

from __future__ import annotations

import json
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from database import get_db, init_db  # noqa: E402


def percentile95(samples: list[float]) -> float:
    ordered = sorted(samples)
    return ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)]


def main() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        app = create_app({
            "TESTING": True,
            "SECRET_KEY": "metrics-only-secret",
            "DATABASE": str(Path(temp_dir) / "metrics.sqlite3"),
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": "metrics-admin-pass",
        })
        with app.app_context():
            init_db()
            db = get_db()
            user_id = db.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
            db.execute(
                "INSERT INTO users(username, password_hash, role) VALUES ('benchmark-employee', 'not-used', 'Employee')"
            )
            employee_id = db.execute("SELECT id FROM users WHERE username = 'benchmark-employee'").fetchone()[0]
            room_ids = [row[0] for row in db.execute("SELECT id FROM rooms ORDER BY id")]
            anchor = (datetime.now() + timedelta(days=1)).replace(second=0, microsecond=0)
            records = []
            for index in range(1000):
                start = anchor + timedelta(days=index % 30, hours=8 + (index // 30) % 9)
                end = start + timedelta(minutes=30)
                status = ("Pending", "Approved", "Rejected", "Cancelled")[index % 4]
                records.append((user_id, room_ids[index % len(room_ids)],
                                start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"), status))
            db.executemany(
                "INSERT INTO bookings(user_id, room_id, starts_at, ends_at, status) VALUES (?, ?, ?, ?, ?)",
                records,
            )
            db.commit()

        search_client = app.test_client()
        report_client = app.test_client()
        with search_client.session_transaction() as session:
            session["user_id"] = employee_id
        with report_client.session_transaction() as session:
            session["user_id"] = user_id
        query_time = anchor + timedelta(days=29, hours=10)
        search_path = "/employee/rooms?starts_at={}&ends_at={}&capacity=1".format(
            query_time.isoformat(timespec="minutes"),
            (query_time + timedelta(hours=1)).isoformat(timespec="minutes"),
        )

        for _ in range(25):
            search_client.get(search_path)
            report_client.get("/admin/report")

        search_samples = []
        report_samples = []
        for _ in range(250):
            started = time.perf_counter()
            response = search_client.get(search_path)
            search_samples.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200

            started = time.perf_counter()
            response = report_client.get("/admin/report")
            report_samples.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200

        print(json.dumps({
            "python": platform.python_version(),
            "platform": platform.platform(),
            "dataset_bookings": 1000,
            "samples_per_route": 250,
            "search_p95_ms": round(percentile95(search_samples), 3),
            "report_p95_ms": round(percentile95(report_samples), 3),
        }, indent=2))


if __name__ == "__main__":
    main()
