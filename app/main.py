"""FastAPI entrypoint for the Hindi, Bangla and English helpdesk."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.db import get_connection, init_db
from app.intake import create_and_route_ticket
from app.routing import create_rule, list_rules, reroute_ticket, toggle_rule, update_rule
from app.settings import BASE_DIR, load_settings

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

CATEGORIES = ["billing", "technical", "security_incident", "account", "other"]
URGENCIES = ["low", "medium", "high", "urgent"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Cehpoint Trilingual Helpdesk",
    version="0.2.0",
    lifespan=lifespan,
)


class TicketCreatePayload(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: str = Field(min_length=3, max_length=160)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    source: str = Field(default="email_json", pattern="^(web|email_json)$")


class ReroutePayload(BaseModel):
    agent_name: str = Field(default="Agent", min_length=1, max_length=100)
    new_queue_slug: str = Field(min_length=1, max_length=50)
    new_category: str | None = Field(default=None)
    new_urgency: str | None = Field(default=None)
    reason: str = Field(default="", max_length=500)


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


@app.get("/health")
def health() -> dict[str, object]:
    """Return service health, queue count, and ticket count."""
    with get_connection() as conn:
        queue_count = conn.execute("SELECT COUNT(*) FROM queues").fetchone()[0]
        ticket_count = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    return {"status": "ok", "queues": queue_count, "tickets": ticket_count}


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    created: str | None = None,
    queue: str | None = None,
    queue_filter: str | None = None,
) -> HTMLResponse:
    """Render the ticket submission form and live queue view."""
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
            tickets = conn.execute(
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
            tickets = conn.execute(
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
            "tickets": tickets,
            "created_ticket": created,
            "created_queue": queue,
            "queue_filter": queue_filter,
        },
    )


@app.post("/tickets")
def submit_ticket_form(
    customer_name: str = Form(...),
    customer_email: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
) -> RedirectResponse:
    """Handle HTML form ticket submission and redirect to queue view."""
    if not customer_name.strip() or not subject.strip() or not body.strip():
        raise HTTPException(status_code=400, detail="Name, subject, and message are required.")

    ticket = create_and_route_ticket(
        customer_name=customer_name,
        customer_email=customer_email,
        subject=subject,
        body=body,
        source="web",
    )
    return RedirectResponse(
        url=f"/?created={ticket['ticket_number']}&queue={ticket['queue_slug']}",
        status_code=303,
    )


@app.post("/api/tickets", status_code=201)
def submit_ticket_api(payload: TicketCreatePayload) -> dict[str, object]:
    """Accept JSON ticket intake (email-style JSON import) and return routed ticket."""
    return create_and_route_ticket(
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        subject=payload.subject,
        body=payload.body,
        source=payload.source,
    )


@app.get("/tickets/{ticket_id}", response_class=HTMLResponse)
def ticket_detail(request: Request, ticket_id: int, rerouted: int = 0) -> HTMLResponse:
    """Render ticket thread, routing audit history, and agent reroute form."""
    with get_connection() as conn:
        ticket = conn.execute(
            """
            SELECT t.*, q.name AS queue_name
            FROM tickets t
            JOIN queues q ON q.slug = t.queue_slug
            WHERE t.id = ?
            """,
            (ticket_id,),
        ).fetchone()
        if ticket is None:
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
            "rerouted": bool(rerouted),
        },
    )


@app.post("/tickets/{ticket_id}/reroute")
def reroute_ticket_form(
    ticket_id: int,
    agent_name: str = Form("Agent"),
    new_queue_slug: str = Form(...),
    new_category: str = Form(""),
    new_urgency: str = Form(""),
    reason: str = Form(""),
) -> RedirectResponse:
    """Handle agent reroute/correction form submission."""
    try:
        with get_connection() as conn:
            reroute_ticket(
                conn,
                ticket_id=ticket_id,
                agent_name=agent_name,
                new_queue_slug=new_queue_slug,
                new_category=new_category or None,
                new_urgency=new_urgency or None,
                reason=reason,
            )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return RedirectResponse(url=f"/tickets/{ticket_id}?rerouted=1", status_code=303)


@app.post("/api/tickets/{ticket_id}/reroute")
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


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, saved: int = 0) -> HTMLResponse:
    """Render editable routing rules, classifier accuracy, and recent corrections."""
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
        },
    )


@app.post("/admin/rules")
def create_rule_form(
    name: str = Form(...),
    category: str = Form(""),
    urgency: str = Form(""),
    min_confidence: float = Form(0.60),
    target_queue_slug: str = Form(...),
    priority: int = Form(100),
) -> RedirectResponse:
    """Create a routing rule from the admin form."""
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
def toggle_rule_form(rule_id: int) -> RedirectResponse:
    """Toggle active state of a routing rule."""
    with get_connection() as conn:
        toggle_rule(conn, rule_id)
    return RedirectResponse(url="/admin?saved=1", status_code=303)


@app.get("/api/rules")
def list_rules_api() -> list[dict[str, object]]:
    """Return all routing rules as JSON."""
    with get_connection() as conn:
        return [dict(r) for r in list_rules(conn)]


@app.post("/api/rules", status_code=201)
def create_rule_api(payload: RulePayload) -> dict[str, object]:
    """Create a routing rule via JSON API."""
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


@app.put("/api/rules/{rule_id}")
def update_rule_api(rule_id: int, payload: RulePayload) -> dict[str, object]:
    """Update a routing rule via JSON API."""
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
