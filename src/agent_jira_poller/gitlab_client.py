import re
from urllib.parse import quote, urlparse

import httpx

from .config import GITLAB_TOKEN

MR_PATTERN = re.compile(r"^/(.+)/-/merge_requests/(\d+)$")


class GitlabUrlError(ValueError):
    pass


def parse_gitlab_mr_url(mr_url: str) -> tuple[str, str]:
    parsed = urlparse(mr_url)
    if not parsed.scheme or not parsed.netloc:
        raise GitlabUrlError(f"not a full URL: {mr_url}")
    match = MR_PATTERN.match(parsed.path)
    if not match:
        raise GitlabUrlError(f"could not find a project path/merge request number in: {mr_url}")
    project_path, iid = match.groups()
    return project_path, iid


def fetch_status(project_path: str, mr_iid: str) -> str:
    headers = {}
    if GITLAB_TOKEN:
        headers["PRIVATE-TOKEN"] = GITLAB_TOKEN
    encoded_path = quote(project_path, safe="")
    response = httpx.get(
        f"https://gitlab.com/api/v4/projects/{encoded_path}/merge_requests/{mr_iid}",
        headers=headers,
        timeout=10.0,
    )
    response.raise_for_status()
    data = response.json()
    if data["merged_at"]:
        return "merged"
    return "open" if data["state"] == "opened" else data["state"]
