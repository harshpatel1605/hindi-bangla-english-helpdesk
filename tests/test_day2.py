"""Day 2 verification tests: classifier accuracy, editable routing rules, triage, and reroute feedback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import ensure_user
from app.db import get_connection, init_db
from app.main import app
from app.rate_limit import public_rate_limiter


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    public_rate_limiter.reset()
    db_file = tmp_path / "test_day2.db"
    monkeypatch.setenv("HELPDESK_DB_PATH", str(db_file))
    init_db(db_file)
    with get_connection(db_file) as conn:
        ensure_user(conn, "admin", "Test Admin", "admin123", role="admin")
        conn.commit()
    with TestClient(app) as c:
        c.post("/login", data={"username": "admin", "password": "admin123"})
        yield c, db_file


def test_eval_report_meets_95_percent_language_accuracy() -> None:
    eval_path = Path(__file__).resolve().parent.parent / "data" / "eval_report.json"
    assert eval_path.exists()
    report = json.loads(eval_path.read_text(encoding="utf-8"))
    for lang in ["en", "hi", "hi-latn", "bn", "bn-latn", "overall"]:
        assert report[lang]["language_accuracy"] >= 95.0


def test_low_confidence_ticket_routes_to_triage(client) -> None:
    c, _ = client
    resp = c.post(
        "/api/tickets",
        json={
            "customer_name": "Test User",
            "customer_email": "test@company.in",
            "subject": "Hello",
            "body": "xyz 12345 ???",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["queue_slug"] == "triage"
    assert data["confidence"] < 0.60


def test_editable_routing_rule_changes_target_queue(client) -> None:
    c, _ = client
    # Add a high-priority rule: urgent billing -> security (or account) to prove rule overrides default
    rule_resp = c.post(
        "/api/rules",
        json={
            "name": "High-Priority Billing Escalation",
            "category": "billing",
            "urgency": None,
            "min_confidence": 0.40,
            "target_queue_slug": "account",
            "priority": 5,
            "is_active": True,
        },
    )
    assert rule_resp.status_code == 201

    ticket_resp = c.post(
        "/api/tickets",
        json={
            "customer_name": "Rohan Verma",
            "customer_email": "rohan@company.in",
            "subject": "Double charge on invoice #INV-2040",
            "body": "My card was charged twice for the Growth plan this morning. Please refund.",
        },
    )
    assert ticket_resp.status_code == 201
    assert ticket_resp.json()["queue_slug"] == "account"


def test_agent_reroute_records_correction_and_ticket_history(client) -> None:
    c, db_file = client
    create_resp = c.post(
        "/api/tickets",
        json={
            "customer_name": "Sohini Banerjee",
            "customer_email": "sohini@company.in",
            "subject": "Webhook error hocche",
            "body": "Amar server e webhook kaj korche na, error asche ekhoni dekhun.",
        },
    )
    assert create_resp.status_code == 201
    ticket_id = create_resp.json()["id"]

    reroute_resp = c.post(
        f"/api/tickets/{ticket_id}/reroute",
        json={
            "agent_name": "Harsh Patel",
            "new_queue_slug": "security",
            "new_category": "security_incident",
            "new_urgency": "urgent",
            "reason": "Webhook logs exposed an API secret",
        },
    )
    assert reroute_resp.status_code == 200
    body = reroute_resp.json()
    assert body["old_queue_slug"] == "technical"
    assert body["new_queue_slug"] == "security"

    detail_resp = c.get(f"/tickets/{ticket_id}")
    assert detail_resp.status_code == 200
    assert "Webhook logs exposed an API secret" in detail_resp.text
    assert "Routing Audit" in detail_resp.text

    with get_connection(db_file) as conn:
        corr_count = conn.execute(
            "SELECT COUNT(*) FROM corrections WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()[0]
        assert corr_count == 1


def test_admin_page_renders_rules_and_accuracy(client) -> None:
    c, _ = client
    resp = c.get("/admin")
    assert resp.status_code == 200
    assert "Editable Routing Rules" in resp.text
    assert "Per-Language Classifier Accuracy" in resp.text
