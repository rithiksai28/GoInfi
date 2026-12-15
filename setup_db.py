import argparse
import csv
import json
import secrets
from pathlib import Path
from getpass import getpass
from werkzeug.security import generate_password_hash
from database import one, transaction
from workflow import submit, submit_payment, decide

ROOT = Path(__file__).resolve().parent


def setup(action):
    if action == "admin":
        email = input("Administrator email: ").strip().lower()
        password = getpass("Password (12 or more characters): ")
        if "@" not in email or len(password) < 12 or password != getpass("Confirm password: "):
            raise ValueError("Check email and both password entries.")
        # A human entering credentials must not hold the fleet allocation lock.
        with transaction() as db:
            db.execute(
                "INSERT INTO users(name,email,password_hash,role) VALUES(%s,%s,%s,'Administrator')",
                ("Transport administrator", email, generate_password_hash(password)),
            )
        return
    with transaction(lock=action != "init") as db:
        if action == "init":
            for statement in (ROOT / "schema.sql").read_text().split(";"):
                if statement.strip():
                    db.execute(statement)
        elif action == "routes":
            for number, route in enumerate(
                json.loads((ROOT / "data/college_routes.json").read_text()), 1
            ):
                if one(db, "SELECT id FROM routes WHERE source_number=%s", (number,)):
                    continue
                db.execute(
                    "INSERT INTO routes(name,description,arrival,source_number) VALUES(%s,%s,%s,%s)",
                    (route["name"], route["description"], route["arrival"], number),
                )
                route_id = db.lastrowid
                db.executemany(
                    "INSERT INTO boarding_points(route_id,seq,name,pickup) VALUES(%s,%s,%s,%s)",
                    [
                        (route_id, i, s["name"], s["pickup"])
                        for i, s in enumerate(route["stops"], 1)
                    ],
                )
        elif action == "demo":
            db.execute(
                "SELECT id,source_number FROM routes WHERE source_number IS NOT NULL AND bus_id IS NULL AND fee IS NULL"
            )
            for route in db.fetchall():
                number = route["source_number"]
                db.execute(
                    "INSERT INTO buses(identifier,capacity) VALUES(%s,%s)",
                    (f"EXPO-{number:02}", 32 + number % 4 * 4),
                )
                db.execute(
                    "UPDATE routes SET bus_id=%s,fee=%s WHERE id=%s",
                    (db.lastrowid, 12000 + number % 5 * 500, route["id"]),
                )
        elif action == "students":
            import os

            if os.getenv("PRODUCTION") == "1":
                raise ValueError("Fictional allocations are available in development only.")
            admin = one(db, "SELECT id FROM users WHERE role='Administrator' ORDER BY id LIMIT 1")
            if not admin:
                raise ValueError("Create an administrator before seeding fictional students.")
            for number, name in enumerate(["Asha Example", "Dev Example", "Leela Example"], 1):
                email = f"expo.student{number}@example.test"
                if one(db, "SELECT id FROM users WHERE email=%s", (email,)):
                    continue
                route = one(
                    db,
                    "SELECT r.id,s.id AS point,r.fee FROM fleet r JOIN boarding_points s ON s.route_id=r.id WHERE r.source_number=%s AND r.bus_enabled AND s.seq=1",
                    (number,),
                )
                if not route:
                    raise ValueError(
                        "Import the college routes and configure demonstration buses first."
                    )
                db.execute(
                    "INSERT INTO users(name,email,role,password_hash,roll,department,academic_year) VALUES(%s,%s,'Student',%s,%s,'Computer Science',2)",
                    (
                        name,
                        email,
                        generate_password_hash(secrets.token_urlsafe(32)),
                        f"EXPO-{number:03}",
                    ),
                )
                student_id = db.lastrowid
                submit(db, student_id, "Application", route["id"], route["point"], None)
                request_id = db.lastrowid
                if number <= 2:
                    submit_payment(db, student_id, request_id, f"EXPO-RECEIPT-{number}")
                    decide(
                        db,
                        admin["id"],
                        request_id,
                        "verify",
                        {},
                    )
                if number == 1:
                    decide(db, admin["id"], request_id, "approve", {})
        elif action == "gtfs":
            with next((ROOT / "datasets").glob("stops*.txt")).open(
                encoding="utf-8-sig", newline=""
            ) as file:
                for stop in csv.DictReader(file):
                    db.execute(
                        "INSERT INTO reference_stops VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE name=VALUES(name)",
                        (
                            stop["stop_id"],
                            stop["stop_name"],
                            stop["stop_lat"] or None,
                            stop["stop_lon"] or None,
                        ),
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "routes", "admin", "demo", "students", "gtfs"])
    setup(parser.parse_args().action)
