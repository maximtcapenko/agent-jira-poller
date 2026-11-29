import pytest

from agent_jira_poller.db import Base, engine
from agent_jira_poller.server import get_ticket_status, list_tracked_tickets, register_ticket


def setup_function():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def test_register_and_get_status():
    result = register_ticket(
        type="jira",
        agent_type="claude",
        agent_info="test-agent",
        session_id="session-1",
        ticket_url="https://acme.atlassian.net/browse/PROJ-1",
    )
    assert result["key"] == "PROJ-1"
    assert result["type"] == "jira"
    assert result["agent_type"] == "claude"
    assert result["status"] is None

    status = get_ticket_status(ticket_url="https://acme.atlassian.net/browse/PROJ-1")
    assert status["key"] == "PROJ-1"
    assert status["session_id"] == "session-1"


def test_register_github_pull_request_has_no_key():
    result = register_ticket(
        type="github",
        agent_type="claude",
        agent_info="test-agent",
        session_id="session-1",
        ticket_url="https://github.com/acme/widgets/pull/42",
    )
    assert result["type"] == "github"
    assert result["key"] is None

    status = get_ticket_status(ticket_url="https://github.com/acme/widgets/pull/42")
    assert status["key"] is None


def test_register_ticket_requires_session_id():
    with pytest.raises(TypeError):
        register_ticket(type="jira", agent_type="claude", agent_info="test-agent", ticket_url="https://acme.atlassian.net/browse/PROJ-1")


def test_get_ticket_status_is_not_scoped_to_a_session():
    register_ticket(
        type="jira",
        agent_type="claude",
        agent_info="agent-a",
        session_id="session-1",
        ticket_url="https://acme.atlassian.net/browse/PROJ-1",
    )

    # no session_id passed and no CLAUDE_CODE_SESSION_ID set - still finds it
    status = get_ticket_status(ticket_url="https://acme.atlassian.net/browse/PROJ-1")
    assert status["key"] == "PROJ-1"
    assert status["session_id"] == "session-1"


def test_register_twice_updates_instead_of_duplicating():
    register_ticket(
        type="jira",
        agent_type="claude",
        agent_info="agent-a",
        session_id="session-1",
        ticket_url="https://acme.atlassian.net/browse/PROJ-1",
    )
    register_ticket(
        type="jira",
        agent_type="codex",
        agent_info="agent-b",
        session_id="session-1",
        ticket_url="https://acme.atlassian.net/browse/PROJ-1",
    )

    tickets = list_tracked_tickets(session_id="session-1")
    assert len(tickets) == 1
    assert tickets[0]["agent_info"] == "agent-b"
    assert tickets[0]["agent_type"] == "codex"


def test_list_tracked_tickets_filters_by_session():
    register_ticket(type="jira", agent_type="claude", agent_info="agent-a", session_id="session-1", ticket_url="https://acme.atlassian.net/browse/PROJ-1")
    register_ticket(type="jira", agent_type="codex", agent_info="agent-b", session_id="session-2", ticket_url="https://acme.atlassian.net/browse/PROJ-2")

    assert len(list_tracked_tickets()) == 2
    assert len(list_tracked_tickets(session_id="session-1")) == 1


def test_get_ticket_status_unknown_ticket():
    result = get_ticket_status(ticket_url="https://acme.atlassian.net/browse/PROJ-999")
    assert "error" in result


def test_list_tracked_tickets_with_no_session_id_lists_everything():
    register_ticket(type="jira", agent_type="claude", agent_info="agent-a", session_id="session-1", ticket_url="https://acme.atlassian.net/browse/PROJ-1")
    register_ticket(type="jira", agent_type="codex", agent_info="agent-b", session_id="session-2", ticket_url="https://acme.atlassian.net/browse/PROJ-2")

    assert len(list_tracked_tickets()) == 2
