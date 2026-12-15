import hashlib
import io
import os
import re
import secrets
from datetime import timedelta
from functools import wraps
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from database import transaction, rows, one, production, connection_options
from workflow import decide, submit, submit_payment, require, money
from reports import REQUESTS, PASSES, REPORTS

app = Flask(__name__, static_folder="public/static", static_url_path="/static")
if production():
    connection_options()  # Validate configuration without opening a database connection.
    if app.debug:
        raise RuntimeError("Disable Flask debug mode for hosted deployments.")
    if not 1 <= int(os.getenv("PASS_DAYS", "180")) <= 36500:
        raise RuntimeError("PASS_DAYS must be between 1 and 36500.")
    if not 1 <= int(os.getenv("CAPACITY_WARNING", "80")) <= 100:
        raise RuntimeError("CAPACITY_WARNING must be between 1 and 100.")
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=production(),
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=65536,
)
if len(app.secret_key) < 32:
    raise RuntimeError("Configure a random SECRET_KEY of at least 32 characters.")


@app.template_filter("hm")
def hhmm(value):
    if value is None:
        return ""
    return ":".join(str(value).split(":")[:2]).zfill(5)


@app.template_filter("clock")
def clock_time(value):
    if value is None:
        return "—"
    hour, minute = hhmm(value).split(":")
    return f"{int(hour)%12 or 12}:{minute} {'AM' if int(hour)<12 else 'PM'}"


@app.template_filter("rupees")
def rupees(value):
    return "Unconfigured" if value is None else f"₹{value:,.2f}"


@app.before_request
def identify():
    if request.endpoint == "static":
        return
    session.setdefault("csrf", secrets.token_urlsafe(32))
    if request.method == "POST" and not secrets.compare_digest(
        session["csrf"].encode(), request.form.get("csrf", "").encode()
    ):
        abort(400)
    g.user = None
    if session.get("user"):
        with transaction() as db:
            g.user = one(
                db,
                "SELECT id,name,email,role,roll,department,academic_year FROM users WHERE id=%s",
                (session["user"],),
            )


@app.after_request
def private_pages(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def protected(role=None):
    def wrap(fn):
        @wraps(fn)
        def checked(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            if role and g.user["role"] != role:
                abort(403)
            return fn(*args, **kwargs)

        return checked

    return wrap


def field(name, limit=100):
    value = request.form.get(name, "").strip()
    require(0 < len(value) <= limit, "Check the " + name.replace("_", " ") + " field.")
    return value


def positive_integer(name, maximum):
    text = field(name)
    require(
        text.isascii() and text.isdigit(),
        "Enter a whole number for " + name.replace("_", " ") + ".",
    )
    value = int(text)
    require(
        1 <= value <= maximum,
        f"Enter a value from 1 to {maximum} for " + name.replace("_", " ") + ".",
    )
    return value


def time_field(name):
    value = field(name)
    require(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value), "Enter a valid 24-hour time.")
    return value


def email():
    value = field("email", 254).lower()
    require(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value), "Enter a valid email address.")
    return value


def page_rows(db, query, values):
    page = max(1, min(request.args.get("page", 1, type=int), 1000000))
    batch = rows(db, query + " LIMIT 31 OFFSET %s", tuple(values) + ((page - 1) * 30,))
    return batch[:30], page, len(batch) > 30


@app.errorhandler(ValueError)
@app.errorhandler(IntegrityError)
def invalid(error):
    message = (
        "That value already exists or conflicts with a linked record."
        if isinstance(error, IntegrityError)
        else str(error)
    )
    return render_template("error.html", title="Check your entry", message=message), 400


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def http_error(error):
    messages = {
        400: "Reload the page and submit the form again.",
        403: "Your account does not have access to this workspace.",
        404: "This page could not be found.",
    }
    return render_template("error.html", title=error.name, message=messages[error.code]), error.code


@app.errorhandler(Error)
def db_error(error):
    return (
        render_template(
            "error.html",
            title="Database unavailable",
            message="Check the MySQL service and local database configuration.",
        ),
        503,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        address = email()
        ip = request.remote_addr or "local"
        if os.getenv("VERCEL") == "1":
            ip = request.headers.get("X-Vercel-Forwarded-For") or ip
        client = hashlib.sha256(ip.encode()).hexdigest()
        with transaction(True) as db:
            db.execute("DELETE FROM login_limits WHERE started<DATE_SUB(NOW(),INTERVAL 10 MINUTE)")
            limit = one(db, "SELECT attempts FROM login_limits WHERE client=%s", (client,))
            if limit and limit["attempts"] >= 12:
                return (
                    render_template(
                        "error.html",
                        title="Try again later",
                        message="Sign-in attempts are limited for ten minutes.",
                    ),
                    429,
                )
            user = one(db, "SELECT id,password_hash FROM users WHERE email=%s", (address,))
            if user and check_password_hash(
                user["password_hash"], request.form.get("password", "")
            ):
                session.clear()
                session.update(user=user["id"], csrf=secrets.token_urlsafe(32))
                session.permanent = True
                return redirect(url_for("home"))
            db.execute(
                "INSERT INTO login_limits VALUES(%s,1,NOW()) ON DUPLICATE KEY UPDATE attempts=attempts+1",
                (client,),
            )
        flash("Email or password was incorrect.")
    return render_template("auth.html", title="Sign in")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        password = request.form.get("password", "")
        errors = {}
        if not 10 <= len(password) <= 200:
            errors["password"] = "Password must contain 10 to 200 characters."
        if password != request.form.get("confirm"):
            errors["confirm"] = "Passwords do not match."
        try:
            if errors:
                raise ValueError("Check the highlighted fields.")
            with transaction() as db:
                db.execute(
                    "INSERT INTO users(name,email,password_hash,role,roll,department,academic_year) VALUES(%s,%s,%s,'Student',%s,%s,%s)",
                    (
                        field("name"),
                        email(),
                        generate_password_hash(password),
                        field("roll", 40),
                        field("department", 80),
                        positive_integer("academic_year", 6),
                    ),
                )
        except (ValueError, IntegrityError) as error:
            if isinstance(error, IntegrityError):
                if error.errno != 1062:
                    raise
                with transaction() as db:
                    for key in ("email", "roll"):
                        if one(db, f"SELECT id FROM users WHERE {key}=%s",
                               (request.form.get(key, "").strip(),)):
                            errors[key] = f"{'Email address' if key == 'email' else 'Roll number'} is already registered."
                message = "Check your registration details."
            else:
                message = str(error)
            return render_template("auth.html", title="Create a student account",
                                   errors=errors, message=message), 400
        flash("Account created. Sign in to choose your route.")
        return redirect(url_for("login"))
    return render_template("auth.html", title="Create a student account")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@protected()
def home():
    with transaction() as db:
        if g.user["role"] == "Administrator":
            fleet = rows(
                db,
                "SELECT * FROM fleet WHERE enabled AND bus_enabled ORDER BY occupied/capacity DESC,source_number,name",
            )
            pending = rows(
                db,
                REQUESTS
                + " WHERE q.status IN ('Awaiting payment','Awaiting approval') ORDER BY q.submitted",
            )
            return render_template(
                "overview.html",
                title="Operations overview",
                active_buses=one(db, "SELECT COUNT(*) AS total FROM buses WHERE enabled")["total"],
                fleet=fleet,
                pending=pending,
                threshold=int(os.getenv("CAPACITY_WARNING", "80")),
            )
        uid = (g.user["id"],)
        passes = rows(db, PASSES + " WHERE p.student_id=%s ORDER BY p.id DESC LIMIT 1", uid)
        history = rows(db, REQUESTS + " WHERE q.student_id=%s ORDER BY q.id DESC LIMIT 1", uid)
        return render_template("student.html", title="My dashboard", passes=passes, history=history)


@app.get("/routes")
@protected()
def directory():
    term = "%" + request.args.get("q", "").strip() + "%"
    with transaction() as db:
        fleet = rows(
            db,
            "SELECT * FROM fleet f WHERE (name LIKE %s OR EXISTS(SELECT 1 FROM boarding_points s WHERE s.route_id=f.id AND s.name LIKE %s)) ORDER BY COALESCE(source_number,999),name",
            (term, term),
        )
    return render_template("directory.html", title="Route directory", fleet=fleet)


@app.get("/routes/<int:rid>")
@protected()
def detail(rid):
    with transaction() as db:
        route = one(db, "SELECT * FROM fleet WHERE id=%s", (rid,))
        if not route:
            abort(404)
        stops = rows(db, "SELECT * FROM boarding_points WHERE route_id=%s ORDER BY seq", (rid,))
        blocked = ""
        transfer_fee = None
        if g.user["role"] == "Student":
            uid = (g.user["id"],)
            pending = one(
                db,
                "SELECT id FROM requests WHERE student_id=%s AND status IN ('Awaiting payment','Awaiting approval')",
                uid,
            )
            active = one(
                db,
                "SELECT id,route_id FROM passes WHERE student_id=%s AND NOT cancelled AND CURRENT_DATE BETWEEN valid_from AND expires",
                uid,
            )
            if pending:
                blocked = "You have an open request. Track its progress in My requests."
            elif active and str(active["id"]) != request.args.get("pass_id"):
                blocked = "You have an active pass. Use Change route on My bus pass to request a transfer."
            elif active and active["route_id"] == rid:
                blocked = "This is your current route. Choose another route for a transfer."
            elif (
                not route["enabled"]
                or not route["bus_enabled"]
                or not stops
                or route["fee"] is None
            ):
                blocked = "Applications are closed until the route, bus, fare and boarding points are configured."
            elif active:
                source = one(db, "SELECT fee FROM routes WHERE id=%s", (active["route_id"],))
                transfer_fee = max(0, route["fee"] - source["fee"])
            elif request.args.get("pass_id"):
                blocked = "A route change requires an active pass."
        return render_template(
            "detail.html",
            title=route["name"],
            route=route,
            stops=stops,
            blocked=blocked,
            transfer_fee=transfer_fee,
        )


@app.route("/requests", methods=["GET", "POST"])
@protected()
def requests_page():
    admin = g.user["role"] == "Administrator"
    if request.method == "POST":
        if admin:
            abort(403)
        with transaction(True) as db:
            if request.form.get("kind") == "Withdraw":
                db.execute(
                    "UPDATE requests SET status='Withdrawn' WHERE student_id=%s AND id=%s AND status IN ('Awaiting approval','Awaiting payment')",
                    (g.user["id"], field("id")),
                )
                require(db.rowcount, "No open request to withdraw.")
            else:
                submit(
                    db,
                    g.user["id"],
                    field("kind"),
                    request.form.get("route_id"),
                    request.form.get("point_id"),
                    request.form.get("pass_id"),
                )
        flash("Request updated.")
        return redirect(url_for("requests_page"))
    with transaction() as db:
        filters = []
        values = []
        if not admin:
            filters.append("student_id=%s")
            values.append(g.user["id"])
        for key in ("payment", "route", "kind", "status"):
            if request.args.get(key):
                filters.append(key + "=%s")
                values.append(request.args[key])
        if request.args.get("q"):
            filters.append(
                "(student LIKE %s OR route LIKE %s OR status LIKE %s OR payment LIKE %s)"
            )
            values.extend(["%" + request.args["q"] + "%"] * 4)
        if request.args.get("queue") == "services":
            filters.append(
                "kind<>'Application' AND status IN ('Awaiting payment','Awaiting approval')"
            )
        if request.args.get("queue") == "applications":
            filters.append(
                "kind='Application' AND status IN ('Awaiting payment','Awaiting approval')"
            )
        clause = " WHERE " + " AND ".join(filters) if filters else ""
        history, page, more = page_rows(
            db, "SELECT * FROM (" + REQUESTS + ") register" + clause + " ORDER BY id DESC", values
        )
    return render_template(
        "requests.html",
        title="Request register" if admin else "My requests",
        history=history,
        admin=admin,
        page=page,
        more=more,
    )


@app.route("/requests/<int:rid>/payment", methods=["GET", "POST"])
@protected("Student")
def payment_form(rid):
    with transaction(request.method == "POST") as db:
        item = one(db, REQUESTS + " WHERE q.id=%s AND q.student_id=%s", (rid, g.user["id"]))
        if not item:
            abort(404)
        if request.method == "POST":
            submit_payment(db, g.user["id"], rid, request.form.get("reference", ""))
            flash("Demonstration reference submitted for review.")
            return redirect(url_for("requests_page"))
        return render_template("payment.html", title="Demonstration payment", q=item)


@app.post("/review/<int:rid>/<action>")
@protected("Administrator")
def review(rid, action):
    with transaction(True) as db:
        if action == "verify":
            abort(400)
        actions = ("verify", "approve") if action == "verify-approve" else (action,)
        for decision in actions:
            decide(db, g.user["id"], rid, decision, request.form)
            audit(db, decision, rid)
    flash("Review saved.")
    return redirect(url_for("requests_page"))


def audit(db, action, rid):
    db.execute(
        "INSERT INTO audit_logs(actor,action,record_id) VALUES(%s,%s,%s)",
        (g.user["id"], action, rid),
    )


@app.get("/passes")
@protected()
def passes_page():
    admin = g.user["role"] == "Administrator"
    with transaction() as db:
        if admin:
            term = "%" + request.args.get("q", "").strip() + "%"
            passes, page, more = page_rows(
                db,
                "SELECT * FROM ("
                + PASSES
                + ") allocations WHERE student LIKE %s OR roll LIKE %s OR route LIKE %s OR state LIKE %s ORDER BY id DESC",
                (term, term, term, term),
            )
        else:
            passes = rows(db, PASSES + " WHERE p.student_id=%s ORDER BY p.id DESC", (g.user["id"],))
            page, more = 1, False
    return render_template(
        "allocations.html" if admin else "student.html",
        title="Passenger allocations" if admin else "My bus pass",
        passes=passes,
        history=[],
        page=page,
        more=more,
    )


@app.route("/profile", methods=["GET", "POST"])
@protected("Student")
def profile():
    if request.method == "POST":
        with transaction() as db:
            db.execute("UPDATE users SET email=%s WHERE id=%s", (email(), g.user["id"]))
        flash("Contact email updated.")
        return redirect(url_for("profile"))
    return render_template("profile.html", title="My profile")


@app.route("/fleet", methods=["GET", "POST"])
@protected("Administrator")
def manage():
    if request.method == "POST":
        with transaction(True) as db:
            kind = field("kind")
            rid = request.form.get("id") or None
            enabled = "enabled" in request.form
            if kind == "bus":
                capacity = positive_integer("capacity", 2147483647)
                current = one(db, "SELECT occupied FROM fleet WHERE bus_id=%s", (rid,))
                require(
                    capacity > 0
                    and (
                        not current
                        or current["occupied"] <= capacity
                        and (enabled or not current["occupied"])
                    ),
                    "Existing allocations require an operational bus with sufficient capacity.",
                )
                args = (field("identifier", 60), capacity, enabled)
                if rid:
                    db.execute(
                        "UPDATE buses SET identifier=%s,capacity=%s,enabled=%s WHERE id=%s",
                        args + (rid,),
                    )
                else:
                    db.execute(
                        "INSERT INTO buses(identifier,capacity,enabled) VALUES(%s,%s,%s)", args
                    )
            elif kind == "route":
                bus_id = request.form.get("bus_id") or None
                bus = one(db, "SELECT * FROM buses WHERE id=%s", (bus_id,))
                current = one(db, "SELECT occupied FROM fleet WHERE id=%s", (rid,))
                require(
                    not current
                    or not current["occupied"]
                    or enabled
                    and bus
                    and bus["enabled"]
                    and bus["capacity"] >= current["occupied"],
                    "This route has passengers who need seats.",
                )
                description = request.form.get("description", "").strip()
                require(
                    len(description) <= 255, "Keep the route description within 255 characters."
                )
                args = (
                    field("name"),
                    description,
                    time_field("arrival"),
                    money(field("fee")),
                    bus_id,
                    enabled,
                )
                if rid:
                    db.execute(
                        "UPDATE routes SET name=%s,description=%s,arrival=%s,fee=%s,bus_id=%s,enabled=%s WHERE id=%s",
                        args + (rid,),
                    )
                else:
                    db.execute(
                        "INSERT INTO routes(name,description,arrival,fee,bus_id,enabled) VALUES(%s,%s,%s,%s,%s,%s)",
                        args,
                    )
            elif kind == "point":
                args = (
                    field("name", 120),
                    positive_integer("seq", 2147483647),
                    time_field("pickup"),
                    field("route_id"),
                )
                if rid:
                    previous = one(
                        db,
                        "SELECT seq FROM boarding_points WHERE route_id=%s AND id=%s",
                        (args[3], rid),
                    )
                    require(previous, "Boarding point no longer belongs to this route.")
                    if previous["seq"] != args[1]:
                        occupied = one(
                            db,
                            "SELECT id FROM boarding_points WHERE route_id=%s AND seq=%s",
                            (args[3], args[1]),
                        )
                        if occupied:
                            spare = one(
                                db,
                                "SELECT MAX(seq)+1 AS seq FROM boarding_points WHERE route_id=%s",
                                (args[3],),
                            )
                            db.execute(
                                "UPDATE boarding_points SET seq=%s WHERE id=%s", (spare["seq"], rid)
                            )
                            db.execute(
                                "UPDATE boarding_points SET seq=%s WHERE id=%s",
                                (previous["seq"], occupied["id"]),
                            )
                    db.execute(
                        "UPDATE boarding_points SET name=%s,seq=%s,pickup=%s WHERE route_id=%s AND id=%s",
                        args + (rid,),
                    )
                else:
                    db.execute(
                        "UPDATE boarding_points SET seq=seq+1 WHERE route_id=%s AND seq>=%s ORDER BY seq DESC",
                        (args[3], args[1]),
                    )
                    db.execute(
                        "INSERT INTO boarding_points(name,seq,pickup,route_id) VALUES(%s,%s,%s,%s)",
                        args,
                    )
            else:
                abort(400)
            audit(db, "Save " + kind, rid or db.lastrowid)
        flash("Transport configuration saved.")
        return redirect(url_for("manage"))
    with transaction() as db:
        term = request.args.get("stop", "").strip()
        refs = (
            rows(
                db,
                "SELECT name,latitude,longitude FROM reference_stops WHERE name LIKE %s ORDER BY name LIMIT 50",
                ("%" + term + "%",),
            )
            if term
            else []
        )
        return render_template(
            "fleet.html",
            title="Fleet configuration",
            buses=rows(db, "SELECT * FROM buses ORDER BY identifier"),
            fleet=rows(db, "SELECT * FROM fleet ORDER BY name"),
            refs=refs,
        )


@app.get("/reports")
@protected("Administrator")
def reports():
    name = request.args.get("name", "Route occupancy")
    if name not in REPORTS:
        abort(404)
    with transaction() as db:
        params = (int(os.getenv("CAPACITY_WARNING", "80")),) if name == "Route demand" else ()
        records = rows(db, REPORTS[name], params)
        columns = list(db.column_names)
    fmt = request.args.get("format")
    if fmt in ("csv", "xlsx"):
        import pandas as pd

        frame = pd.DataFrame(records, columns=columns)
        for col in frame.columns:
            frame[col] = frame[col].map(
                lambda x: (
                    "'" + x
                    if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
                    else x
                )
            )
        output = io.BytesIO()
        if fmt == "csv":
            output.write(frame.to_csv(index=False).encode("utf-8-sig"))
        else:
            frame.to_excel(output, index=False, engine="openpyxl")
        output.seek(0)
        return send_file(output, as_attachment=True, download_name=name + "." + fmt)
    return render_template(
        "reports.html",
        title="Operational reports",
        names=REPORTS,
        name=name,
        columns=columns,
        records=records,
    )
