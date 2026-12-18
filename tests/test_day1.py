"""Day 1 verification tests: 600-ticket dataset, SQLite schema, and thin-slice intake."""

from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, init_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_helpdesk.db"
    monkeypatch.setenv("HELPDESK_DB_PATH", str(db_file))
    init_db(db_file)
    with TestClient(app) as c:
        yield c


def test_synthetic_dataset_has_600_balanced_tickets() -> None:
    dataset_path = Path(__file__).resolve().parent.parent / "data" / "synthetic_tickets_600.jsonl"
    assert dataset_path.exists()
    rows = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 600

    langs = Counter(r["language"] for r in rows)
    assert langs == {"en": 120, "hi": 120, "hi-latn": 120, "bn": 120, "bn-latn": 120}

    cats = Counter(r["category"] for r in rows)
    assert cats == {"billing": 120, "technical": 120, "security_incident": 120, "account": 120, "other": 120}

    for row in rows:
        assert row["subject"]
        assert row["body"]
        assert row["urgency"] in {"low", "medium", "high", "urgent"}
        if row["category"] == "security_incident":
            assert row["urgency"] in {"high", "urgent"}


def test_schema_creates_all_five_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "schema_test.db"
    init_db(db_file)
    with get_connection(db_file) as conn:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {"queues", "routing_rules", "tickets", "messages", "corrections"}.issubset(tables)
        assert conn.execute("SELECT COUNT(*) FROM queues").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM routing_rules").fetchone()[0] >= 5


def test_security_ticket_routes_urgent_to_security_queue(client: TestClient) -> None:
    resp = client.post(
        "/api/tickets",
        json={
            "customer_name": "Debashish Roy",
            "customer_email": "debashish@company.in",
            "subject": "Account hacked and ransomware alert",
            "body": "Urgent! Someone hacked my admin account and we see a ransomware note.",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["category"] == "security_incident"
    assert data["urgency"] == "urgent"
    assert data["queue_slug"] == "security"
    assert data["ticket_number"].startswith("CEH-2026-")


def test_hindi_form_submission_lands_in_billing_queue(client: TestClient) -> None:
    resp = client.post(
        "/tickets",
        data={
            "customer_name": "Aarav Sharma",
            "customer_email": "aarav@company.in",
            "subject": "इनवॉइस पर दो बार पेमेंट कट गया",
            "body": "नमस्ते, मेरे कार्ड से बिल का रिफंड अभी तक नहीं आया है।",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "CEH-2026-" in resp.text
    assert "billing" in resp.text


def test_banglish_technical_ticket_detected(client: TestClient) -> None:
    resp = client.post(
        "/api/tickets",
        json={
            "customer_name": "Sohini Banerjee",
            "customer_email": "sohini@company.in",
            "subject": "Webhook error hocche",
            "body": "Amar server e webhook kaj korche na, error asche ekhoni dekhun.",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["language"] == "bn-latn"
    assert data["category"] == "technical"
    assert data["queue_slug"] == "technical"


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["queues"] == 6
