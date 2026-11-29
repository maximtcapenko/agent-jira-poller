from agent_jira_poller.db import Base, SessionLocal, engine
from agent_jira_poller.models import AgentSession, Ticket, TicketChangelog
from agent_jira_poller.poller import apply_details


def setup_function():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def _make_ticket(db) -> Ticket:
    db.add(AgentSession(session_id="session-1", agent_type="claude"))
    ticket = Ticket(
        session_id="session-1",
        agent_info="test-agent",
        type="jira",
        ticket_url="https://acme.atlassian.net/browse/PROJ-1",
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


def test_first_poll_records_status_and_description_as_created():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        apply_details(db, ticket, {"status": "To Do", "description": "Initial text", "comments": []})
        db.commit()

        entries = db.query(TicketChangelog).filter_by(ticket_id=ticket.id).all()
        by_field = {e.field: e for e in entries}
        assert by_field["status"].change_type == "created"
        assert by_field["status"].new_value == "To Do"
        assert by_field["description"].change_type == "created"
        assert ticket.status == "To Do"
        assert ticket.description == "Initial text"


def test_unchanged_poll_records_nothing():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        details = {"status": "To Do", "description": "Initial text", "comments": []}
        apply_details(db, ticket, details)
        db.commit()

        apply_details(db, ticket, details)
        db.commit()

        entries = db.query(TicketChangelog).filter_by(ticket_id=ticket.id).all()
        assert len(entries) == 2


def test_status_and_description_changes_recorded_as_updated():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        apply_details(db, ticket, {"status": "To Do", "description": "Initial text", "comments": []})
        db.commit()

        apply_details(db, ticket, {"status": "In Progress", "description": "Revised text", "comments": []})
        db.commit()

        entries = db.query(TicketChangelog).filter_by(ticket_id=ticket.id, change_type="updated").all()
        by_field = {e.field: e for e in entries}
        assert by_field["status"].old_value == "To Do"
        assert by_field["status"].new_value == "In Progress"
        assert by_field["description"].old_value == "Initial text"
        assert by_field["description"].new_value == "Revised text"
        assert ticket.status == "In Progress"
        assert ticket.description == "Revised text"


def test_new_comments_recorded_once():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        comment = {
            "id": "1",
            "author": "alice",
            "body": "looks good",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [comment]})
        db.commit()

        # same comment re-fetched on the next poll - should not duplicate
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [comment]})
        db.commit()

        comments = db.query(TicketChangelog).filter_by(ticket_id=ticket.id, field="comment").all()
        assert len(comments) == 1
        assert comments[0].change_type == "created"
        assert comments[0].external_id == "1"
        assert comments[0].new_value == "alice: looks good"


def test_only_new_comments_recorded_on_later_poll():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        first = {
            "id": "1",
            "author": "alice",
            "body": "first",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        second = {
            "id": "2",
            "author": "bob",
            "body": "second",
            "created_at": "2026-01-02T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
        }

        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [first]})
        db.commit()

        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [first, second]})
        db.commit()

        comments = db.query(TicketChangelog).filter_by(ticket_id=ticket.id, field="comment").all()
        assert {c.external_id for c in comments} == {"1", "2"}


def test_edited_comment_recorded_as_updated():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        comment = {
            "id": "1",
            "author": "alice",
            "body": "first draft",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [comment]})
        db.commit()

        edited = {**comment, "body": "fixed typo", "updated_at": "2026-01-02T00:00:00Z"}
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [edited]})
        db.commit()

        comments = db.query(TicketChangelog).filter_by(ticket_id=ticket.id, field="comment").order_by(TicketChangelog.id).all()
        assert len(comments) == 2
        assert comments[1].change_type == "updated"
        assert comments[1].external_id == "1"
        assert comments[1].old_value == "alice: first draft"
        assert comments[1].new_value == "alice: fixed typo"


def test_comment_with_unchanged_updated_at_not_recorded_again():
    with SessionLocal() as db:
        ticket = _make_ticket(db)
        comment = {
            "id": "1",
            "author": "alice",
            "body": "looks good",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [comment]})
        db.commit()

        # re-fetched with the same updated_at - not an edit, shouldn't be recorded again
        apply_details(db, ticket, {"status": "To Do", "description": None, "comments": [comment]})
        db.commit()

        comments = db.query(TicketChangelog).filter_by(ticket_id=ticket.id, field="comment").all()
        assert len(comments) == 1
