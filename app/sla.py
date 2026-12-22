"""SLA timer calculations for open and resolved tickets."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class SlaStatus:
    label: str
    state: str  # "ok" | "warning" | "breached" | "met"
    minutes_remaining: int


def parse_iso_utc(ts: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts)


def compute_sla_status(
    sla_due_at: str,
    ticket_status: str,
    now: datetime | None = None,
) -> SlaStatus:
    """Compute human-readable SLA remaining/overdue status."""
    current = now or datetime.now(timezone.utc)
    due = parse_iso_utc(sla_due_at)
    diff_minutes = int((due - current).total_seconds() // 60)

    if ticket_status in {"resolved", "closed"}:
        if diff_minutes >= 0:
            return SlaStatus(label="SLA Met", state="met", minutes_remaining=diff_minutes)
        return SlaStatus(
            label=f"Resolved ({abs(diff_minutes)}m late)",
            state="warning",
            minutes_remaining=diff_minutes,
        )

    if diff_minutes < 0:
        overdue = abs(diff_minutes)
        return SlaStatus(
            label=f"OVERDUE by {overdue}m",
            state="breached",
            minutes_remaining=diff_minutes,
        )
    if diff_minutes <= 15:
        return SlaStatus(
            label=f"{diff_minutes}m left",
            state="warning",
            minutes_remaining=diff_minutes,
        )
    hours, mins = divmod(diff_minutes, 60)
    label = f"{hours}h {mins}m left" if hours > 0 else f"{mins}m left"
    return SlaStatus(label=label, state="ok", minutes_remaining=diff_minutes)
