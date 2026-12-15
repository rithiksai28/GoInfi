import os
import re
from decimal import Decimal, InvalidOperation
from database import one

PENDING = ("Awaiting payment", "Awaiting approval")
ACTIVE = "NOT cancelled AND CURRENT_DATE BETWEEN valid_from AND expires"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def money(value):
    try:
        result = Decimal(value)
        require(
            result.is_finite()
            and 0 <= result <= 99999999
            and result == result.quantize(Decimal(".01")),
            "Enter a valid amount with at most two decimal places.",
        )
        return result
    except (InvalidOperation, TypeError):
        raise ValueError("Enter a valid amount.")


def destination(db, route_id, point_id):
    route = one(
        db,
        "SELECT f.* FROM fleet f JOIN boarding_points s ON s.route_id=f.id WHERE f.id=%s AND s.id=%s",
        (route_id, point_id),
    )
    require(
        route and route["enabled"] and route["bus_enabled"] and route["fee"] is not None,
        "Choose a boarding point on an operational route.",
    )
    return route


def submit(db, student, kind, route_id, point_id, pass_id):
    require(kind in ("Application", "Renewal", "Cancellation", "Route change"), "Unknown request.")
    require(
        not one(
            db,
            "SELECT id FROM requests WHERE student_id=%s AND status IN ('Awaiting approval','Awaiting payment')",
            (student,),
        ),
        "Resolve your open request first.",
    )
    active = one(db, f"SELECT id FROM passes WHERE student_id=%s AND {ACTIVE}", (student,))
    original = None
    if kind == "Application":
        require(not active, "You already have an active pass.")
        pass_id = None
    else:
        current = one(
            db,
            "SELECT * FROM passes WHERE student_id=%s AND id=%s AND NOT cancelled",
            (student, pass_id),
        )
        require(
            current and (not active or active["id"] == current["id"]), "Choose your current pass."
        )
        original = current["route_id"]
        if kind == "Route change":
            require(
                active and str(route_id or "").isdigit() and original != int(route_id),
                "Choose a different route for an active pass.",
            )
        else:
            route_id, point_id = original, current["point_id"]
    if kind == "Cancellation":
        fee = 0
    else:
        route = destination(db, route_id, point_id)
        fee = route["fee"]
        if kind == "Route change":
            fee = max(0, fee - one(db, "SELECT fee FROM routes WHERE id=%s", (original,))["fee"])
    status = (
        "Awaiting payment" if fee else "Awaiting approval"
    )
    db.execute(
        "INSERT INTO requests(student_id,kind,pass_id,route_id,point_id,original_route_id,required_fee,status) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
        (student, kind, pass_id, route_id, point_id, original, fee, status),
    )


def submit_payment(db, student, request_id, reference):
    item = one(db, "SELECT * FROM requests WHERE id=%s AND student_id=%s", (request_id, student))
    require(item and item["status"] == "Awaiting payment" and item["required_fee"] > 0,
            "This request cannot accept payment details.")
    reference = reference.strip()
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,99}", reference),
            "Use 3 to 100 letters, numbers, dots, underscores or hyphens.")
    require(not one(db, "SELECT id FROM payment_submissions WHERE request_id=%s AND status<>'Rejected'", (request_id,)),
            "Payment details have already been submitted.")
    require(not one(db, "SELECT request_id FROM payments WHERE receipt=%s OR request_id=%s", (reference, request_id)),
            "Payment already recorded or reference already used.")
    db.execute("INSERT INTO payment_submissions(request_id,reference,amount) VALUES(%s,%s,%s)",
               (request_id, reference, item["required_fee"]))


def decide(db, actor, request_id, action, form):
    item = one(db, "SELECT * FROM requests WHERE id=%s", (request_id,))
    require(item and item["status"] in PENDING, "This request is already closed or unavailable.")
    if action in ("verify", "reject-payment"):
        require(item["status"] == "Awaiting payment", "Payment review is closed.")
        submission = one(db, "SELECT * FROM payment_submissions WHERE request_id=%s AND status='Pending'", (request_id,))
        require(submission and submission["amount"] == item["required_fee"], "No matching pending submission.")
        db.execute("UPDATE payment_submissions SET status=%s,reviewed_by=%s,reviewed_at=NOW() WHERE id=%s",
                   ("Verified" if action == "verify" else "Rejected", actor, submission["id"]))
        if action == "reject-payment":
            return
        amount, receipt = submission["amount"], submission["reference"]
        db.execute(
            "INSERT INTO payments(request_id,amount,receipt,verifier) VALUES(%s,%s,%s,%s)",
            (request_id, amount, receipt, actor),
        )
        db.execute("UPDATE requests SET status='Awaiting approval' WHERE id=%s", (request_id,))
        return
    require(action in ("approve", "reject"), "Unknown decision.")
    reason = form.get("reason", "").strip()
    if action == "reject":
        require(0 < len(reason) <= 255, "Give a short reason for rejection.")
    else:
        require(item["status"] == "Awaiting approval" or item["required_fee"] == 0, "Verify the payment first.")
        if item["required_fee"] > 0:
            require(one(db, "SELECT request_id FROM payments WHERE request_id=%s AND amount=%s",
                        (request_id, item["required_fee"])), "Verified payment required.")
        kind = item["kind"]
        pid = item["pass_id"]
        if kind != "Cancellation":
            route = destination(db, item["route_id"], item["point_id"])
            active = one(
                db, f"SELECT * FROM passes WHERE student_id=%s AND {ACTIVE}", (item["student_id"],)
            )
            require(not active or active["id"] == pid, "Another pass already reserves a seat.")
            if not active or active["route_id"] != route["id"]:
                require(
                    route["occupied"] < route["capacity"],
                    "Destination bus is full. Payment and existing allocation are preserved.",
                )
        days = int(os.getenv("PASS_DAYS", "180"))
        require(days > 0, "Pass validity configuration must be positive.")
        if kind == "Application":
            db.execute(
                "INSERT INTO passes(student_id,route_id,point_id,issued,valid_from,expires) VALUES(%s,%s,%s,CURRENT_DATE,CURRENT_DATE,DATE_ADD(CURRENT_DATE,INTERVAL %s DAY))",
                (item["student_id"], route["id"], item["point_id"], days - 1),
            )
            db.execute("UPDATE requests SET pass_id=%s WHERE id=%s", (db.lastrowid, request_id))
        elif kind == "Renewal":
            db.execute(
                "UPDATE passes SET valid_from=IF(expires<CURRENT_DATE,CURRENT_DATE,valid_from),expires=DATE_ADD(GREATEST(expires,DATE_SUB(CURRENT_DATE,INTERVAL 1 DAY)),INTERVAL %s DAY) WHERE id=%s AND NOT cancelled",
                (days, pid),
            )
        elif kind == "Cancellation":
            db.execute("UPDATE passes SET cancelled=TRUE WHERE id=%s", (pid,))
        else:
            require(active, "Pass expired before review. Request renewal first.")
            db.execute(
                "UPDATE passes SET route_id=%s,point_id=%s WHERE id=%s",
                (route["id"], item["point_id"], pid),
            )
    db.execute(
        "UPDATE requests SET status=%s,decision=%s,decided_by=%s,decided_at=NOW() WHERE id=%s",
        ("Approved" if action == "approve" else "Rejected", reason, actor, request_id),
    )
