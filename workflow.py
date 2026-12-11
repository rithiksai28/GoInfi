import os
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
        "Awaiting payment" if fee or kind in ("Application", "Renewal") else "Awaiting approval"
    )
    db.execute(
        "INSERT INTO requests(student_id,kind,pass_id,route_id,point_id,original_route_id,required_fee,status) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
        (student, kind, pass_id, route_id, point_id, original, fee, status),
    )


def decide(db, actor, request_id, action, form):
    item = one(db, "SELECT * FROM requests WHERE id=%s", (request_id,))
    require(item and item["status"] in PENDING, "This request is already closed or unavailable.")
    if action == "verify":
        require(item["status"] == "Awaiting payment", "Payment is already settled.")
        amount = money(form.get("amount"))
        receipt = form.get("receipt", "").strip()
        require(
            amount == item["required_fee"] and 0 < len(receipt) <= 100,
            "Enter the exact required fee and a receipt reference.",
        )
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
        require(item["status"] == "Awaiting approval", "Verify the payment first.")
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
