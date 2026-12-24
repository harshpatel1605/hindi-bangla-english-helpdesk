"""Day 3 verification tests: agent workspace, SLA timers, replies/notes, drafted replies, and reports."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import ensure_user
from app.db import get_connection, init_db
from app.main import app
from app.rate_limit import public_rate_limiter
from app.sla import compute_sla_status


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    public_rate_limiter.reset()
    db_file = tmp_path / "test_day3.db"
    monkeypatch.setenv("HELPDESK_DB_PATH", str(db_file))
    init_db(db_file)
    with get_connection(db_file) as conn:
        ensure_user(conn, "admin", "Test Admin", "admin123", role="admin")
        conn.commit()
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "admin123"})
        yield c


def test_sla_timer_states() -> None:
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    assert compute_sla_status("2026-12-22T11:45:00Z", "open", now=now).state == "breached"
    assert compute_sla_status("2026-12-22T12:10:00Z", "open", now=now).state == "warning"
    assert compute_sla_status("2026-12-22T13:30:00Z", "open", now=now).state == "ok"
    assert compute_sla_status("2026-12-22T13:30:00Z", "resolved", now=now).state == "met"


def test_draft_reply_matches_customer_language_and_is_editable(client: TestClient) -> None:
    resp = client.post(
        "/api/tickets",
        json={
            "customer_name": "Ananya Chatterjee",
            "customer_email": "ananya@company.in",
            "subject": "ইনভয়েস-এ দুবার টাকা কেটেছে",
            "body": "নমস্কার, আমার কার্ড থেকে ₹৯৯৯ দুবার কেটে নিয়েছে। দয়া করে রিফান্ড করুন।",
        },
    )
    assert resp.status_code == 201
    ticket_id = resp.json()["id"]

    draft_resp = client.get(f"/api/tickets/{ticket_id}/draft")
    assert draft_resp.status_code == 200
    draft_data = draft_resp.json()
    assert draft_data["language"] == "bn"
    assert "নমস্কার Ananya Chatterjee" in draft_data["draft"]

    # Check HTML prefill in textarea for edit-before-send
    page = client.get(f"/tickets/{ticket_id}?draft=1")
    assert page.status_code == 200
    assert "নমস্কার Ananya Chatterjee" in page.text


def test_agent_reply_internal_note_and_status_lifecycle(client: TestClient) -> None:
    create = client.post(
        "/api/tickets",
        json={
            "customer_name": "Aarav Sharma",
            "customer_email": "aarav@company.in",
            "subject": "Card se double paisa kat gaya",
            "body": "Aaj subah mere card se Rs. 999 do baar deduct ho gaye. Please refund kar do.",
        },
    )
    assert create.status_code == 201
    ticket_id = create.json()["id"]

    # Add internal note
    note_resp = client.post(
        f"/api/tickets/{ticket_id}/reply",
        json={"agent_name": "Harsh Patel", "body": "Checking Razorpay settlement ID.", "is_internal_note": True},
    )
    assert note_resp.status_code == 201
    assert note_resp.json()["is_internal_note"] is True

    # Add public reply
    reply_resp = client.post(
        f"/api/tickets/{ticket_id}/reply",
        json={"agent_name": "Harsh Patel", "body": "Hi Aarav, refund initiate kar diya hai.", "is_internal_note": False},
    )
    assert reply_resp.status_code == 201

    # Update status to resolved
    status_resp = client.post(
        f"/api/tickets/{ticket_id}/status",
        json={"agent_name": "Harsh Patel", "status": "resolved"},
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "resolved"

    detail = client.get(f"/tickets/{ticket_id}")
    assert detail.status_code == 200
    assert "[INTERNAL NOTE]" in detail.text
    assert "Status Audit" in detail.text
    assert "SLA Met" in detail.text


def test_workspace_and_reports_pages_and_api(client: TestClient) -> None:
    t1 = client.post(
        "/api/tickets",
        json={
            "customer_name": "Sohini",
            "customer_email": "sohini@company.in",
            "subject": "Webhook kaj korche na",
            "body": "Amar server e webhook data asche na, ERR_502 dekhacche.",
        },
    ).json()
    t2 = client.post(
        "/api/tickets",
        json={
            "customer_name": "Rohan",
            "customer_email": "rohan@company.in",
            "subject": "Account hacked",
            "body": "Urgent! Someone hacked my admin account.",
        },
    ).json()

    # Reroute t1 so reports reflect 1 correction out of 2 tickets (50% routing accuracy)
    client.post(
        f"/api/tickets/{t1['id']}/reroute",
        json={"agent_name": "Harsh Patel", "new_queue_slug": "security", "reason": "Exposed token"},
    )

    ws = client.get("/workspace?queue_filter=security")
    assert ws.status_code == 200
    assert t2["ticket_number"] in ws.text

    rep_api = client.get("/api/reports")
    assert rep_api.status_code == 200
    rep = rep_api.json()
    assert rep["total_tickets"] == 2
    assert rep["rerouted_tickets"] == 1
    assert rep["routing_accuracy_pct"] == 50.0

    rep_html = client.get("/reports")
    assert rep_html.status_code == 200
    assert "Volume by Language" in rep_html.text
    assert "Volume by Category" in rep_html.text
