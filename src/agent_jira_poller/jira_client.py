import re
from urllib.parse import urlparse

import httpx

from .config import JIRA_API_TOKEN, JIRA_EMAIL

KEY_PATTERN = re.compile(r"([A-Z][A-Z0-9]+-\d+)")


class JiraUrlError(ValueError):
    pass


def parse_jira_url(jira_url: str) -> tuple[str, str]:
    parsed = urlparse(jira_url)
    if not parsed.scheme or not parsed.netloc:
        raise JiraUrlError(f"not a full URL: {jira_url}")
    match = KEY_PATTERN.search(parsed.path.upper())
    if not match:
        raise JiraUrlError(f"could not find a ticket key in: {jira_url}")
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    return base_url, match.group(1)


def fetch_status(base_url: str, jira_key: str) -> str:
    if not JIRA_EMAIL or not JIRA_API_TOKEN:
        raise RuntimeError("JIRA_EMAIL and JIRA_API_TOKEN must be set to poll Jira")
    response = httpx.get(
        f"{base_url}/rest/api/3/issue/{jira_key}",
        params={"fields": "status"},
        auth=(JIRA_EMAIL, JIRA_API_TOKEN),
        timeout=10.0,
    )
    response.raise_for_status()
    return response.json()["fields"]["status"]["name"]
