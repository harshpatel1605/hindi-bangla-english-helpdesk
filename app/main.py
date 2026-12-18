"""FastAPI entrypoint for the Day 1 thin-slice helpdesk."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.db import get_connection, init_db
from app.intake import create_and_route_ticket

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Cehpoint Trilingual Helpdesk",
    version="0.1.0",
    lifespan=lifespan,
)


class TicketCreatePayload(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: str = Field(min_length=3, max_length=160)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    source: str = Field(default="email_json", pattern="^(web|email_json)$")


@app.get("/health")
def health() -> dict[str, object]:
    """Return service health and queue count."""
    with get_connection() as conn:
        queue_count = conn.execute("SELECT COUNT(*) FROM queues").fetchone()[0]
        ticket_count = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    return {"status": "ok", "queues": queue_count, "tickets": ticket_count}


@app.get("/", response_class=HTMLResponse)
def index(request: Request, created: str | None = None, queue: str | None = None) -> HTMLResponse:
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
