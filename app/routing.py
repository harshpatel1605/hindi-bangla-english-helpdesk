"""Routing rule evaluation, admin CRUD, and agent reroute/correction recording."""

from __future__ import annotations

import sqlite3

from app.db import sla_due_iso, utc_now_iso
from app.settings import load_settings


def resolve_target_queue(
    conn: sqlite3.Connection,
    category: str,
    urgency: str,
    confidence: float,
) -> tuple[str, str | None]:
    """Evaluate active routing rules by priority; fall back to triage on low confidence."""
    settings = load_settings()
    rules = conn.execute(
        """
        SELECT * FROM routing_rules
        WHERE is_active = 1
        ORDER BY priority ASC, id ASC
        """
    ).fetchall()

    for rule in rules:
        cat_ok = rule["category"] is None or rule["category"] == category
        urg_ok = rule["urgency"] is None or rule["urgency"] == urgency
        min_conf = max(float(rule["min_confidence"]), settings.triage_confidence_threshold)
        # Allow security_incident rules with explicit lower min_confidence to override global threshold
        if rule["category"] == "security_incident":
            min_conf = float(rule["min_confidence"])
        if cat_ok and urg_ok and confidence >= min_conf:
            return str(rule["target_queue_slug"]), str(rule["name"])

    return "triage", None


def list_rules(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return all routing rules ordered by priority."""
    return conn.execute(
        """
        SELECT r.*, q.name AS queue_name
        FROM routing_rules r
        JOIN queues q ON q.slug = r.target_queue_slug
        ORDER BY r.priority ASC, r.id ASC
        """
    ).fetchall()


def create_rule(
    conn: sqlite3.Connection,
    name: str,
    category: str | None,
    urgency: str | None,
    min_confidence: float,
    target_queue_slug: str,
    priority: int,
) -> int:
    """Create a new routing rule."""
    cur = conn.execute(
        """
        INSERT INTO routing_rules (name, category, urgency, min_confidence, target_queue_slug, priority)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            name.strip(),
            category or None,
            urgency or None,
            max(0.0, min(1.0, float(min_confidence))),
            target_queue_slug,
            int(priority),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def update_rule(
    conn: sqlite3.Connection,
    rule_id: int,
    name: str,
    category: str | None,
    urgency: str | None,
    min_confidence: float,
    target_queue_slug: str,
    priority: int,
    is_active: bool,
) -> None:
    """Update an existing routing rule."""
    conn.execute(
        """
        UPDATE routing_rules
        SET name = ?, category = ?, urgency = ?, min_confidence = ?,
            target_queue_slug = ?, priority = ?, is_active = ?
        WHERE id = ?
        """,
        (
            name.strip(),
            category or None,
            urgency or None,
            max(0.0, min(1.0, float(min_confidence))),
            target_queue_slug,
            int(priority),
            1 if is_active else 0,
            rule_id,
        ),
    )
    conn.commit()


def toggle_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    """Toggle active status of a routing rule."""
    conn.execute(
        "UPDATE routing_rules SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?",
        (rule_id,),
    )
    conn.commit()


def reroute_ticket(
    conn: sqlite3.Connection,
    ticket_id: int,
    agent_name: str,
    new_queue_slug: str,
    new_category: str | None = None,
    new_urgency: str | None = None,
    reason: str = "",
) -> dict[str, object]:
    """Record an agent correction/reroute, update ticket, and append system audit message."""
    ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if ticket is None:
        raise ValueError(f"Ticket {ticket_id} not found")

    final_category = new_category or ticket["category"]
    final_urgency = new_urgency or ticket["urgency"]
    now = utc_now_iso()

    queue_row = conn.execute(
        "SELECT sla_minutes FROM queues WHERE slug = ?",
        (new_queue_slug,),
    ).fetchone()
    if queue_row is None:
        raise ValueError(f"Queue '{new_queue_slug}' not found")

    sla_due = sla_due_iso(int(queue_row["sla_minutes"]))

    conn.execute(
        """
        INSERT INTO corrections (
            ticket_id, agent_name,
            old_category, new_category,
            old_urgency, new_urgency,
            old_queue_slug, new_queue_slug,
            reason, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticket_id,
            agent_name.strip() or "Agent",
            ticket["category"],
            final_category,
            ticket["urgency"],
            final_urgency,
            ticket["queue_slug"],
            new_queue_slug,
            reason.strip(),
            now,
        ),
    )

    conn.execute(
        """
        UPDATE tickets
        SET queue_slug = ?, category = ?, urgency = ?, sla_due_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_queue_slug, final_category, final_urgency, sla_due, now, ticket_id),
    )

    audit_parts = [
        f"Rerouted by {agent_name.strip() or 'Agent'}:",
        f"queue {ticket['queue_slug']} -> {new_queue_slug}",
    ]
    if final_category != ticket["category"]:
        audit_parts.append(f"category {ticket['category']} -> {final_category}")
    if final_urgency != ticket["urgency"]:
        audit_parts.append(f"urgency {ticket['urgency']} -> {final_urgency}")
    if reason.strip():
        audit_parts.append(f"(reason: {reason.strip()})")

    conn.execute(
        """
        INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
        VALUES (?, 'system', 'Routing Audit', ?, 1, ?)
        """,
        (ticket_id, " | ".join(audit_parts), now),
    )
    conn.commit()

    return {
        "ticket_id": ticket_id,
        "ticket_number": ticket["ticket_number"],
        "old_queue_slug": ticket["queue_slug"],
        "new_queue_slug": new_queue_slug,
        "old_category": ticket["category"],
        "new_category": final_category,
        "old_urgency": ticket["urgency"],
        "new_urgency": final_urgency,
        "reason": reason.strip(),
        "created_at": now,
    }
