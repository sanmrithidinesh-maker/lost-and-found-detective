"""SQLite connections, user lookup, and database setup."""

import sqlite3
import os
from pathlib import Path

from flask import current_app, g


def get_db():
    """Return one SQLite connection for the current Flask request."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_or_create_user(db, display_name, contact):
    """Find a user by contact, or create one for a new reporter."""
    user = db.execute(
        "SELECT * FROM users WHERE lower(contact) = lower(?)", (contact,)
    ).fetchone()
    if user:
        return user["id"]
    cursor = db.execute(
        "INSERT INTO users (display_name, contact) VALUES (?, ?)",
        (display_name, contact),
    )
    return cursor.lastrowid


def _table_exists(db, table_name):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    ).fetchone() is not None


def _migrate_older_reports(db):
    """Copy data from the first demo schema into the separated item tables."""
    if not _table_exists(db, "reports"):
        return

    old_reports = db.execute("SELECT * FROM reports ORDER BY id").fetchall()
    for report in old_reports:
        user_id = get_or_create_user(
            db, "Community reporter", report["contact"] or f"legacy-{report['id']}"
        )
        table = "lost_items" if report["report_type"] == "lost" else "found_items"
        db.execute(
            f"""INSERT OR IGNORE INTO {table}
            (id, user_id, title, category, description, location, event_time,
             image_filename, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                report["id"], user_id, report["title"], report["category"],
                report["description"], report["location"], report["event_time"],
                report["image_filename"], report["created_at"],
            ),
        )

    if _table_exists(db, "claims"):
        for claim in db.execute("SELECT * FROM claims ORDER BY id").fetchall():
            old_report = db.execute(
                "SELECT * FROM reports WHERE id=? AND report_type='found'",
                (claim["report_id"],),
            ).fetchone()
            if old_report is None:
                continue
            claimant_contact = (
                claim["claimant_contact"] if "claimant_contact" in claim.keys() else ""
            ) or f"legacy-claim-{claim['id']}"
            claimant_id = get_or_create_user(db, "Previous claimant", claimant_contact)
            db.execute(
                """INSERT OR IGNORE INTO ownership_claims
                (found_item_id, claimant_user_id, verification_answer, status,
                 created_at, legacy_claim_id)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    old_report["id"], claimant_id, claim["ownership_answer"],
                    claim["status"], claim["created_at"], claim["id"],
                ),
            )

    db.execute(
        """INSERT INTO verification_questions (found_item_id, question_text)
        SELECT found_items.id, ? FROM found_items
        LEFT JOIN verification_questions ON verification_questions.found_item_id=found_items.id
        WHERE verification_questions.id IS NULL""",
        ("Describe one unique identifying detail not shown in this public report.",),
    )


def init_db():
    schema_path = Path(__file__).with_name("schema.sql")
    db = get_db()
    db.executescript(schema_path.read_text(encoding="utf-8"))
    claim_columns = {row["name"] for row in db.execute("PRAGMA table_info(ownership_claims)")}
    if "review_note" not in claim_columns:
        db.execute("ALTER TABLE ownership_claims ADD COLUMN review_note TEXT NOT NULL DEFAULT ''")
    _migrate_older_reports(db)
    db.commit()


def init_app(app):
    instance_dir = Path(app.instance_path)
    instance_dir.mkdir(parents=True, exist_ok=True)
    configured_database = os.environ.get("DATABASE_PATH")
    app.config["DATABASE"] = configured_database or str(instance_dir / "lost_found.sqlite3")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)

    with app.app_context():
        init_db()
