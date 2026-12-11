"""Run with DB_NAME=goinfi_test and credentials scoped to that database."""

import io
import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from app import app
from database import transaction, one, rows
from setup_db import setup
from workflow import submit, decide
from werkzeug.security import generate_password_hash


class TransportAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("DB_NAME") != "goinfi_test" or os.getenv("PRODUCTION") == "1":
            raise RuntimeError("Tests require goinfi_test in development mode.")
        setup("init")
        setup("routes")
        setup("demo")

    def setUp(self):
        self.tag = secrets.token_hex(5)
        self.password = secrets.token_urlsafe(18)
        self.client = app.test_client()
        self.data = dict(
            name="Fictional Student",
            email=self.tag + "@example.test",
            roll=self.tag,
            department="CSE",
            academic_year="2",
            password=self.password,
            confirm=self.password,
        )
        self.client.get("/register")
        self.assertEqual(self.post("/register", self.data).status_code, 302)
        with transaction(True) as db:
            self.uid = one(db, "SELECT id FROM users WHERE email=%s", (self.data["email"],))["id"]
            self.admin_mail = "desk" + self.data["email"]
            db.execute(
                "INSERT INTO users(name,email,role,password_hash) VALUES('Test administrator',%s,'Administrator',%s)",
                (self.admin_mail, generate_password_hash(self.password)),
            )
            self.admin = db.lastrowid
            self.routes = []
            for i in range(2):
                name = f"{self.tag}-{i}"
                db.execute("INSERT INTO buses(identifier,capacity) VALUES(%s,1)", (name,))
                db.execute(
                    "INSERT INTO routes(name,description,arrival,bus_id,fee) VALUES(%s,'Test','08:40',%s,%s)",
                    (name, db.lastrowid, 100 + i * 50),
                )
                rid = db.lastrowid
                db.execute(
                    "INSERT INTO boarding_points(route_id,name,seq,pickup) VALUES(%s,'Test point',1,'07:15')",
                    (rid,),
                )
                self.routes.append((rid, db.lastrowid))
        self.login(self.data["email"])

    def post(self, path, data):
        with self.client.session_transaction() as state:
            token = state["csrf"]
        return self.client.post(path, data=dict(data, csrf=token))

    def login(self, email):
        response = self.post("/login", dict(email=email, password=self.password))
        self.assertEqual(response.status_code, 302, response.data)

    def pending(self, uid=None, kind="Application", pid=None, route=0):
        with transaction(True) as db:
            submit(db, uid or self.uid, kind, *self.routes[route], pid)
            return db.lastrowid

    def review(self, qid, action):
        with transaction(True) as db:
            item = one(db, "SELECT required_fee FROM requests WHERE id=%s", (qid,))
            decide(
                db,
                self.admin,
                qid,
                action,
                dict(
                    amount=str(item["required_fee"]),
                    receipt=secrets.token_hex(10),
                    reason="Test decision",
                ),
            )

    def allocation(self):
        qid = self.pending()
        self.review(qid, "verify")
        self.review(qid, "approve")
        with transaction() as db:
            return one(db, "SELECT pass_id FROM requests WHERE id=%s", (qid,))["pass_id"]

    def test_auth_and_validation(self):
        self.assertEqual(self.client.get("/fleet").status_code, 403)
        self.assertEqual(
            self.post("/register", dict(self.data, roll="new" + self.tag)).status_code, 400
        )
        self.assertEqual(
            self.post("/register", dict(self.data, email="new" + self.data["email"])).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/profile", data=dict(email="a@example.test")).status_code, 400
        )
        self.assertEqual(self.post("/profile", dict(email="bad")).status_code, 400)
        self.assertEqual(
            self.post(
                "/requests",
                dict(kind="Application", route_id=self.routes[0][0], point_id=self.routes[1][1]),
            ).status_code,
            400,
        )
        self.login(self.admin_mail)
        for path in ["/", "/fleet", "/requests", "/reports", "/passes"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_import(self):
        schedule = json.loads(Path("data/college_routes.json").read_text())
        self.assertEqual(
            [len(r["stops"]) for r in schedule],
            [12, 9, 15, 8, 8, 13, 11, 15, 16, 12, 23, 9, 6, 6, 8, 3],
        )
        with transaction() as db:
            for i, route in enumerate(schedule, 1):
                imported = rows(
                    db,
                    "SELECT s.name,TIME_FORMAT(s.pickup,'%H:%i') AS pickup FROM boarding_points s JOIN routes r ON r.id=s.route_id WHERE r.source_number=%s ORDER BY s.seq",
                    (i,),
                )
                self.assertEqual(imported, route["stops"])

    def test_student_and_admin_journey(self):
        rid, sid = self.routes[0]
        self.assertEqual(
            self.post(
                "/requests", dict(kind="Application", route_id=rid, point_id=sid)
            ).status_code,
            302,
        )
        with transaction() as db:
            qid = one(db, "SELECT id FROM requests WHERE student_id=%s", (self.uid,))["id"]
        with self.assertRaises(ValueError):
            self.pending()
        with self.assertRaises(ValueError):
            self.review(qid, "approve")
        self.review(qid, "verify")
        self.review(qid, "approve")
        for path in ["/", "/routes", "/routes/" + str(rid), "/requests", "/profile", "/passes"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertIn(b"GP-", self.client.get("/passes").data)
        with transaction() as db:
            pid = one(db, "SELECT pass_id FROM requests WHERE id=%s", (qid,))["pass_id"]
        with transaction(True) as db:
            db.execute(
                "UPDATE passes SET expires=DATE_SUB(CURRENT_DATE,INTERVAL 1 DAY) WHERE id=%s",
                (pid,),
            )
            self.assertEqual(
                one(db, "SELECT occupied FROM fleet WHERE id=%s", (rid,))["occupied"], 0
            )
        renewal = self.pending(kind="Renewal", pid=pid)
        with self.assertRaises(ValueError):
            self.pending(kind="Cancellation", pid=pid)
        self.review(renewal, "verify")
        self.review(renewal, "approve")
        change = self.pending(kind="Route change", pid=pid, route=1)
        self.review(change, "verify")
        self.review(change, "approve")
        cancel = self.pending(kind="Cancellation", pid=pid)
        self.review(cancel, "approve")
        with transaction() as db:
            self.assertTrue(
                one(db, "SELECT cancelled FROM passes WHERE id=%s", (pid,))["cancelled"]
            )
            self.assertEqual(
                one(db, "SELECT occupied FROM fleet WHERE id=%s", (self.routes[1][0],))["occupied"],
                0,
            )

    def second_student(self):
        with transaction() as db:
            db.execute(
                "INSERT INTO users(name,email,password_hash,role) VALUES('Other student',%s,%s,'Student')",
                ("other" + self.data["email"], generate_password_hash(self.password)),
            )
            return db.lastrowid

    def test_full_destination(self):
        pid = self.allocation()
        uid = self.second_student()
        other = self.pending(uid=uid, route=1)
        self.review(other, "verify")
        self.review(other, "approve")
        change = self.pending(kind="Route change", pid=pid, route=1)
        self.review(change, "verify")
        with self.assertRaisesRegex(ValueError, "full"):
            self.review(change, "approve")
        with transaction() as db:
            self.assertEqual(
                one(db, "SELECT route_id FROM passes WHERE id=%s", (pid,))["route_id"],
                self.routes[0][0],
            )
            self.assertTrue(one(db, "SELECT receipt FROM payments WHERE request_id=%s", (change,)))
        self.login("other" + self.data["email"])
        self.assertNotIn(b"Fictional Student", self.client.get("/passes").data)
        self.assertEqual(
            self.post("/requests", dict(kind="Cancellation", pass_id=pid)).status_code, 400
        )

    def test_concurrent_final_seat(self):
        ids = [self.pending(), self.pending(uid=self.second_student())]
        for qid in ids:
            self.review(qid, "verify")

        def allocate(qid):
            try:
                self.review(qid, "approve")
                return "Approved"
            except ValueError as error:
                self.assertIn("full", str(error))
                return "Waiting"

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(allocate, ids), ["Approved", "Waiting"])
        with transaction() as db:
            self.assertEqual(
                one(db, "SELECT occupied FROM fleet WHERE id=%s", (self.routes[0][0],))["occupied"],
                1,
            )

    def test_exports(self):
        from reports import REPORTS
        from openpyxl import load_workbook

        self.allocation()
        self.login(self.admin_mail)
        for name in REPORTS:
            csv = self.client.get("/reports", query_string=dict(name=name, format="csv"))
            self.assertEqual(csv.status_code, 200, name)
            excel = self.client.get("/reports", query_string=dict(name=name, format="xlsx"))
            self.assertEqual(excel.status_code, 200, name)
            workbook = load_workbook(io.BytesIO(excel.data), read_only=True)
            self.assertGreater(workbook.active.max_column, 1)

    def test_fleet_edits_and_rejection(self):
        rid, sid = self.routes[0]
        qid = self.pending()
        self.login(self.admin_mail)
        self.assertEqual(
            self.post(f"/review/{qid}/verify", dict(amount="99", receipt=self.tag)).status_code, 400
        )
        self.assertEqual(
            self.post(f"/review/{qid}/reject", dict(reason="Requested by student")).status_code, 302
        )
        self.assertEqual(self.post(f"/review/{qid}/approve", {}).status_code, 400)
        response = self.post(
            "/fleet",
            dict(kind="point", route_id=rid, id=sid, name="Updated pickup", seq=2, pickup="07:30"),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"Updated pickup", self.client.get(f"/routes/{rid}").data)
        pid = self.allocation()
        with transaction() as db:
            bus = one(db, "SELECT bus_id FROM routes WHERE id=%s", (rid,))["bus_id"]
        self.assertEqual(
            self.post(
                "/fleet", dict(kind="bus", id=bus, identifier=self.tag, capacity=1)
            ).status_code,
            400,
        )
        with transaction() as db:
            self.assertEqual(
                one(db, "SELECT occupied FROM fleet WHERE id=%s", (rid,))["occupied"], 1
            )
        self.assertIn(b"Verified", self.client.get("/requests?payment=Verified").data)
        self.assertIn(f"GP-{pid:06}".encode(), self.client.get("/passes?q=" + self.tag).data)

    def test_withdrawal_and_profile(self):
        qid = self.pending()
        self.assertEqual(self.post("/requests", dict(kind="Withdraw", id=qid)).status_code, 302)
        self.assertIn(b"Withdrawn", self.client.get("/requests").data)
        self.assertEqual(
            self.post(
                "/profile", dict(email="updated" + self.data["email"], role="Administrator")
            ).status_code,
            302,
        )
        self.assertEqual(self.client.get("/fleet").status_code, 403)
        self.assertEqual(self.client.post("/requests", data={"csrf": "\u2603"}).status_code, 400)
        path = "/routes?q=%27%20OR%201%3D1"
        self.assertIn(b"No routes match", self.client.get(path).data)
