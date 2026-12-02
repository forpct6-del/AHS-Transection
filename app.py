import csv
import io
import os
import sqlite3
from datetime import date
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, make_response, jsonify

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("AHS_DB_PATH", os.path.join(APP_DIR, "ahs_treasury.db"))
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

IS_RENDER = os.environ.get("RENDER", "").lower() == "true"
SECRET_KEY = os.environ.get("AHS_SECRET_KEY")
APP_PASSWORD = os.environ.get("AHS_PASSWORD")

# Production must never start with a predictable/default password or secret.
if IS_RENDER and (not SECRET_KEY or not APP_PASSWORD):
    raise RuntimeError("Set AHS_SECRET_KEY and AHS_PASSWORD in the hosting environment.")

app = Flask(__name__)
app.secret_key = SECRET_KEY or os.urandom(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=IS_RENDER,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=8 * 60 * 60,
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,
)

from flask_wtf.csrf import CSRFProtect
csrf = CSRFProtect(app)

# Local development fallback only. Public hosting requires AHS_PASSWORD.
if not APP_PASSWORD:
    APP_PASSWORD = "local-dev-only-change-this"

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                report_date TEXT PRIMARY KEY,
                reported_by TEXT NOT NULL DEFAULT 'Accounts & Treasury Officer',
                opening_balance REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_date TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('received','expense')),
                transaction_date TEXT NOT NULL,
                voucher TEXT NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(report_date) REFERENCES reports(report_date)
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_transactions_report ON transactions(report_date, kind, id)")

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def ensure_report(report_date):
    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO reports(report_date) VALUES (?)",
            (report_date,)
        )

def report_data(report_date):
    ensure_report(report_date)
    with db() as con:
        report = con.execute("SELECT * FROM reports WHERE report_date=?", (report_date,)).fetchone()
        rows = con.execute(
            "SELECT * FROM transactions WHERE report_date=? ORDER BY id",
            (report_date,)
        ).fetchall()
    received = [dict(r) for r in rows if r["kind"] == "received"]
    expenses = [dict(r) for r in rows if r["kind"] == "expense"]
    total_received = sum(x["amount"] for x in received)
    total_expenses = sum(x["amount"] for x in expenses)
    opening = report["opening_balance"]
    available = opening + total_received
    closing = available - total_expenses
    return {
        "report": dict(report),
        "received": received,
        "expenses": expenses,
        "total_received": total_received,
        "total_expenses": total_expenses,
        "available": available,
        "closing": closing,
        "status": "Need to Pay" if closing < -0.000001 else "Remaining Balance"
    }

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("password", "") == APP_PASSWORD:
            session.clear()
            session.permanent = True
            session["logged_in"] = True
            return redirect(url_for("dashboard"))
        flash("That password did not match. Please try again.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required
def dashboard():
    selected_date = request.args.get("date") or date.today().isoformat()
    try:
        date.fromisoformat(selected_date)
    except ValueError:
        selected_date = date.today().isoformat()
    data = report_data(selected_date)
    return render_template("dashboard.html", data=data, today=date.today().isoformat())

@app.post("/api/report")
@login_required
def update_report():
    payload = request.get_json(force=True)
    report_date = payload.get("report_date", "")
    try:
        date.fromisoformat(report_date)
        opening = float(payload.get("opening_balance", 0))
    except (ValueError, TypeError):
        return jsonify(ok=False, error="Please provide a valid date and opening balance."), 400
    if not (-1e12 < opening < 1e12):
        return jsonify(ok=False, error="Opening balance is outside the allowed range."), 400
    reported_by = str(payload.get("reported_by", "Accounts & Treasury Officer")).strip()[:120]
    with db() as con:
        con.execute("""
            INSERT INTO reports(report_date, reported_by, opening_balance, updated_at)
            VALUES(?,?,?,CURRENT_TIMESTAMP)
            ON CONFLICT(report_date) DO UPDATE SET
              reported_by=excluded.reported_by,
              opening_balance=excluded.opening_balance,
              updated_at=CURRENT_TIMESTAMP
        """, (report_date, reported_by or "Accounts & Treasury Officer", opening))
    return jsonify(ok=True)

@app.get("/api/report-data")
@login_required
def get_report_data():
    report_date = request.args.get("date", "")
    try:
        date.fromisoformat(report_date)
    except ValueError:
        return jsonify(ok=False, error="Invalid report date."), 400
    return jsonify(report_data(report_date))

@app.post("/api/transactions")
@login_required
def add_transaction():
    payload = request.get_json(force=True)
    report_date = str(payload.get("report_date", ""))
    kind = str(payload.get("kind", ""))
    transaction_date = str(payload.get("transaction_date", ""))
    voucher = str(payload.get("voucher", "")).strip()[:60]
    description = str(payload.get("description", "")).strip()[:240]
    try:
        date.fromisoformat(report_date)
        date.fromisoformat(transaction_date)
        amount = float(payload.get("amount", 0))
    except (ValueError, TypeError):
        return jsonify(ok=False, error="Check the report date, transaction date and amount."), 400
    if kind not in ("received", "expense"):
        return jsonify(ok=False, error="Choose cash received or expense."), 400
    if not voucher or not description or not (0 < amount < 1e12):
        return jsonify(ok=False, error="Voucher, description and a positive amount are required."), 400
    ensure_report(report_date)
    with db() as con:
        con.execute("""
            INSERT INTO transactions(report_date, kind, transaction_date, voucher, description, amount)
            VALUES(?,?,?,?,?,?)
        """, (report_date, kind, transaction_date, voucher, description, amount))
    return jsonify(ok=True, data=report_data(report_date))

@app.delete("/api/transactions/<int:transaction_id>")
@login_required
def delete_transaction(transaction_id):
    with db() as con:
        row = con.execute("SELECT report_date FROM transactions WHERE id=?", (transaction_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="This entry was not found."), 404
        report_date = row["report_date"]
        con.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
    return jsonify(ok=True, data=report_data(report_date))

@app.post("/api/reset")
@login_required
def reset_report():
    payload = request.get_json(force=True)
    report_date = str(payload.get("report_date", ""))
    try:
        date.fromisoformat(report_date)
    except ValueError:
        return jsonify(ok=False, error="Invalid report date."), 400
    with db() as con:
        con.execute("DELETE FROM transactions WHERE report_date=?", (report_date,))
        con.execute("UPDATE reports SET opening_balance=0, updated_at=CURRENT_TIMESTAMP WHERE report_date=?", (report_date,))
    return jsonify(ok=True, data=report_data(report_date))

@app.get("/export/<report_date>.csv")
@login_required
def export_csv(report_date):
    try:
        date.fromisoformat(report_date)
    except ValueError:
        return "Invalid report date", 400
    data = report_data(report_date)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["A H S GROUP - DAILY CASH POSITION & EXPENSE REPORT"])
    writer.writerow(["Report Date", report_date])
    writer.writerow(["Reported By", data["report"]["reported_by"]])
    writer.writerow([])
    writer.writerow(["Type", "Transaction Date", "Voucher", "Description", "Amount (BDT)"])
    for kind, items in (("Cash Received", data["received"]), ("Expense", data["expenses"])):
        for item in items:
            writer.writerow([kind, item["transaction_date"], item["voucher"], item["description"], f'{item["amount"]:.2f}'])
    writer.writerow([])
    writer.writerow(["Opening Balance", "", "", "", f'{data["report"]["opening_balance"]:.2f}'])
    writer.writerow(["Total Cash Received", "", "", "", f'{data["total_received"]:.2f}'])
    writer.writerow(["Total Expenses", "", "", "", f'{data["total_expenses"]:.2f}'])
    writer.writerow(["Cash Position", "", "", "", f'{data["closing"]:.2f}'])
    writer.writerow(["Status", "", "", "", data["status"]])
    response = make_response("\\ufeff" + output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = f'attachment; filename="AHS_Treasury_{report_date}.csv"'
    return response

@app.get("/health")
def health():
    return {"status": "ok"}

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
