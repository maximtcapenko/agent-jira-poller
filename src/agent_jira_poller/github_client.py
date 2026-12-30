import re
from urllib.parse import urlparse

import httpx

from .config import GITHUB_TOKEN

PR_PATTERN = re.compile(r"^/([^/]+)/([^/]+)/pull/(\d+)")


class GithubUrlError(ValueError):
    pass


def parse_github_pr_url(pr_url: str) -> tuple[str, str, str]:
    parsed = urlparse(pr_url)
    if not parsed.scheme or not parsed.netloc:
        raise GithubUrlError(f"not a full URL: {pr_url}")
    match = PR_PATTERN.match(parsed.path)
    if not match:
        raise GithubUrlError(f"could not find an owner/repo/pull number in: {pr_url}")
    owner, repo, number = match.groups()
    return owner, repo, number


def fetch_details(owner: str, repo: str, number: str) -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    pr_response = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}",
        headers=headers,
        timeout=10.0,
    )
    pr_response.raise_for_status()
    pr_data = pr_response.json()
    status = "merged" if pr_data["merged_at"] else pr_data["state"]

    comments_response = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/comments",
        headers=headers,
        timeout=10.0,
    )
    comments_response.raise_for_status()
    comments = [
        {
            "id": str(comment["id"]),
            "author": comment["user"]["login"],
            "body": comment["body"],
            "created_at": comment["created_at"],
            "updated_at": comment["updated_at"],
        }
        for comment in comments_response.json()
    ]

    return {"status": status, "description": pr_data["body"], "comments": comments}
