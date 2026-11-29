import logging
import signal
import threading

from . import github_client, gitlab_client, jira_client
from .config import POLL_INTERVAL_SECONDS
from .db import SessionLocal
from .models import Ticket, utcnow

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("poller")

stop_event = threading.Event()


def _handle_stop_signal(signum, frame) -> None:
    log.info("received signal %s, shutting down", signal.Signals(signum).name)
    stop_event.set()


def _fetch_jira_status(ticket_url: str) -> str:
    base_url, jira_key = jira_client.parse_jira_url(ticket_url)
    return jira_client.fetch_status(base_url, jira_key)


def _fetch_github_status(ticket_url: str) -> str:
    owner, repo, number = github_client.parse_github_pr_url(ticket_url)
    return github_client.fetch_status(owner, repo, number)


def _fetch_gitlab_status(ticket_url: str) -> str:
    project_path, mr_iid = gitlab_client.parse_gitlab_mr_url(ticket_url)
    return gitlab_client.fetch_status(project_path, mr_iid)


TICKET_STATUS_FETCHERS = {
    "jira": _fetch_jira_status,
    "github": _fetch_github_status,
    "gitlab": _fetch_gitlab_status,
}


def poll_once() -> None:
    with SessionLocal() as db:
        for ticket in db.query(Ticket).all():
            try:
                ticket.status = TICKET_STATUS_FETCHERS[ticket.type](ticket.ticket_url)
                ticket.last_polled_at = utcnow()
            except Exception:
                log.exception("failed to poll %s", ticket.ticket_url)
        db.commit()


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)

    log.info("starting poller, interval=%ss", POLL_INTERVAL_SECONDS)

    while not stop_event.is_set():
        poll_once()
        stop_event.wait(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
