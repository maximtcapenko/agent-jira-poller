import pytest

from agent_jira_poller.gitlab_client import GitlabUrlError, parse_gitlab_mr_url


def test_parse_gitlab_mr_url():
    project_path, iid = parse_gitlab_mr_url("https://gitlab.com/acme/widgets/-/merge_requests/7")
    assert project_path == "acme/widgets"
    assert iid == "7"


def test_parse_gitlab_mr_url_with_subgroup():
    project_path, iid = parse_gitlab_mr_url("https://gitlab.com/acme/platform/widgets/-/merge_requests/7")
    assert project_path == "acme/platform/widgets"
    assert iid == "7"


def test_parse_gitlab_mr_url_rejects_non_url():
    with pytest.raises(GitlabUrlError):
        parse_gitlab_mr_url("acme/widgets/-/merge_requests/7")


def test_parse_gitlab_mr_url_rejects_non_mr_path():
    with pytest.raises(GitlabUrlError):
        parse_gitlab_mr_url("https://gitlab.com/acme/widgets")
