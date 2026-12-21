"""Ticket intake pipeline: ML classification, rule-based routing, and persistence."""

from __future__ import annotations

from pathlib import Path

from app.classifier import ClassificationResult, get_classifier
from app.db import get_connection, sla_due_iso, utc_now_iso
from app.routing import resolve_target_queue


def analyze_ticket(subject: str, body: str) -> ClassificationResult:
    """Classify language, script, category, urgency, and confidence."""
    return get_classifier().predict(subject, body)


def create_and_route_ticket(
    customer_name: str,
    customer_email: str,
    subject: str,
    body: str,
    source: str = "web",
    db_path: Path | None = None,
) -> dict[str, object]:
    """Classify, route via active rules (or triage on low confidence), and persist ticket."""
    analysis = analyze_ticket(subject, body)
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        target_queue, matched_rule = resolve_target_queue(
            conn,
            category=analysis.category,
            urgency=analysis.urgency,
            confidence=analysis.confidence,
        )

        queue_row = conn.execute(
            "SELECT slug, name, sla_minutes FROM queues WHERE slug = ?",
            (target_queue,),
        ).fetchone()
        sla_minutes = int(queue_row["sla_minutes"]) if queue_row else 60
        sla_due = sla_due_iso(sla_minutes)

        next_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM tickets").fetchone()[0]
        ticket_number = f"CEH-2026-{next_id:04d}"

        cursor = conn.execute(
            """
            INSERT INTO tickets (
                ticket_number, customer_name, customer_email, subject, source,
                language, script, category, urgency, confidence, queue_slug,
                status, sla_due_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
            """,
            (
                ticket_number,
                customer_name.strip(),
                customer_email.strip(),
                subject.strip(),
                source,
                analysis.language,
                analysis.script,
                analysis.category,
                analysis.urgency,
                analysis.confidence,
                target_queue,
                sla_due,
                now,
                now,
            ),
        )
        ticket_id = cursor.lastrowid

        conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'customer', ?, ?, 0, ?)
            """,
            (ticket_id, customer_name.strip(), body.strip(), now),
        )

        route_note = (
            f"Auto-classified as {analysis.language} ({analysis.script}), "
            f"category={analysis.category}, urgency={analysis.urgency}, "
            f"confidence={analysis.confidence:.2f}; routed to '{target_queue}'"
            + (f" via rule '{matched_rule}'." if matched_rule else " (low confidence -> triage).")
        )
        conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'system', 'Auto-Router', ?, 1, ?)
            """,
            (ticket_id, route_note, now),
        )
        conn.commit()

        return {
            "id": ticket_id,
            "ticket_number": ticket_number,
            "customer_name": customer_name.strip(),
            "customer_email": customer_email.strip(),
            "subject": subject.strip(),
            "language": analysis.language,
            "script": analysis.script,
            "category": analysis.category,
            "urgency": analysis.urgency,
            "confidence": analysis.confidence,
            "queue_slug": target_queue,
            "queue_name": queue_row["name"] if queue_row else target_queue,
            "matched_rule": matched_rule,
            "status": "open",
            "sla_due_at": sla_due,
            "created_at": now,
        }
