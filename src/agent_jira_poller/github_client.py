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


def fetch_status(owner: str, repo: str, number: str) -> str:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    response = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}",
        headers=headers,
        timeout=10.0,
    )
    response.raise_for_status()
    data = response.json()
    if data["merged_at"]:
        return "merged"
    return data["state"]
