"""Operational reports: volume by language/category, routing accuracy, and response times."""

from __future__ import annotations

import sqlite3

from app.sla import parse_iso_utc


def build_reports(conn: sqlite3.Connection) -> dict[str, object]:
    """Compute helpdesk volume, routing accuracy from corrections, and response times."""
    total_tickets = int(conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0])

    by_language = [
        {"language": r["language"], "count": int(r["cnt"])}
        for r in conn.execute(
            "SELECT language, COUNT(*) AS cnt FROM tickets GROUP BY language ORDER BY cnt DESC"
        ).fetchall()
    ]

    by_category = [
        {"category": r["category"], "count": int(r["cnt"])}
        for r in conn.execute(
            "SELECT category, COUNT(*) AS cnt FROM tickets GROUP BY category ORDER BY cnt DESC"
        ).fetchall()
    ]

    by_status = [
        {"status": r["status"], "count": int(r["cnt"])}
        for r in conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM tickets GROUP BY status ORDER BY cnt DESC"
        ).fetchall()
    ]

    rerouted_tickets = int(
        conn.execute("SELECT COUNT(DISTINCT ticket_id) FROM corrections").fetchone()[0]
    )
    total_corrections = int(conn.execute("SELECT COUNT(*) FROM corrections").fetchone()[0])
    routing_accuracy_pct = (
        round(100.0 * (total_tickets - rerouted_tickets) / total_tickets, 2)
        if total_tickets > 0
        else 100.0
    )

    first_reply_rows = conn.execute(
        """
        SELECT t.created_at AS ticket_created, MIN(m.created_at) AS first_reply
        FROM tickets t
        JOIN messages m ON m.ticket_id = t.id
        WHERE m.sender_type = 'agent' AND m.is_internal_note = 0
        GROUP BY t.id
        """
    ).fetchall()

    first_response_minutes: list[float] = []
    for row in first_reply_rows:
        delta = parse_iso_utc(row["first_reply"]) - parse_iso_utc(row["ticket_created"])
        first_response_minutes.append(max(0.0, delta.total_seconds() / 60.0))

    avg_first_response_min = (
        round(sum(first_response_minutes) / len(first_response_minutes), 1)
        if first_response_minutes
        else None
    )

    resolved_rows = conn.execute(
        """
        SELECT created_at, updated_at
        FROM tickets
        WHERE status IN ('resolved', 'closed')
        """
    ).fetchall()
    resolution_minutes: list[float] = []
    for row in resolved_rows:
        delta = parse_iso_utc(row["updated_at"]) - parse_iso_utc(row["created_at"])
        resolution_minutes.append(max(0.0, delta.total_seconds() / 60.0))

    avg_resolution_min = (
        round(sum(resolution_minutes) / len(resolution_minutes), 1)
        if resolution_minutes
        else None
    )

    recent_corrections = [
        dict(r)
        for r in conn.execute(
            """
            SELECT c.*, t.ticket_number, t.subject
            FROM corrections c
            JOIN tickets t ON t.id = c.ticket_id
            ORDER BY c.id DESC
            LIMIT 20
            """
        ).fetchall()
    ]

    return {
        "total_tickets": total_tickets,
        "by_language": by_language,
        "by_category": by_category,
        "by_status": by_status,
        "rerouted_tickets": rerouted_tickets,
        "total_corrections": total_corrections,
        "routing_accuracy_pct": routing_accuracy_pct,
        "responded_ticket_count": len(first_response_minutes),
        "avg_first_response_min": avg_first_response_min,
        "resolved_ticket_count": len(resolution_minutes),
        "avg_resolution_min": avg_resolution_min,
        "recent_corrections": recent_corrections,
    }
