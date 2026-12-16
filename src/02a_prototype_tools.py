"""Credential-free local tool prototypes for the Datanic agent."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, TypeVar
from uuid import uuid4

from pydantic import BaseModel, Field

try:
    from agents import function_tool
except ImportError:  # Lets this module support contract tests without optional SDKs.
    F = TypeVar("F", bound=Callable[..., Any])

    def function_tool(function: F) -> F:
        """Return the wrapped function when openai-agents is unavailable."""
        return function


class SeverityResult(BaseModel):
    """Structured result produced by the incident classifier."""

    severity: str = Field(pattern=r"^SEV-[1-4]$")
    rationale: str = Field(min_length=3)
    requires_escalation: bool


class EscalationTicket(BaseModel):
    """Validated local escalation ticket."""

    ticket_id: str
    node_id: str
    severity: str = Field(pattern=r"^SEV-[1-4]$")
    summary: str = Field(min_length=5, max_length=500)
    created_at: datetime
    status: str = "OPEN"


def classify_incident_severity_core(
    error_rate: float,
    unavailable_nodes: int,
    data_loss: bool,
) -> str:
    """Classify impact signals without depending on an agent SDK wrapper."""
    if data_loss or unavailable_nodes >= 5 or error_rate >= 0.25:
        severity = "SEV-1"
    elif unavailable_nodes >= 2 or error_rate >= 0.10:
        severity = "SEV-2"
    elif unavailable_nodes == 1 or error_rate >= 0.03:
        severity = "SEV-3"
    else:
        severity = "SEV-4"
    result = SeverityResult(
        severity=severity,
        rationale=(
            f"error_rate={error_rate:.3f}, unavailable_nodes={unavailable_nodes}, "
            f"data_loss={data_loss}"
        ),
        requires_escalation=severity in {"SEV-1", "SEV-2"},
    )
    return result.model_dump_json()


@function_tool
def classify_incident_severity(error_rate: float, unavailable_nodes: int, data_loss: bool) -> str:
    """Classify an incident from impact signals and return validated JSON."""
    return classify_incident_severity_core(error_rate, unavailable_nodes, data_loss)


@function_tool
def get_node_telemetry(node_id: str, minutes: int = 30) -> str:
    """Return a local telemetry query contract for rapid tool prototyping."""
    if not 1 <= minutes <= 1_440:
        raise ValueError("minutes must be between 1 and 1440")
    return json.dumps(
        {
            "node_id": node_id,
            "window_minutes": minutes,
            "source": "datanic.core.system_telemetry",
            "metrics": [],
            "prototype": True,
        }
    )


@function_tool
def create_escalation_ticket(node_id: str, severity: str, summary: str) -> str:
    """Create a validated in-memory escalation ticket and return JSON."""
    ticket = EscalationTicket(
        ticket_id=f"ESC-{uuid4().hex[:12].upper()}",
        node_id=node_id,
        severity=severity,
        summary=summary,
        created_at=datetime.now(timezone.utc),
    )
    return ticket.model_dump_json()
