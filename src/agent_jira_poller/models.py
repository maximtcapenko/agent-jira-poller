from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

AGENT_TYPES = ("claude", "codex", "gemini")
TICKET_TYPES = ("jira", "github", "gitlab")
CHANGELOG_FIELDS = ("title", "description", "status", "comment")
CHANGELOG_CHANGE_TYPES = ("created", "updated", "deleted")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentSession(Base):
    __tablename__ = "agent_sessions"
    __table_args__ = (CheckConstraint(f"agent_type IN {AGENT_TYPES}", name="ck_session_agent_type"),)

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    agent_type: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("session_id", "ticket_url", name="uq_session_ticket"),
        CheckConstraint(f"type IN {TICKET_TYPES}", name="ck_ticket_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("agent_sessions.session_id"), index=True)
    agent_info: Mapped[str] = mapped_column(String)
    type: Mapped[str] = mapped_column(String)
    ticket_url: Mapped[str] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TicketChangelog(Base):
    __tablename__ = "ticket_changelog"
    __table_args__ = (
        CheckConstraint(f"field IN {CHANGELOG_FIELDS}", name="ck_changelog_field"),
        CheckConstraint(f"change_type IN {CHANGELOG_CHANGE_TYPES}", name="ck_changelog_change_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    field: Mapped[str] = mapped_column(String)
    change_type: Mapped[str] = mapped_column(String)
    external_id: Mapped[str | None] = mapped_column(String, nullable=True)
    external_updated_at: Mapped[str | None] = mapped_column(String, nullable=True)
    old_value: Mapped[str | None] = mapped_column(String, nullable=True)
    new_value: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChangelogRead(Base):
    __tablename__ = "changelog_reads"
    __table_args__ = (UniqueConstraint("changelog_id", "session_id", name="uq_changelog_read"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    changelog_id: Mapped[int] = mapped_column(ForeignKey("ticket_changelog.id"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("agent_sessions.session_id"), index=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
