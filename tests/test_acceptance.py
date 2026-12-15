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
from workflow import submit, submit_payment, decide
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
            if action == "verify":
                owner = one(db, "SELECT student_id FROM requests WHERE id=%s", (qid,))
                submit_payment(db, owner["student_id"], qid, secrets.token_hex(10))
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
        with transaction(True) as db:
            submit_payment(db, self.uid, renewal, self.tag + "renewal")
        self.login(self.admin_mail)
        self.assertEqual(self.post(f"/review/{renewal}/verify-approve", {}).status_code, 302)
        change = self.pending(kind="Route change", pid=pid, route=1)
        with transaction(True) as db:
            submit_payment(db, self.uid, change, self.tag + "change")
        self.login(self.admin_mail)
        self.assertEqual(self.post(f"/review/{change}/verify-approve", {}).status_code, 302)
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

    def test_demonstration_payment_review(self):
        qid = self.pending()
        path = f"/requests/{qid}/payment"
        self.assertIn("100.00", self.client.get(path).get_data(as_text=True))
        other = self.pending(uid=self.second_student())
        self.assertEqual(self.client.get(f"/requests/{other}/payment").status_code, 404)
        self.assertEqual(self.post(f"/requests/{other}/payment", dict(reference=self.tag)).status_code, 404)
        for attempt in ("first", "second"):
            ref = self.tag + attempt
            self.assertEqual(self.post(path, dict(reference=ref, amount="1")).status_code, 302)
            self.assertEqual(self.post(path, dict(reference=ref)).status_code, 400)
            self.assertEqual(self.post(f"/review/{qid}/verify", {}).status_code, 403)
            self.login(self.admin_mail)
            report = self.client.get("/reports?name=Payment+status").get_data(as_text=True)
            self.assertIn(ref, report)
            self.assertIn("Reference submitted", report)
            self.assertEqual(self.post(f"/review/{qid}/approve", {}).status_code, 400)
            action = "reject-payment" if attempt == "first" else "verify-approve"
            self.assertEqual(self.post(f"/review/{qid}/{action}", {}).status_code, 302)
            self.login(self.data["email"])
        self.assertEqual(self.post(path, dict(reference=self.tag)).status_code, 400)
        with transaction() as db:
            record = one(db, "SELECT * FROM payments WHERE request_id=%s", (qid,))
            self.assertEqual(record["amount"], 100)
            self.assertEqual(record["receipt"], self.tag + "second")
            self.assertEqual(record["verifier"], self.admin)
        self.login(self.admin_mail)
        self.assertEqual(self.post(f"/review/{qid}/verify-approve", {}).status_code, 400)
        for records in self.report_exports("Payment status"):
            entry = next(row for row in records if int(row["request_id"]) == qid)
            self.assertEqual((entry["submission_status"],entry["payment"],entry["request_status"]),
                             ("Verified","Verified","Approved"))

    def test_legacy_verified_and_zero_fee(self):
        qid = self.pending()
        with transaction(True) as db:
            db.execute("UPDATE requests SET status='Awaiting approval' WHERE id=%s", (qid,))
        with self.assertRaises(ValueError):
            self.review(qid, "approve")
        with transaction(True) as db:
            db.execute("INSERT INTO payments(request_id,amount,receipt,verifier) VALUES(%s,100,%s,%s)",
                       (qid, self.tag, self.admin))
        self.review(qid, "approve")
        with transaction(True) as db:
            db.execute("UPDATE routes SET fee=0 WHERE id=%s", (self.routes[1][0],))
        free = self.pending(uid=self.second_student(), route=1)
        self.review(free, "approve")
        with transaction() as db:
            self.assertIsNone(one(db, "SELECT receipt FROM payments WHERE request_id=%s", (free,)))

    def report_exports(self, name):
        import csv
        from openpyxl import load_workbook

        def download(fmt):
            response = self.client.get("/reports", query_string={"name": name, "format": fmt})
            self.assertEqual(response.status_code, 200)
            return response.data

        yield list(csv.DictReader(io.StringIO(download("csv").decode("utf-8-sig"))))
        book = load_workbook(io.BytesIO(download("xlsx")), read_only=True)
        records = iter(book.active.values)
        columns = next(records)
        yield [dict(zip(columns, values)) for values in records]
        book.close()

    def test_route_demand_calculations_and_exports(self):
        pid = self.allocation()
        change = self.pending(kind="Route change", pid=pid, route=1)
        self.review(change, "reject")
        self.pending(kind="Route change", pid=pid, route=1)
        applicant = self.pending(uid=self.second_student(), route=1)
        # Historical imports can contain duplicate open applications.
        with transaction() as db:
            db.execute("INSERT INTO requests(student_id,kind,route_id,point_id,required_fee,status) "
                       "SELECT student_id,kind,route_id,point_id,required_fee,status FROM requests WHERE id=%s",
                       (applicant,))
        self.login(self.admin_mail)
        for records in self.report_exports("Route demand"):
            by_route = {row["route"]: row for row in records}
            destination = by_route[self.tag + "-1"]
            self.assertEqual([int(destination[k]) for k in ("current_demand","pending_requests",
                             "active_passengers","operating_capacity","available_seats")], [2,3,0,1,1])
            source = by_route[self.tag + "-0"]
            self.assertEqual(int(source["current_demand"]), 0)
            self.assertEqual(int(source["active_passengers"]), 1)
            self.assertEqual(source["capacity_state"], "Full")

    def test_renewal_calculations_and_exports(self):
        pid = self.allocation()
        self.login(self.admin_mail)
        for days, state in [(31, "Active"), (30, "Expiring"), (0, "Expiring"), (-1, "Expired")]:
            with transaction() as db:
                db.execute("UPDATE passes SET valid_from=CURRENT_DATE-INTERVAL 60 DAY, "
                           "expires=CURRENT_DATE+INTERVAL %s DAY WHERE id=%s", (days,pid))
            if days == 0:
                previous = self.pending(kind="Renewal",pid=pid)
                self.review(previous,"reject")
                latest = self.pending(kind="Renewal",pid=pid)
            for records in self.report_exports("Renewals"):
                matches = [r for r in records if int(r["pass_id"]) == pid]
                self.assertEqual(len(matches), 1)
                row = matches[0]
                self.assertEqual((int(row["days_to_expiry"]),row["pass_state"]), (days,state))
                if days <= 0:
                    self.assertEqual(int(row["renewal_request"]),latest)
                    self.assertEqual(row["renewal_status"],"Awaiting payment")
                else:
                    self.assertFalse(row["renewal_request"])

    def test_combined_final_seat(self):
        applicants = [self.uid, self.second_student()]
        requests = [self.pending(uid=student) for student in applicants]
        with transaction(True) as db:
            for student, rid in zip(applicants, requests):
                submit_payment(db, student, rid, self.tag + str(rid))

        def approve(rid):
            client = app.test_client()
            with client.session_transaction() as session:
                session.update(user=self.admin, csrf=self.tag)
            return client.post(f"/review/{rid}/verify-approve", data={"csrf": self.tag}).status_code

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(approve, requests))
        self.assertCountEqual(results, [302, 400])
        for rid, status in zip(requests, results):
            approved = status == 302
            with transaction() as db:
                row = one(db, "SELECT q.status,q.pass_id,s.status AS submission,p.request_id AS payment "
                          "FROM requests q JOIN payment_submissions s ON s.request_id=q.id "
                          "LEFT JOIN payments p ON p.request_id=q.id WHERE q.id=%s", (rid,))
                events = rows(db, "SELECT action FROM audit_logs WHERE actor=%s AND record_id=%s ORDER BY id",
                              (self.admin,rid))
                self.assertEqual([e["action"] for e in events], ["verify","approve"] if approved else [])
                self.assertEqual(row["status"], "Approved" if approved else "Awaiting payment")
                self.assertEqual(row["submission"], "Verified" if approved else "Pending")
                self.assertEqual(bool(row["payment"]),approved)
                self.assertEqual(bool(row["pass_id"]),approved)
            if approved:
                self.assertEqual(approve(rid),400)

    def test_registration_feedback(self):
        response = self.post("/register", dict(self.data, password="tiny123", confirm="unequal"))
        self.assertEqual(response.status_code,400)
        self.assertIn(b"Passwords do not match",response.data)
        self.assertIn(b"10 to 200",response.data)
        for key in ("name","department","academic_year","roll","email"):
            self.assertIn(f'value="{self.data[key]}"'.encode(), response.data)
        for secret in (b"tiny123",b"unequal"):
            self.assertNotIn(secret,response.data)
        duplicate = self.post("/register",self.data)
        self.assertIn(b"Email address is already registered",duplicate.data)
        self.assertIn(b"Roll number is already registered",duplicate.data)
