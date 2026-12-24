"""Seed sample agents/admins and trilingual sample tickets (idempotent)."""

from __future__ import annotations

import os
from pathlib import Path

from app.auth import ensure_user
from app.db import get_connection, init_db
from app.intake import create_and_route_ticket

SAMPLE_TICKETS = [
    ("Aarav Sharma", "aarav@company.in", "Double charge on invoice #INV-4012", "My card was charged Rs. 1,499 twice for the Growth plan this morning. Please refund."),
    ("Ananya Chatterjee", "ananya@company.in", "ইনভয়েস-এ দুবার টাকা কেটেছে", "নমস্কার, আমার কার্ড থেকে ₹৯৯৯ দুবার কেটে নিয়েছে। দয়া করে রিফান্ড করুন।"),
    ("Rohan Verma", "rohan@company.in", "Card se double paisa kat gaya", "Aaj subah mere card se Business plan ke Rs. 2,999 do baar deduct ho gaye."),
    ("Sohini Banerjee", "sohini@company.in", "Webhook kaj korche na", "Amar server e webhook data asche na, dashboard e ERR_502 dekhacche."),
    ("Debashish Roy", "debashish@company.in", "Account hacked and ransomware alert", "Urgent! Someone hacked my admin account and we see a ransomware note."),
    ("Priya Nair", "priya@company.in", "2FA लॉक हो गया है", "नया फोन लेने के बाद मुझे ऑथेंटिकेटर कोड नहीं मिल रहा है, कृपया अकाउंट रिकवर करें।"),
    ("Subhajit Das", "subhajit@company.in", "অ্যাকাউন্ট হ্যাক হয়েছে", "জরুরি সাহায্য চাই! কেউ আমার অ্যাডমিন অ্যাকাউন্ট হ্যাক করে পাসওয়ার্ড বদলে দিয়েছে।"),
    ("Neha Gupta", "neha@company.in", "Feature request: dark mode", "Agents work night shifts and would appreciate a dark mode option."),
]


def seed_all(db_path: Path | None = None) -> dict[str, int]:
    """Initialize DB, seed default users if missing, and seed sample tickets if DB is empty."""
    init_db(db_path)
    admin_pw = os.environ.get("HELPDESK_DEMO_ADMIN_PW", "admin123")
    agent_pw = os.environ.get("HELPDESK_DEMO_AGENT_PW", "agent123")

    with get_connection(db_path) as conn:
        ensure_user(conn, "admin", "Harsh Patel (Admin)", admin_pw, role="admin")
        ensure_user(conn, "agent_hi", "Aarav (Hindi/EN Agent)", agent_pw, role="agent")
        ensure_user(conn, "agent_bn", "Ananya (Bangla/EN Agent)", agent_pw, role="agent")
        conn.commit()
        existing_tickets = int(conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0])

    created = 0
    if existing_tickets == 0:
        for name, email, subj, body in SAMPLE_TICKETS:
            create_and_route_ticket(
                customer_name=name,
                customer_email=email,
                subject=subj,
                body=body,
                source="web",
                db_path=db_path,
            )
            created += 1

    return {"seeded_tickets": created, "existing_tickets": existing_tickets}


def main() -> None:
    res = seed_all()
    print(f"Seed complete: {res['seeded_tickets']} new sample tickets (existing: {res['existing_tickets']}).")
    print("Demo accounts: admin / admin123 (admin), agent_hi / agent123 (agent), agent_bn / agent123 (agent)")


if __name__ == "__main__":
    main()
