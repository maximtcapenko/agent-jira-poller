import pytest

from agent_jira_poller.jira_client import JiraUrlError, parse_jira_url


def test_parse_jira_url_cloud():
    base_url, key = parse_jira_url("https://acme.atlassian.net/browse/PROJ-123")
    assert base_url == "https://acme.atlassian.net"
    assert key == "PROJ-123"


def test_parse_jira_url_rejects_non_url():
    with pytest.raises(JiraUrlError):
        parse_jira_url("PROJ-123")


def test_parse_jira_url_rejects_missing_key():
    with pytest.raises(JiraUrlError):
        parse_jira_url("https://acme.atlassian.net/browse/")
