"""FreshSpace Laundry: a small Flask + SQLite service-order prototype."""

from __future__ import annotations

import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

import requests
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for


BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "freshspace.db"
SCHEMA = BASE_DIR / "schema.sql"
EAST_HAVEN = {"latitude": 41.2762, "longitude": -72.8684}
ORDER_STATUSES = ("Pending", "In Progress", "Ready for Pickup")

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("FRESHSPACE_SECRET_KEY", "local-demo-change-this-secret"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    with sqlite3.connect(DATABASE) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        has_services = db.execute("SELECT COUNT(*) FROM services").fetchone()[0]
        if has_services == 0:
            db.executemany(
                "INSERT INTO services(name, description, price, unit) VALUES (?, ?, ?, ?)",
                [
                    ("Wash & Fold", "We wash, dry, and neatly fold your laundry.", 1.85, "per lb"),
                    ("Self-Service Wash", "Use a clean, modern washer at your own pace.", 3.50, "per load"),
                    ("Self-Service Dry", "Large-capacity dryers with simple cycle pricing.", 2.50, "per cycle"),
                ],
            )
        if db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
            wash_fold_id = db.execute("SELECT id FROM services WHERE name='Wash & Fold'").fetchone()[0]
            demo_customers = [
                ("Jamie Sample", "jamie.sample@example.com"),
                ("Taylor Demo", "taylor.demo@example.com"),
                ("Morgan Example", "morgan.example@example.com"),
            ]
            customer_ids = []
            for name, email in demo_customers:
                cur = db.execute("INSERT OR IGNORE INTO customers(name, email) VALUES (?, ?)", (name, email))
                row = db.execute("SELECT id FROM customers WHERE email=?", (email,)).fetchone()
                customer_ids.append(row[0])
            today = date.today()
            sample_orders = [
                (customer_ids[0], wash_fold_id, f"FS-DEMO-{today:%m%d}-01", (today + timedelta(days=1)).isoformat(), "Pending"),
                (customer_ids[1], wash_fold_id, f"FS-DEMO-{today:%m%d}-02", today.isoformat(), "In Progress"),
                (customer_ids[2], wash_fold_id, f"FS-DEMO-{today:%m%d}-03", (today - timedelta(days=1)).isoformat(), "Ready for Pickup"),
            ]
            db.executemany(
                "INSERT INTO orders(customer_id, service_id, order_number, dropoff_date, status) VALUES (?, ?, ?, ?, ?)",
                sample_orders,
            )


def csrf_token() -> str:
    token = session.get("csrf_token")
    if token is None:
        token = secrets.token_urlsafe(24)
        session["csrf_token"] = token
    return token


app.jinja_env.globals["csrf_token"] = csrf_token


def check_csrf() -> None:
    sent = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not sent or not expected or not secrets.compare_digest(sent, expected):
        abort(400, description="Your form expired. Please go back and try again.")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def home():
    return render_template("home.html", title="FreshSpace Laundry")


@app.route("/services")
def services():
    rows = get_db().execute("SELECT * FROM services ORDER BY id").fetchall()
    return render_template("services.html", services=rows, title="Services")


@app.route("/request", methods=("GET", "POST"))
def request_order():
    db = get_db()
    service_rows = db.execute("SELECT * FROM services ORDER BY id").fetchall()
    if request.method == "POST":
        check_csrf()
        name = " ".join(request.form.get("name", "").split())
        email = request.form.get("email", "").strip().lower()
        date_text = request.form.get("dropoff_date", "").strip()
        service_id = request.form.get("service_id", "").strip()
        errors = []
        if not name or len(name) > 100:
            errors.append("Enter your name (up to 100 characters).")
        if not email or len(email) > 254 or "@" not in email or "." not in email.rsplit("@", 1)[-1]:
            errors.append("Enter a valid email address.")
        try:
            dropoff = date.fromisoformat(date_text)
            if dropoff < date.today():
                errors.append("Choose today or a future drop-off date.")
        except ValueError:
            errors.append("Choose a valid drop-off date.")
        try:
            selected_service = db.execute("SELECT id FROM services WHERE id=?", (int(service_id),)).fetchone()
        except (TypeError, ValueError):
            selected_service = None
        if selected_service is None:
            errors.append("Choose one of the listed services.")
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template("request.html", services=service_rows, title="Request service", form=request.form, today=date.today().isoformat()), 400

        customer = db.execute("SELECT id FROM customers WHERE email=?", (email,)).fetchone()
        if customer:
            customer_id = customer["id"]
            db.execute("UPDATE customers SET name=? WHERE id=?", (name, customer_id))
        else:
            customer_id = db.execute("INSERT INTO customers(name, email) VALUES (?, ?)", (name, email)).lastrowid
        order_number = f"FS-{datetime.now():%y%m%d}-{secrets.token_hex(3).upper()}"
        db.execute(
            "INSERT INTO orders(customer_id, service_id, order_number, dropoff_date, status) VALUES (?, ?, ?, ?, 'Pending')",
            (customer_id, int(service_id), order_number, date_text),
        )
        db.commit()
        return render_template("request_success.html", order_number=order_number, title="Request received")
    return render_template("request.html", services=service_rows, title="Request service", form={}, today=date.today().isoformat())


@app.route("/track", methods=("GET", "POST"))
def track_order():
    order = None
    searched = False
    if request.method == "POST":
        check_csrf()
        searched = True
        number = request.form.get("order_number", "").strip().upper()
        email = request.form.get("email", "").strip().lower()
        order = get_db().execute(
            """SELECT o.order_number, o.dropoff_date, o.status, o.created_at,
                      s.name AS service_name, s.price, s.unit
               FROM orders AS o
               JOIN customers AS c ON c.id=o.customer_id
               JOIN services AS s ON s.id=o.service_id
               WHERE o.order_number=? AND c.email=?""",
            (number, email),
        ).fetchone()
    return render_template("track.html", order=order, searched=searched, title="Track an order")


def get_weather() -> dict:
    params = {
        **EAST_HAVEN,
        "current": "temperature_2m,precipitation,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "temperature_unit": "fahrenheit",
        "timezone": "America/New_York",
        "forecast_days": 5,
    }
    response = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=6)
    response.raise_for_status()
    payload = response.json()
    current = payload["current"]
    daily = payload["daily"]
    forecast = []
    for index, day in enumerate(daily["time"]):
        forecast.append({
            "date": day,
            "high": daily["temperature_2m_max"][index],
            "low": daily["temperature_2m_min"][index],
            "rain": daily["precipitation_probability_max"][index],
            "code": daily["weather_code"][index],
        })
    return {
        "temperature": current.get("temperature_2m"),
        "precipitation": current.get("precipitation"),
        "code": current.get("weather_code"),
        "forecast": forecast,
        "updated": current.get("time"),
    }


def weather_label(code: int | None) -> str:
    if code is None:
        return "Conditions unavailable"
    if code == 0:
        return "Clear sky"
    if code in (1, 2, 3):
        return "Partly cloudy"
    if code in (45, 48):
        return "Foggy"
    if code in (51, 53, 55, 56, 57):
        return "Drizzle"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "Rain showers"
    if code in (71, 73, 75, 77, 85, 86):
        return "Snow"
    if code in (95, 96, 99):
        return "Thunderstorms"
    return "Variable conditions"


@app.route("/forecast")
def forecast():
    weather = None
    error = None
    try:
        weather = get_weather()
    except (requests.RequestException, ValueError, KeyError) as exc:
        app.logger.warning("Weather request failed: %s", exc)
        error = "The live forecast is temporarily unavailable. Please try again in a moment."
    return render_template("forecast.html", weather=weather, error=error, weather_label=weather_label, title="Local forecast")


@app.route("/admin/login", methods=("GET", "POST"))
def admin_login():
    if session.get("is_admin"):
        return redirect(url_for("admin"))
    if request.method == "POST":
        check_csrf()
        password = request.form.get("password", "")
        expected = os.environ.get("FRESHSPACE_ADMIN_PASSWORD", "freshspace-demo")
        if secrets.compare_digest(password, expected):
            session.clear()
            session["is_admin"] = True
            flash("Signed in to the demo admin view.", "success")
            return redirect(url_for("admin"))
        flash("That password did not match.", "danger")
    return render_template("admin_login.html", title="Admin sign in")


@app.post("/admin/logout")
@admin_required
def admin_logout():
    check_csrf()
    session.clear()
    return redirect(url_for("home"))


@app.route("/admin", methods=("GET", "POST"))
@admin_required
def admin():
    db = get_db()
    if request.method == "POST":
        check_csrf()
        order_id = request.form.get("order_id", "")
        status = request.form.get("status", "")
        if status not in ORDER_STATUSES:
            flash("Choose a valid order status.", "danger")
        else:
            changed = db.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id)).rowcount
            db.commit()
            flash("Order status updated." if changed else "Order not found.", "success" if changed else "danger")
        return redirect(url_for("admin"))
    rows = db.execute(
        """SELECT o.id, o.order_number, o.dropoff_date, o.status, o.created_at,
                  c.name AS customer_name, c.email, s.name AS service_name
           FROM orders AS o
           JOIN customers AS c ON c.id=o.customer_id
           JOIN services AS s ON s.id=o.service_id
           ORDER BY o.created_at DESC, o.id DESC"""
    ).fetchall()
    return render_template("admin.html", orders=rows, statuses=ORDER_STATUSES, title="Order management")


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", title="Form expired", message=getattr(error, "description", "Please try again.")), 400


init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
