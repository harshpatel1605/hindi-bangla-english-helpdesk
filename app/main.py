"""FastAPI entrypoint for the Hindi, Bangla and English helpdesk."""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

from app.auth import (
    SESSION_COOKIE,
    authenticate_user,
    create_session_token,
    get_current_user,
    require_admin,
    require_user,
)
from app.db import get_connection, init_db, utc_now_iso
from app.drafter import draft_reply
from app.intake import create_and_route_ticket
from app.rate_limit import enforce_public_rate_limit
from app.reports import build_reports
from app.routing import create_rule, list_rules, reroute_ticket, toggle_rule, update_rule
from app.settings import BASE_DIR, load_settings
from app.sla import compute_sla_status

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

CATEGORIES = ["billing", "technical", "security_incident", "account", "other"]
URGENCIES = ["low", "medium", "high", "urgent"]
STATUSES = ["open", "in_progress", "waiting", "resolved", "closed"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Cehpoint Trilingual Helpdesk",
    version="1.0.0",
    lifespan=lifespan,
)


class TicketCreatePayload(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: str = Field(min_length=3, max_length=160)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    source: str = Field(default="email_json", pattern="^(web|email_json)$")

    @field_validator("customer_name", "subject", "body")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Field cannot be blank.")
        return v.strip()

    @field_validator("customer_email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        cleaned = v.strip()
        if not EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address.")
        return cleaned


class ReroutePayload(BaseModel):
    agent_name: str = Field(default="Agent", min_length=1, max_length=100)
    new_queue_slug: str = Field(min_length=1, max_length=50)
    new_category: str | None = Field(default=None)
    new_urgency: str | None = Field(default=None)
    reason: str = Field(default="", max_length=500)


class ReplyPayload(BaseModel):
    agent_name: str = Field(default="Agent", min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=5000)
    is_internal_note: bool = Field(default=False)


class StatusPayload(BaseModel):
    agent_name: str = Field(default="Agent", min_length=1, max_length=100)
    status: str = Field(pattern="^(open|in_progress|waiting|resolved|closed)$")


class RulePayload(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    category: str | None = Field(default=None)
    urgency: str | None = Field(default=None)
    min_confidence: float = Field(default=0.60, ge=0.0, le=1.0)
    target_queue_slug: str = Field(min_length=1, max_length=50)
    priority: int = Field(default=100, ge=1, le=9999)
    is_active: bool = Field(default=True)


def _load_eval_report() -> dict[str, dict[str, float | int]]:
    eval_path = BASE_DIR / "data" / "eval_report.json"
    if eval_path.exists():
        return json.loads(eval_path.read_text(encoding="utf-8"))
    return {}


def _attach_sla(rows: list[object]) -> list[dict[str, object]]:
    enriched: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        sla = compute_sla_status(str(item["sla_due_at"]), str(item["status"]))
        item["sla_label"] = sla.label
        item["sla_state"] = sla.state
        enriched.append(item)
    return enriched


def _html_auth_or_redirect(request: Request, admin_only: bool = False) -> dict[str, object] | RedirectResponse:
    user = get_current_user(request)
    if user is None:
        return RedirectResponse(url=f"/login?next_url={request.url.path}", status_code=303)
    if admin_only and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin role required.")
    return user


@app.get("/health")
def health() -> dict[str, object]:
    """Return service health, queue count, and ticket count."""
    with get_connection() as conn:
        queue_count = conn.execute("SELECT COUNT(*) FROM queues").fetchone()[0]
        ticket_count = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    return {"status": "ok", "queues": queue_count, "tickets": ticket_count}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next_url: str = "/workspace", error: str = "") -> HTMLResponse:
    """Render agent/admin login form."""
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"next_url": next_url, "error": error},
    )


@app.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/workspace"),
):
    """Authenticate agent/admin and set signed HTTP-only session cookie."""
    with get_connection() as conn:
        user = authenticate_user(conn, username, password)
    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"next_url": next_url, "error": "Invalid username or password."},
            status_code=401,
        )
    safe_next = next_url if next_url.startswith("/") else "/workspace"
    resp = RedirectResponse(url=safe_next, status_code=303)
    resp.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(user),
        httponly=True,
        samesite="lax",
    )
    return resp


@app.post("/logout")
def logout() -> RedirectResponse:
    """Clear session cookie and return to public home page."""
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    created: str | None = None,
    queue: str | None = None,
    queue_filter: str | None = None,
) -> HTMLResponse:
    """Render the public ticket submission form and live queue view."""
    user = get_current_user(request)
    with get_connection() as conn:
        queues = conn.execute(
            """
            SELECT q.slug, q.name, q.description, q.sla_minutes,
                   COUNT(t.id) AS ticket_count
            FROM queues q
            LEFT JOIN tickets t ON t.queue_slug = q.slug
            GROUP BY q.id
            ORDER BY q.id ASC
            """
        ).fetchall()

        if queue_filter:
            raw_tickets = conn.execute(
                """
                SELECT t.*, q.name AS queue_name
                FROM tickets t
                JOIN queues q ON q.slug = t.queue_slug
                WHERE t.queue_slug = ?
                ORDER BY t.id DESC
                LIMIT 50
                """,
                (queue_filter,),
            ).fetchall()
        else:
            raw_tickets = conn.execute(
                """
                SELECT t.*, q.name AS queue_name
                FROM tickets t
                JOIN queues q ON q.slug = t.queue_slug
                ORDER BY t.id DESC
                LIMIT 50
                """
            ).fetchall()

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "queues": queues,
            "tickets": _attach_sla(raw_tickets),
            "created_ticket": created,
            "created_queue": queue,
            "queue_filter": queue_filter,
            "current_user": user,
        },
    )


@app.post("/tickets", dependencies=[Depends(enforce_public_rate_limit)])
def submit_ticket_form(
    customer_name: str = Form(...),
    customer_email: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
) -> RedirectResponse:
    """Handle HTML form ticket submission with validation and rate limiting."""
    name_clean = customer_name.strip()
    email_clean = customer_email.strip()
    subject_clean = subject.strip()
    body_clean = body.strip()

    if not name_clean or not subject_clean or not body_clean:
        raise HTTPException(status_code=400, detail="Name, subject, and message are required.")
    if not EMAIL_RE.match(email_clean):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(subject_clean) > 200 or len(body_clean) > 5000:
        raise HTTPException(status_code=400, detail="Subject or message exceeds maximum length.")

    ticket = create_and_route_ticket(
        customer_name=name_clean,
        customer_email=email_clean,
        subject=subject_clean,
        body=body_clean,
        source="web",
    )
    return RedirectResponse(
        url=f"/?created={ticket['ticket_number']}&queue={ticket['queue_slug']}",
        status_code=303,
    )


@app.post("/api/tickets", status_code=201, dependencies=[Depends(enforce_public_rate_limit)])
def submit_ticket_api(payload: TicketCreatePayload) -> dict[str, object]:
    """Accept JSON ticket intake (email-style JSON import) with validation and rate limiting."""
    return create_and_route_ticket(
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        subject=payload.subject,
        body=payload.body,
        source=payload.source,
    )


@app.get("/workspace", response_class=HTMLResponse)
def workspace(
    request: Request,
    queue_filter: str | None = None,
    status_filter: str | None = None,
):
    """Render the agent workspace with queue/status filters and SLA timers."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth

    with get_connection() as conn:
        queues = conn.execute(
            """
            SELECT q.slug, q.name, q.sla_minutes, COUNT(t.id) AS ticket_count
            FROM queues q
            LEFT JOIN tickets t ON t.queue_slug = q.slug
            GROUP BY q.id
            ORDER BY q.id ASC
            """
        ).fetchall()

        clauses: list[str] = []
        params: list[object] = []
        if queue_filter:
            clauses.append("t.queue_slug = ?")
            params.append(queue_filter)
        if status_filter:
            clauses.append("t.status = ?")
            params.append(status_filter)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        raw_tickets = conn.execute(
            f"""
            SELECT t.*, q.name AS queue_name
            FROM tickets t
            JOIN queues q ON q.slug = t.queue_slug
            {where_sql}
            ORDER BY CASE t.urgency
                WHEN 'urgent' THEN 1
                WHEN 'high' THEN 2
                WHEN 'medium' THEN 3
                ELSE 4
            END, t.id DESC
            LIMIT 100
            """,
            params,
        ).fetchall()

    return templates.TemplateResponse(
        request=request,
        name="workspace.html",
        context={
            "queues": queues,
            "tickets": _attach_sla(raw_tickets),
            "statuses": STATUSES,
            "queue_filter": queue_filter,
            "status_filter": status_filter,
            "current_user": auth,
        },
    )


@app.get("/tickets/{ticket_id}", response_class=HTMLResponse)
def ticket_detail(
    request: Request,
    ticket_id: int,
    rerouted: int = 0,
    replied: int = 0,
    status_updated: int = 0,
    draft: int = 0,
):
    """Render ticket thread, SLA timer, reply drafter, status control, and reroute form."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth

    with get_connection() as conn:
        ticket_row = conn.execute(
            """
            SELECT t.*, q.name AS queue_name
            FROM tickets t
            JOIN queues q ON q.slug = t.queue_slug
            WHERE t.id = ?
            """,
            (ticket_id,),
        ).fetchone()
        if ticket_row is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")

        messages = conn.execute(
            "SELECT * FROM messages WHERE ticket_id = ? ORDER BY id ASC",
            (ticket_id,),
        ).fetchall()
        corrections = conn.execute(
            "SELECT * FROM corrections WHERE ticket_id = ? ORDER BY id DESC",
            (ticket_id,),
        ).fetchall()
        queues = conn.execute("SELECT slug, name FROM queues ORDER BY id ASC").fetchall()

    ticket = dict(ticket_row)
    sla = compute_sla_status(str(ticket["sla_due_at"]), str(ticket["status"]))
    ticket["sla_label"] = sla.label
    ticket["sla_state"] = sla.state

    draft_text = ""
    if draft:
        first_customer_msg = next(
            (m["body"] for m in messages if m["sender_type"] == "customer"),
            "",
        )
        draft_text = draft_reply(
            customer_name=str(ticket["customer_name"]),
            ticket_number=str(ticket["ticket_number"]),
            language=str(ticket["language"]),
            category=str(ticket["category"]),
            subject=str(ticket["subject"]),
            customer_message=str(first_customer_msg),
        )

    return templates.TemplateResponse(
        request=request,
        name="ticket_detail.html",
        context={
            "ticket": ticket,
            "messages": messages,
            "corrections": corrections,
            "queues": queues,
            "categories": CATEGORIES,
            "urgencies": URGENCIES,
            "statuses": STATUSES,
            "rerouted": bool(rerouted),
            "replied": bool(replied),
            "status_updated": bool(status_updated),
            "draft_text": draft_text,
            "current_user": auth,
        },
    )


@app.get("/api/tickets/{ticket_id}/draft", dependencies=[Depends(require_user)])
def draft_reply_api(ticket_id: int) -> dict[str, str]:
    """Generate an editable reply draft in the customer's language."""
    with get_connection() as conn:
        ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        first_msg = conn.execute(
            "SELECT body FROM messages WHERE ticket_id = ? AND sender_type = 'customer' ORDER BY id ASC LIMIT 1",
            (ticket_id,),
        ).fetchone()

    text = draft_reply(
        customer_name=str(ticket["customer_name"]),
        ticket_number=str(ticket["ticket_number"]),
        language=str(ticket["language"]),
        category=str(ticket["category"]),
        subject=str(ticket["subject"]),
        customer_message=str(first_msg["body"]) if first_msg else "",
    )
    return {"ticket_id": str(ticket_id), "language": str(ticket["language"]), "draft": text}


@app.post("/tickets/{ticket_id}/reply")
def reply_ticket_form(
    request: Request,
    ticket_id: int,
    agent_name: str = Form("Agent"),
    body: str = Form(...),
    is_internal_note: str | None = Form(None),
) -> RedirectResponse:
    """Save an agent reply or internal note on a ticket."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth
    if not body.strip():
        raise HTTPException(status_code=400, detail="Reply body cannot be empty.")

    now = utc_now_iso()
    internal = 1 if is_internal_note == "on" else 0
    sender = str(auth.get("display_name") or agent_name).strip()
    with get_connection() as conn:
        ticket = conn.execute("SELECT id, status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")

        conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'agent', ?, ?, ?, ?)
            """,
            (ticket_id, sender, body.strip(), internal, now),
        )
        if not internal and ticket["status"] == "open":
            conn.execute(
                "UPDATE tickets SET status = 'in_progress', updated_at = ? WHERE id = ?",
                (now, ticket_id),
            )
        else:
            conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now, ticket_id))
        conn.commit()

    return RedirectResponse(url=f"/tickets/{ticket_id}?replied=1", status_code=303)


@app.post("/api/tickets/{ticket_id}/reply", status_code=201, dependencies=[Depends(require_user)])
def reply_ticket_api(ticket_id: int, payload: ReplyPayload) -> dict[str, object]:
    """JSON endpoint to add an agent reply or internal note."""
    now = utc_now_iso()
    internal = 1 if payload.is_internal_note else 0
    with get_connection() as conn:
        ticket = conn.execute("SELECT id, status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")

        cur = conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'agent', ?, ?, ?, ?)
            """,
            (ticket_id, payload.agent_name.strip(), payload.body.strip(), internal, now),
        )
        if not internal and ticket["status"] == "open":
            conn.execute(
                "UPDATE tickets SET status = 'in_progress', updated_at = ? WHERE id = ?",
                (now, ticket_id),
            )
        else:
            conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now, ticket_id))
        conn.commit()
    return {"message_id": cur.lastrowid, "is_internal_note": bool(internal), "created_at": now}


@app.post("/tickets/{ticket_id}/status")
def update_status_form(
    request: Request,
    ticket_id: int,
    agent_name: str = Form("Agent"),
    status: str = Form(...),
) -> RedirectResponse:
    """Update ticket status and log audit note."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth
    if status not in STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status.")

    now = utc_now_iso()
    actor = str(auth.get("display_name") or agent_name).strip()
    with get_connection() as conn:
        ticket = conn.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        conn.execute(
            "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, ticket_id),
        )
        conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'system', 'Status Audit', ?, 1, ?)
            """,
            (ticket_id, f"{actor} changed status: {ticket['status']} -> {status}", now),
        )
        conn.commit()
    return RedirectResponse(url=f"/tickets/{ticket_id}?status_updated=1", status_code=303)


@app.post("/api/tickets/{ticket_id}/status", dependencies=[Depends(require_user)])
def update_status_api(ticket_id: int, payload: StatusPayload) -> dict[str, object]:
    """JSON endpoint to update ticket status."""
    now = utc_now_iso()
    with get_connection() as conn:
        ticket = conn.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        old_status = ticket["status"]
        conn.execute(
            "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
            (payload.status, now, ticket_id),
        )
        conn.execute(
            """
            INSERT INTO messages (ticket_id, sender_type, sender_name, body, is_internal_note, created_at)
            VALUES (?, 'system', 'Status Audit', ?, 1, ?)
            """,
            (ticket_id, f"{payload.agent_name.strip()} changed status: {old_status} -> {payload.status}", now),
        )
        conn.commit()
    return {"ticket_id": ticket_id, "old_status": old_status, "status": payload.status}


@app.post("/tickets/{ticket_id}/reroute")
def reroute_ticket_form(
    request: Request,
    ticket_id: int,
    agent_name: str = Form("Agent"),
    new_queue_slug: str = Form(...),
    new_category: str = Form(""),
    new_urgency: str = Form(""),
    reason: str = Form(""),
) -> RedirectResponse:
    """Handle agent reroute/correction form submission."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth
    actor = str(auth.get("display_name") or agent_name).strip()
    try:
        with get_connection() as conn:
            reroute_ticket(
                conn,
                ticket_id=ticket_id,
                agent_name=actor,
                new_queue_slug=new_queue_slug,
                new_category=new_category or None,
                new_urgency=new_urgency or None,
                reason=reason,
            )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return RedirectResponse(url=f"/tickets/{ticket_id}?rerouted=1", status_code=303)


@app.post("/api/tickets/{ticket_id}/reroute", dependencies=[Depends(require_user)])
def reroute_ticket_api(ticket_id: int, payload: ReroutePayload) -> dict[str, object]:
    """JSON endpoint to reroute/correct a ticket and record feedback."""
    try:
        with get_connection() as conn:
            return reroute_ticket(
                conn,
                ticket_id=ticket_id,
                agent_name=payload.agent_name,
                new_queue_slug=payload.new_queue_slug,
                new_category=payload.new_category,
                new_urgency=payload.new_urgency,
                reason=payload.reason,
            )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request):
    """Render the operational reports page."""
    auth = _html_auth_or_redirect(request)
    if isinstance(auth, RedirectResponse):
        return auth
    with get_connection() as conn:
        report = build_reports(conn)
    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={"report": report, "current_user": auth},
    )


@app.get("/api/reports", dependencies=[Depends(require_user)])
def reports_api() -> dict[str, object]:
    """Return helpdesk metrics as JSON."""
    with get_connection() as conn:
        return build_reports(conn)


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, saved: int = 0):
    """Render editable routing rules, classifier accuracy, and recent corrections (admin only)."""
    auth = _html_auth_or_redirect(request, admin_only=True)
    if isinstance(auth, RedirectResponse):
        return auth

    settings = load_settings()
    with get_connection() as conn:
        rules = list_rules(conn)
        queues = conn.execute("SELECT slug, name FROM queues ORDER BY id ASC").fetchall()
        corrections = conn.execute(
            """
            SELECT c.*, t.ticket_number, t.subject
            FROM corrections c
            JOIN tickets t ON t.id = c.ticket_id
            ORDER BY c.id DESC
            LIMIT 25
            """
        ).fetchall()

    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "rules": rules,
            "queues": queues,
            "categories": CATEGORIES,
            "urgencies": URGENCIES,
            "corrections": corrections,
            "eval_report": _load_eval_report(),
            "settings": settings,
            "saved": bool(saved),
            "current_user": auth,
        },
    )


@app.post("/admin/rules")
def create_rule_form(
    request: Request,
    name: str = Form(...),
    category: str = Form(""),
    urgency: str = Form(""),
    min_confidence: float = Form(0.60),
    target_queue_slug: str = Form(...),
    priority: int = Form(100),
) -> RedirectResponse:
    """Create a routing rule from the admin form."""
    auth = _html_auth_or_redirect(request, admin_only=True)
    if isinstance(auth, RedirectResponse):
        return auth
    with get_connection() as conn:
        create_rule(
            conn,
            name=name,
            category=category or None,
            urgency=urgency or None,
            min_confidence=min_confidence,
            target_queue_slug=target_queue_slug,
            priority=priority,
        )
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@app.post("/admin/rules/{rule_id}/update")
def update_rule_form(
    request: Request,
    rule_id: int,
    name: str = Form(...),
    category: str = Form(""),
    urgency: str = Form(""),
    min_confidence: float = Form(0.60),
    target_queue_slug: str = Form(...),
    priority: int = Form(100),
    is_active: str | None = Form(None),
) -> RedirectResponse:
    """Update an existing routing rule from the admin form."""
    auth = _html_auth_or_redirect(request, admin_only=True)
    if isinstance(auth, RedirectResponse):
        return auth
    with get_connection() as conn:
        update_rule(
            conn,
            rule_id=rule_id,
            name=name,
            category=category or None,
            urgency=urgency or None,
            min_confidence=min_confidence,
            target_queue_slug=target_queue_slug,
            priority=priority,
            is_active=(is_active == "on"),
        )
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@app.post("/admin/rules/{rule_id}/toggle")
def toggle_rule_form(request: Request, rule_id: int) -> RedirectResponse:
    """Toggle active state of a routing rule."""
    auth = _html_auth_or_redirect(request, admin_only=True)
    if isinstance(auth, RedirectResponse):
        return auth
    with get_connection() as conn:
        toggle_rule(conn, rule_id)
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@app.get("/api/rules", dependencies=[Depends(require_admin)])
def list_rules_api() -> list[dict[str, object]]:
    """Return all routing rules as JSON (admin only)."""
    with get_connection() as conn:
        return [dict(r) for r in list_rules(conn)]


@app.post("/api/rules", status_code=201, dependencies=[Depends(require_admin)])
def create_rule_api(payload: RulePayload) -> dict[str, object]:
    """Create a routing rule via JSON API (admin only)."""
    with get_connection() as conn:
        rule_id = create_rule(
            conn,
            name=payload.name,
            category=payload.category,
            urgency=payload.urgency,
            min_confidence=payload.min_confidence,
            target_queue_slug=payload.target_queue_slug,
            priority=payload.priority,
        )
    return {"id": rule_id, "status": "created"}


@app.put("/api/rules/{rule_id}", dependencies=[Depends(require_admin)])
def update_rule_api(rule_id: int, payload: RulePayload) -> dict[str, object]:
    """Update a routing rule via JSON API (admin only)."""
    with get_connection() as conn:
        update_rule(
            conn,
            rule_id=rule_id,
            name=payload.name,
            category=payload.category,
            urgency=payload.urgency,
            min_confidence=payload.min_confidence,
            target_queue_slug=payload.target_queue_slug,
            priority=payload.priority,
            is_active=payload.is_active,
        )
    return {"id": rule_id, "status": "updated"}
