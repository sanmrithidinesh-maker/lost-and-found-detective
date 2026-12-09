"""Flask routes for The Lost & Found Detective."""

from datetime import datetime
import os
from pathlib import Path
import secrets
import sqlite3
from uuid import uuid4

from flask import (
    Flask, Response, abort, flash, g, redirect, render_template, request,
    send_from_directory, url_for,
)
import hmac
from werkzeug.utils import secure_filename

from agents.workflow_coordinator import WorkflowCoordinator
from database import get_db, get_or_create_user, init_app, init_db
from matcher import find_matches

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024 + 128 * 1024
init_app(app)

UPLOAD_FOLDER = Path(os.environ.get("UPLOAD_FOLDER", Path(app.instance_path) / "uploads"))
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
CATEGORIES = {
    "accessories", "books", "clothing", "electronics", "keys", "bags", "other"
}
workflow = WorkflowCoordinator(UPLOAD_FOLDER)


@app.before_request
def protect_administrator_routes():
    """Require HTTP Basic authentication for admin actions in public deployments."""
    protected = {"admin_dashboard", "update_claim", "complete_recovery"}
    if request.endpoint not in protected or os.environ.get("DEPLOYMENT_MODE") != "public":
        return None

    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if not admin_password:
        return "Administrator access is not configured.", 503

    credentials = request.authorization
    if (
        credentials is None
        or credentials.username != "admin"
        or not hmac.compare_digest(credentials.password or "", admin_password)
    ):
        return Response(
            "Administrator sign-in required.",
            401,
            {"WWW-Authenticate": 'Basic realm="Lost & Found administrator"'},
        )
    return None


def _save_uploaded_image(image):
    """Check the extension and file signature, then save under a random name."""
    if image is None or not image.filename:
        return None

    clean_name = secure_filename(image.filename)
    extension = clean_name.rsplit(".", 1)[-1].lower() if "." in clean_name else ""
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Choose a PNG, JPG, GIF, or WEBP image.")

    header = image.stream.read(12)
    image.stream.seek(0)
    valid_signatures = {
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": header.startswith(b"\xff\xd8\xff"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "gif": header.startswith((b"GIF87a", b"GIF89a")),
        "webp": header.startswith(b"RIFF") and header[8:12] == b"WEBP",
    }
    if not valid_signatures[extension]:
        raise ValueError("The selected file does not appear to be a valid image.")

    filename = f"{uuid4().hex}.{extension}"
    image.save(UPLOAD_FOLDER / filename)
    return filename


@app.route("/")
def index():
    db = get_db()
    stats = {
        "lost": db.execute("SELECT COUNT(*) FROM lost_items").fetchone()[0],
        "found": db.execute(
            "SELECT COUNT(*) FROM found_items WHERE status!='returned'"
        ).fetchone()[0],
        "claims": db.execute(
            "SELECT COUNT(*) FROM ownership_claims WHERE status='pending'"
        ).fetchone()[0],
    }
    recent = db.execute(
        """SELECT * FROM (
            SELECT id, title, category, description, location, event_time,
                   image_filename, created_at, 'lost' AS report_type FROM lost_items
            UNION ALL
            SELECT id, title, category, description, location, event_time,
                   image_filename, created_at, 'found' AS report_type FROM found_items
            WHERE status!='returned'
        ) ORDER BY created_at DESC, id DESC LIMIT 4"""
    ).fetchall()
    return render_template("home.html", stats=stats, recent=recent)


@app.route("/report/<report_type>")
def report_form(report_type):
    if report_type not in {"lost", "found"}:
        abort(404)
    return render_template("report_form.html", report_type=report_type)


@app.route("/matching")
def matching_dashboard():
    db = get_db()
    lost_items = db.execute(
        "SELECT * FROM lost_items ORDER BY created_at DESC, id DESC"
    ).fetchall()
    match_rows = []
    for lost_item in lost_items:
        matches = find_matches(db, lost_item["id"])
        for result, found_item in matches:
            db.execute(
                """INSERT OR IGNORE INTO potential_matches
                (lost_item_id, found_item_id, score) VALUES (?, ?, ?)""",
                (lost_item["id"], found_item["id"], result.score),
            )
        match_rows.append((lost_item, matches))
    db.commit()
    return render_template("matching.html", match_rows=match_rows)


@app.route("/verification")
def verification():
    found_items = get_db().execute(
        """SELECT found_items.*, verification_questions.question_text
        FROM found_items LEFT JOIN verification_questions
          ON verification_questions.found_item_id=found_items.id
        WHERE found_items.status != 'returned'
        ORDER BY found_items.created_at DESC, found_items.id DESC"""
    ).fetchall()
    return render_template("verification.html", found_items=found_items)


@app.route("/my-reports", methods=["GET", "POST"])
def my_reports():
    contact = request.values.get("contact", "").strip()
    reports, notifications = [], []
    if contact:
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE lower(contact)=lower(?)", (contact,)
        ).fetchone()
        if user:
            user_id = user["id"]
            reports = db.execute(
                """SELECT * FROM (
                    SELECT id, title, category, location, event_time, image_filename,
                           status, created_at, 'lost' AS report_type FROM lost_items WHERE user_id=?
                    UNION ALL
                    SELECT id, title, category, location, event_time, image_filename,
                           status, created_at, 'found' AS report_type FROM found_items WHERE user_id=?
                ) ORDER BY created_at DESC, id DESC""",
                (user_id, user_id),
            ).fetchall()
            notifications = db.execute(
                "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT 10",
                (user_id,),
            ).fetchall()
    return render_template(
        "my_reports.html", reports=reports, notifications=notifications,
        searched=bool(contact), contact=contact,
    )


@app.route("/admin")
def admin_dashboard():
    db = get_db()
    reports = db.execute(
        """SELECT * FROM (
            SELECT id, title, category, location, status, created_at, 'lost' AS report_type FROM lost_items
            UNION ALL
            SELECT id, title, category, location, status, created_at, 'found' AS report_type FROM found_items
        ) ORDER BY created_at DESC, id DESC"""
    ).fetchall()
    claims = db.execute(
        """SELECT ownership_claims.*, found_items.title AS item_title,
                  users.display_name AS claimant_name, users.contact AS claimant_contact
        FROM ownership_claims
        JOIN found_items ON found_items.id=ownership_claims.found_item_id
        JOIN users ON users.id=ownership_claims.claimant_user_id
        ORDER BY ownership_claims.created_at DESC, ownership_claims.id DESC"""
    ).fetchall()
    workflow_logs = db.execute(
        "SELECT * FROM workflow_logs ORDER BY created_at DESC, id DESC LIMIT 30"
    ).fetchall()
    counts = {
        "reports": len(reports),
        "pending": sum(claim["status"] == "pending" for claim in claims),
        "resolved": sum(claim["status"] in {"approved", "declined", "returned", "closed"} for claim in claims),
    }
    return render_template(
        "admin.html", reports=reports, claims=claims, counts=counts,
        workflow_logs=workflow_logs,
    )


@app.route("/reports", methods=["POST"])
def create_report():
    report_type = request.form.get("report_type", "").strip().lower()
    display_name = request.form.get("display_name", "").strip()
    contact = request.form.get("contact", "").strip()
    title = request.form.get("title", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    location = request.form.get("location", "").strip()
    event_time = request.form.get("event_time", "").strip()
    fallback_type = report_type if report_type in {"lost", "found"} else "lost"

    required = [display_name, contact, title, category, description, location, event_time]
    if report_type not in {"lost", "found"} or not all(required):
        flash("Complete all required report fields.", "error")
        return redirect(url_for("report_form", report_type=fallback_type))
    if len(display_name) > 80 or len(contact) > 160 or len(title) > 100:
        flash("Name, contact, or item name is too long.", "error")
        return redirect(url_for("report_form", report_type=report_type))
    if len(description) > 500 or len(location) > 120:
        flash("Description or location is too long.", "error")
        return redirect(url_for("report_form", report_type=report_type))
    if category.casefold() not in CATEGORIES:
        flash("Choose a category from the list.", "error")
        return redirect(url_for("report_form", report_type=report_type))
    try:
        datetime.fromisoformat(event_time)
    except ValueError:
        flash("Enter a valid date and time.", "error")
        return redirect(url_for("report_form", report_type=report_type))

    try:
        image_filename = _save_uploaded_image(request.files.get("image"))
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("report_form", report_type=report_type))

    db = get_db()
    try:
        user_id = get_or_create_user(db, display_name, contact)
        table = "lost_items" if report_type == "lost" else "found_items"
        cursor = db.execute(
            f"""INSERT INTO {table}
            (user_id, title, category, description, location, event_time, image_filename)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, title, category, description, location, event_time, image_filename),
        )
        item_id = cursor.lastrowid
        workflow.process_report(db, report_type, item_id)
        db.commit()
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not save item report")
        flash("We couldn’t save that report. Please try again.", "error")
        return redirect(url_for("report_form", report_type=report_type))

    flash("Report saved. The report dashboards are up to date.", "success")
    return redirect(url_for("matching_dashboard") if report_type == "lost" else url_for("verification"))


@app.route("/claim/<int:found_item_id>", methods=["POST"])
def submit_claim(found_item_id):
    display_name = request.form.get("claimant_name", "").strip()
    contact = request.form.get("claimant_contact", "").strip()
    answer = request.form.get("ownership_answer", "").strip()
    if not display_name or not contact or len(display_name) > 80 or len(contact) > 160:
        flash("Enter your name and a contact method.", "error")
        return redirect(url_for("verification"))
    if len(answer) < 10 or len(answer) > 500:
        flash("Add 10–500 characters to help verify ownership.", "error")
        return redirect(url_for("verification"))

    db = get_db()
    found_item = db.execute(
        "SELECT * FROM found_items WHERE id=? AND status!='returned'", (found_item_id,)
    ).fetchone()
    if found_item is None:
        abort(404)
    try:
        claimant_id = get_or_create_user(db, display_name, contact)
        claim_cursor = db.execute(
            """INSERT INTO ownership_claims
            (found_item_id, claimant_user_id, verification_answer) VALUES (?, ?, ?)""",
            (found_item_id, claimant_id, answer),
        )
        workflow.process_claim(db, claim_cursor.lastrowid)
        db.commit()
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not save ownership claim")
        flash("We couldn’t save that claim. Please try again.", "error")
        return redirect(url_for("verification"))
    flash("Your ownership details were sent for review.", "success")
    return redirect(url_for("verification"))


@app.route("/admin/claims/<int:claim_id>", methods=["POST"])
def update_claim(claim_id):
    status = request.form.get("status", "")
    if status not in {"pending", "approved", "declined"}:
        flash("Choose pending, approved, or declined. Use recovery coordination after approval.", "error")
        return redirect(url_for("admin_dashboard"))
    db = get_db()
    claim = db.execute(
        """SELECT ownership_claims.*, found_items.title, users.id AS claimant_id
        FROM ownership_claims
        JOIN found_items ON found_items.id=ownership_claims.found_item_id
        JOIN users ON users.id=ownership_claims.claimant_user_id
        WHERE ownership_claims.id=?""",
        (claim_id,),
    ).fetchone()
    if claim is None:
        flash("Claim not found.", "error")
        return redirect(url_for("admin_dashboard"))
    try:
        workflow.review_claim(db, claim_id, status)
        db.commit()
    except ValueError as error:
        db.rollback()
        flash(str(error), "error")
        return redirect(url_for("admin_dashboard"))
    flash("Claim status updated.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/claims/<int:claim_id>/recover", methods=["POST"])
def complete_recovery(claim_id):
    """Record handover only after a claim has been approved by an administrator."""
    db = get_db()
    try:
        result = workflow.coordinate_recovery(db, claim_id)
        db.commit()
    except ValueError as error:
        db.rollback()
        flash(str(error), "error")
        return redirect(url_for("admin_dashboard"))
    flash(f"Recovery recorded for {result['item_title']}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/uploads/<filename>")
def uploaded_file(filename):
    if not filename or Path(filename).name != filename:
        abort(404)
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.cli.command("init-db")
def initialize_database_command():
    """Create missing tables and migrate reports from the earlier demo schema."""
    init_db()
    print("Database tables are ready.")


@app.errorhandler(413)
def file_too_large(_error):
    flash("That upload is too large. Choose an image under 5 MB.", "error")
    return redirect(url_for("index")), 303


@app.errorhandler(404)
def page_not_found(_error):
    return render_template("error.html", code=404, message="We couldn’t find that page or item."), 404


@app.errorhandler(500)
def server_error(_error):
    if "db" in g:
        g.db.rollback()
    return render_template("error.html", code=500, message="Something went wrong. Please try again."), 500


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
