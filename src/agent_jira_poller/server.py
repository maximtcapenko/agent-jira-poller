import logging
import os
import signal
import threading
import time
from datetime import datetime, timezone
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .db import SessionLocal
from .jira_client import JiraUrlError, parse_jira_url
from .models import AGENT_TYPES, TICKET_TYPES, AgentSession, Ticket, TicketChangelog

AgentType = Literal[AGENT_TYPES]
TicketType = Literal[TICKET_TYPES]

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("server")

mcp = FastMCP("agent-jira-poller")

SESSION_ID_DESCRIPTION = (
    "Your own real session id - tickets are tracked under it. "
    "If you are Claude Code, read your CLAUDE_CODE_SESSION_ID environment variable and pass "
    "its value here. Any other host: use whatever stable per-conversation id it gives you."
)

RequiredSessionId = Annotated[str, Field(description=SESSION_ID_DESCRIPTION)]


@mcp.tool()
def register_ticket(
    type: Annotated[
        TicketType,
        Field(description="The kind of ticket: 'jira' for a Jira issue, 'github' for a GitHub pull request, 'gitlab' for a GitLab merge request."),
    ],
    agent_type: Annotated[
        AgentType,
        Field(
            description=(
                "Identify yourself, the calling agent: 'claude' if you are Claude or Claude Code, "
                "'codex' if you are OpenAI Codex CLI, 'gemini' if you are Google Gemini."
            )
        ),
    ],
    agent_info: Annotated[
        str,
        Field(
            description=(
                "Free-text note for your own later reference. Include why you're tracking this ticket "
                "(what the user asked for, what you're watching for) - not just a description of "
                "yourself - so that a later session checking this ticket's changes has that context "
                "without needing to re-read this conversation."
            )
        ),
    ],
    ticket_url: Annotated[str, Field(description="The full URL of the ticket to track, e.g. a Jira issue, GitHub pull request, or GitLab merge request URL.")],
    session_id: RequiredSessionId,
) -> dict:
    """Register a ticket for this agent session to track."""
    if type == "jira":
        try:
            parse_jira_url(ticket_url)
        except JiraUrlError as exc:
            return {"error": str(exc)}

    with SessionLocal() as db:
        session = db.get(AgentSession, session_id)
        if session is None:
            session = AgentSession(session_id=session_id, agent_type=agent_type)
            db.add(session)
        else:
            session.agent_type = agent_type

        ticket = db.query(Ticket).filter_by(session_id=session_id, ticket_url=ticket_url).one_or_none()
        if ticket is None:
            ticket = Ticket(
                session_id=session_id,
                agent_info=agent_info,
                type=type,
                ticket_url=ticket_url,
            )
            db.add(ticket)
        else:
            ticket.agent_info = agent_info
            ticket.type = type
            ticket.ticket_url = ticket_url
        db.commit()
        db.refresh(ticket)
        return _serialize(db, ticket)


@mcp.tool()
def list_tracked_tickets(
    session_id: Annotated[str | None, Field(default=None, description=SESSION_ID_DESCRIPTION + " Leave out to list every session's tickets.")] = None,
) -> list[dict]:
    """List tracked tickets, optionally filtered to one session."""
    with SessionLocal() as db:
        query = db.query(Ticket)
        if session_id is not None:
            query = query.filter_by(session_id=session_id)
        return [_serialize(db, t) for t in query.order_by(Ticket.created_at.desc())]


@mcp.tool()
def get_ticket_status(
    ticket_url: Annotated[str, Field(description="The full URL of the tracked ticket, as passed to register_ticket.")],
) -> dict:
    """Get the last known status of a tracked ticket, as last updated by the poller.

    Not scoped to a session - a ticket's real status doesn't belong to whichever
    session registered it, so any session can look up any tracked ticket by its URL.
    """
    with SessionLocal() as db:
        ticket = (
            db.query(Ticket)
            .filter_by(ticket_url=ticket_url)
            .order_by(Ticket.updated_at.desc())
            .first()
        )
        if ticket is None:
            return {"error": f"ticket {ticket_url} is not tracked by any session"}
        return _serialize(db, ticket)


@mcp.tool()
def get_ticket_changes(
    ticket_url: Annotated[str, Field(description="The full URL of the tracked ticket, as passed to register_ticket.")],
) -> dict:
    """List recorded changes for a tracked ticket: status/description changes, and new or edited comments.

    Read-only - does not mark anything as seen, so repeated calls return the same
    full history. Not scoped to a session, same as get_ticket_status: if more than
    one session tracks this ticket_url, this reads the most recently updated one.
    """
    with SessionLocal() as db:
        ticket = (
            db.query(Ticket)
            .filter_by(ticket_url=ticket_url)
            .order_by(Ticket.updated_at.desc())
            .first()
        )
        if ticket is None:
            return {"error": f"ticket {ticket_url} is not tracked by any session"}
        entries = (
            db.query(TicketChangelog)
            .filter_by(ticket_id=ticket.id)
            .order_by(TicketChangelog.created_at)
            .all()
        )
        return {"ticket_url": ticket_url, "changes": [_serialize_changelog(e) for e in entries]}


def _isoformat_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _serialize_changelog(entry: TicketChangelog) -> dict:
    return {
        "field": entry.field,
        "change_type": entry.change_type,
        "external_id": entry.external_id,
        "old_value": entry.old_value,
        "new_value": entry.new_value,
        "created_at": _isoformat_utc(entry.created_at),
    }


def _serialize(db, ticket: Ticket) -> dict:
    session = db.get(AgentSession, ticket.session_id)
    return {
        "type": ticket.type,
        "key": _ticket_key(ticket),
        "ticket_url": ticket.ticket_url,
        "session_id": ticket.session_id,
        "agent_type": session.agent_type if session else None,
        "agent_info": ticket.agent_info,
        "status": ticket.status,
        "last_polled_at": _isoformat_utc(ticket.last_polled_at),
        "created_at": _isoformat_utc(ticket.created_at),
    }


def _ticket_key(ticket: Ticket) -> str | None:
    if ticket.type != "jira":
        return None
    _, key = parse_jira_url(ticket.ticket_url)
    return key


PARENT_CHECK_INTERVAL_SECONDS = 5


def _exit_on_signal(signum, frame):
    # A normal exit waits for the thread blocked reading stdin, which only
    # returns once the client sends data or closes the pipe. SQLite rolls back
    # any transaction left open, so exiting immediately is safe.
    os._exit(0)


def _exit_when_orphaned(parent_pid: int) -> None:
    while os.getppid() == parent_pid:
        time.sleep(PARENT_CHECK_INTERVAL_SECONDS)
    os._exit(0)


def main() -> None:
    signal.signal(signal.SIGTERM, _exit_on_signal)
    signal.signal(signal.SIGINT, _exit_on_signal)
    threading.Thread(target=_exit_when_orphaned, args=(os.getppid(),), daemon=True).start()
    log.info("starting MCP server")
    mcp.run()


if __name__ == "__main__":
    main()
