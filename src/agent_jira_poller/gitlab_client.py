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


def fetch_details(project_path: str, mr_iid: str) -> dict:
    headers = {}
    if GITLAB_TOKEN:
        headers["PRIVATE-TOKEN"] = GITLAB_TOKEN
    encoded_path = quote(project_path, safe="")

    mr_response = httpx.get(
        f"https://gitlab.com/api/v4/projects/{encoded_path}/merge_requests/{mr_iid}",
        headers=headers,
        timeout=10.0,
    )
    mr_response.raise_for_status()
    mr_data = mr_response.json()
    if mr_data["merged_at"]:
        status = "merged"
    else:
        status = "open" if mr_data["state"] == "opened" else mr_data["state"]

    notes_response = httpx.get(
        f"https://gitlab.com/api/v4/projects/{encoded_path}/merge_requests/{mr_iid}/notes",
        headers=headers,
        timeout=10.0,
    )
    notes_response.raise_for_status()
    comments = [
        {
            "id": str(note["id"]),
            "author": note["author"]["username"],
            "body": note["body"],
            "created_at": note["created_at"],
            "updated_at": note["updated_at"],
        }
        for note in notes_response.json()
        if not note.get("system")
    ]

    return {"status": status, "description": mr_data["description"], "comments": comments}
