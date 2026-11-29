import pytest

from agent_jira_poller.github_client import GithubUrlError, parse_github_pr_url


def test_parse_github_pr_url():
    owner, repo, number = parse_github_pr_url("https://github.com/acme/widgets/pull/42")
    assert owner == "acme"
    assert repo == "widgets"
    assert number == "42"


def test_parse_github_pr_url_rejects_non_url():
    with pytest.raises(GithubUrlError):
        parse_github_pr_url("acme/widgets/pull/42")


def test_parse_github_pr_url_rejects_non_pr_path():
    with pytest.raises(GithubUrlError):
        parse_github_pr_url("https://github.com/acme/widgets")
