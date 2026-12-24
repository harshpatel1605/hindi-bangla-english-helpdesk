"""Day 4 verification tests: auth & roles, input validation, rate limiting, seeding, and SLA/routing."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.classifier import detect_script, get_classifier
from app.db import get_connection, init_db
from app.main import app
from app.rate_limit import public_rate_limiter
from app.sla import compute_sla_status
from scripts.seed_demo import seed_all


@pytest.fixture()
def seeded_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    public_rate_limiter.reset()
    db_file = tmp_path / "test_day4.db"
    monkeypatch.setenv("HELPDESK_DB_PATH", str(db_file))
    seed_all(db_file)
    with TestClient(app) as c:
        yield c, db_file


def test_seed_demo_is_idempotent(tmp_path: Path) -> None:
    db_file = tmp_path / "seed_idem.db"
    first = seed_all(db_file)
    assert first["seeded_tickets"] == 8
    second = seed_all(db_file)
    assert second["seeded_tickets"] == 0
    assert second["existing_tickets"] == 8
    with get_connection(db_file) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3


def test_auth_and_role_based_access_control(seeded_client) -> None:
    c, _ = seeded_client

    # Unauthenticated API call returns 401
    assert c.get("/api/reports").status_code == 401
    assert c.get("/api/rules").status_code == 401

    # Unauthenticated HTML workspace redirects to /login
    ws_unauth = c.get("/workspace", follow_redirects=False)
    assert ws_unauth.status_code == 303
    assert "/login" in ws_unauth.headers["location"]

    # Wrong password returns 401
    bad_login = c.post("/login", data={"username": "agent_hi", "password": "wrong"})
    assert bad_login.status_code == 401

    # Agent login succeeds for workspace & reports, but gets 403 on admin
    c.post("/login", data={"username": "agent_hi", "password": "agent123"})
    assert c.get("/workspace").status_code == 200
    assert c.get("/reports").status_code == 200
    assert c.get("/admin").status_code == 403
    assert c.get("/api/rules").status_code == 403

    # Admin login succeeds for /admin and /api/rules
    c.post("/login", data={"username": "admin", "password": "admin123"})
    assert c.get("/admin").status_code == 200
    assert c.get("/api/rules").status_code == 200


def test_public_input_validation(seeded_client) -> None:
    c, _ = seeded_client

    bad_email = c.post(
        "/api/tickets",
        json={
            "customer_name": "Test",
            "customer_email": "not-an-email",
            "subject": "Billing question",
            "body": "Need invoice PDF",
        },
    )
    assert bad_email.status_code == 422

    blank_subject = c.post(
        "/tickets",
        data={
            "customer_name": "Test",
            "customer_email": "test@company.in",
            "subject": "   ",
            "body": "Valid body",
        },
    )
    assert blank_subject.status_code == 400


def test_public_form_rate_limit(seeded_client, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _ = seeded_client
    monkeypatch.setenv("HELPDESK_RATE_LIMIT", "3")
    monkeypatch.setenv("HELPDESK_RATE_WINDOW", "60")
    public_rate_limiter.reset()

    for i in range(3):
        resp = c.post(
            "/api/tickets",
            json={
                "customer_name": f"User {i}",
                "customer_email": f"user{i}@company.in",
                "subject": "Invoice question",
                "body": "Please share GST invoice PDF.",
            },
        )
        assert resp.status_code == 201

    limited = c.post(
        "/api/tickets",
        json={
            "customer_name": "User 4",
            "customer_email": "user4@company.in",
            "subject": "Invoice question",
            "body": "Please share GST invoice PDF.",
        },
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_script_and_language_detection_all_five_variants() -> None:
    clf = get_classifier()
    assert detect_script("मेरा पेमेंट फेल हो गया") == "Devanagari"
    assert detect_script("আমার অ্যাকাউন্ট হ্যাক হয়েছে") == "Bengali"
    assert clf.predict("Card se paisa kat gaya", "Aaj subah Rs 999 deduct ho gaye.").language == "hi-latn"
    assert clf.predict("Webhook kaj korche na", "Amar server e ERR_502 dekhacche.").language == "bn-latn"
    assert clf.predict("Invoice PDF missing", "We renewed our Growth plan yesterday.").language == "en"


def test_sla_boundary_exact_minute() -> None:
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    assert compute_sla_status("2026-12-23T12:15:00Z", "open", now=now).state == "warning"
    assert compute_sla_status("2026-12-23T12:16:00Z", "open", now=now).state == "ok"
    assert compute_sla_status("2026-12-23T11:59:00Z", "resolved", now=now).state == "warning"
