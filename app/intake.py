"""Thin-slice ticket intake, baseline script/language detection, and rule-based routing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.db import get_connection, sla_due_iso, utc_now_iso

HINGLISH_MARKERS = {
    "mera", "mere", "meri", "hai", "hain", "nahi", "kya", "kaise", "karo", "krdo",
    "paise", "kat", "gaya", "gaye", "ho", "raha", "rahi", "jaldi", "turant", "bhai",
    "bhaiya", "pehle", "baad", "chahiye", "hum", "aap", "bhej", "dikha",
}

BANGLISH_MARKERS = {
    "amar", "amader", "taka", "kete", "niyeche", "hocche", "korche", "korun", "kivabe",
    "kotha", "bolte", "ekhoni", "ektu", "dada", "lagbe", "ache", "parchi", "dekhacche",
    "aschi", "asche", "jacche", "kintu", "ebong", "jonno", "taratari", "bhalo",
}

CATEGORY_KEYWORDS = {
    "security_incident": {
        "hack", "hacked", "ransomware", "phishing", "breach", "unauthorized", "leaked",
        "secret key", "otp", "brute", "फिशिंग", "रैनसमवेयर", "हैक", "ফিশিং", "হ্যাক",
        "র‍্যানসমওয়্যার", "ochena", "anjaan",
    },
    "billing": {
        "invoice", "refund", "gst", "gstin", "payment", "upi", "card", "charge", "charged",
        "debit", "billing", "renewal", "bill", "इनवॉइस", "रिफंड", "पेमेंट", "बिल",
        "ইনভয়েস", "রিফান্ড", "পেমেন্ট", "টাকা", "paisa", "taka",
    },
    "technical": {
        "error", "err_", "bug", "crash", "webhook", "api", "timeout", "sso", "export",
        "csv", "freeze", "hang", "redirect", "एरर", "वेबहुक", "लॉगिन", "এরর", "ওয়েবহুক",
    },
    "account": {
        "2fa", "authenticator", "locked out", "invite", "seat", "ownership", "profile",
        "deactivate", "password", "অ্যাকাউন্ট", "অথেনটিকেটর", "अकाउंट", "ओनरशिप",
    },
}

URGENT_KEYWORDS = {
    "hack", "hacked", "ransomware", "phishing", "breach", "secret key", "lock", "freeze",
    "urgent", "immediately", "turant", "ekhoni", "तुरंत", "জরুরি", "এখনই", "হ্যাক", "हैक",
}


@dataclass(frozen=True)
class TicketAnalysis:
    language: str
    script: str
    category: str
    urgency: str
    confidence: float


def detect_script_and_language(text: str) -> tuple[str, str]:
    """Detect primary script and language (including Hinglish/Banglish markers)."""
    devanagari = len(re.findall(r"[\u0900-\u097F]", text))
    bengali = len(re.findall(r"[\u0980-\u09FF]", text))
    latin = len(re.findall(r"[A-Za-z]", text))

    if devanagari > bengali and devanagari >= 3:
        return ("hi", "Devanagari")
    if bengali > devanagari and bengali >= 3:
        return ("bn", "Bengali")

    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    hi_hits = len(tokens & HINGLISH_MARKERS)
    bn_hits = len(tokens & BANGLISH_MARKERS)

    if bn_hits > hi_hits and bn_hits >= 2:
        return ("bn-latn", "Latin")
    if hi_hits > bn_hits and hi_hits >= 2:
        return ("hi-latn", "Latin")
    if latin > 0:
        return ("en", "Latin")
    return ("en", "Mixed")


def analyze_ticket(subject: str, body: str) -> TicketAnalysis:
    """Run baseline language, category, and urgency classification for Day 1 thin slice."""
    combined = f"{subject} {body}".strip()
    language, script = detect_script_and_language(combined)
    lowered = combined.lower()

    best_category = "other"
    best_hits = 0
    for cat, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_category = cat

    confidence = min(0.95, 0.45 + 0.15 * best_hits) if best_hits > 0 else 0.45

    if best_category == "security_incident" or any(kw in lowered for kw in URGENT_KEYWORDS):
        urgency = "urgent"
    elif best_category in {"billing", "technical"} and best_hits >= 2:
        urgency = "high"
    elif best_hits >= 1:
        urgency = "medium"
    else:
        urgency = "low"

    return TicketAnalysis(
        language=language,
        script=script,
        category=best_category,
        urgency=urgency,
        confidence=round(confidence, 2),
    )


def create_and_route_ticket(
    customer_name: str,
    customer_email: str,
    subject: str,
    body: str,
    source: str = "web",
    db_path: Path | None = None,
) -> dict[str, object]:
    """Classify, route via active rules, and persist a new ticket + initial message."""
    analysis = analyze_ticket(subject, body)
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        rules = conn.execute(
            """
            SELECT * FROM routing_rules
            WHERE is_active = 1
            ORDER BY priority ASC, id ASC
            """
        ).fetchall()

        target_queue = "triage"
        for rule in rules:
            cat_match = rule["category"] is None or rule["category"] == analysis.category
            urg_match = rule["urgency"] is None or rule["urgency"] == analysis.urgency
            conf_match = analysis.confidence >= float(rule["min_confidence"])
            if cat_match and urg_match and conf_match:
                target_queue = rule["target_queue_slug"]
                break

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
            "status": "open",
            "sla_due_at": sla_due,
            "created_at": now,
        }
