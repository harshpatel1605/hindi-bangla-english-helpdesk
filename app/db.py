"""SQLite connection, schema initialization, and seed data for queues and routing rules."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = APP_DIR / "schema.sql"
DEFAULT_DB_PATH = APP_DIR.parent / "data" / "helpdesk.db"

DEFAULT_QUEUES = [
    ("security", "Security Incident", "Hacked accounts, ransomware, phishing, leaked keys.", 15),
    ("billing", "Billing & Payments", "Invoices, refunds, GST, UPI and card charges.", 120),
    ("technical", "Technical Support", "Errors, API/webhooks, exports, SSO and UI bugs.", 180),
    ("account", "Account & Access", "2FA lockouts, seat limits, ownership and logins.", 240),
    ("general", "General Inquiries", "Feature requests, compliance docs, partnerships.", 480),
    ("triage", "Low-Confidence Triage", "Tickets below confidence threshold awaiting manual review.", 60),
]

DEFAULT_RULES = [
    ("Security Incidents -> Security Queue", "security_incident", None, 0.50, "security", 10),
    ("Billing Issues -> Billing Queue", "billing", None, 0.60, "billing", 20),
    ("Technical Issues -> Technical Queue", "technical", None, 0.60, "technical", 30),
    ("Account Issues -> Account Queue", "account", None, 0.60, "account", 40),
    ("Other Inquiries -> General Queue", "other", None, 0.50, "general", 50),
]


def get_db_path() -> Path:
    """Return the configured SQLite database path."""
    env_path = os.environ.get("HELPDESK_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row_factory and foreign keys enabled."""
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path | None = None) -> None:
    """Create tables if missing and seed default queues and routing rules."""
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)
        conn.executemany(
            """
            INSERT OR IGNORE INTO queues (slug, name, description, sla_minutes)
            VALUES (?, ?, ?, ?)
            """,
            DEFAULT_QUEUES,
        )
        existing_rules = conn.execute("SELECT COUNT(*) FROM routing_rules").fetchone()[0]
        if existing_rules == 0:
            conn.executemany(
                """
                INSERT INTO routing_rules (name, category, urgency, min_confidence, target_queue_slug, priority)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                DEFAULT_RULES,
            )
        conn.commit()


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sla_due_iso(sla_minutes: int) -> str:
    """Compute SLA due timestamp in UTC ISO-8601 format."""
    due = datetime.now(timezone.utc) + timedelta(minutes=sla_minutes)
    return due.strftime("%Y-%m-%dT%H:%M:%SZ")
