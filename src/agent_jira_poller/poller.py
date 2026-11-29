import logging
import signal
import threading

from . import github_client, gitlab_client, jira_client
from .config import POLL_INTERVAL_SECONDS
from .db import SessionLocal
from .models import Ticket, TicketChangelog, utcnow

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("poller")

stop_event = threading.Event()


def _handle_stop_signal(signum, frame) -> None:
    log.info("received signal %s, shutting down", signal.Signals(signum).name)
    stop_event.set()


def _fetch_jira_details(ticket_url: str) -> dict:
    base_url, jira_key = jira_client.parse_jira_url(ticket_url)
    return jira_client.fetch_details(base_url, jira_key)


def _fetch_github_details(ticket_url: str) -> dict:
    owner, repo, number = github_client.parse_github_pr_url(ticket_url)
    return github_client.fetch_details(owner, repo, number)


def _fetch_gitlab_details(ticket_url: str) -> dict:
    project_path, mr_iid = gitlab_client.parse_gitlab_mr_url(ticket_url)
    return gitlab_client.fetch_details(project_path, mr_iid)


TICKET_DETAIL_FETCHERS = {
    "jira": _fetch_jira_details,
    "github": _fetch_github_details,
    "gitlab": _fetch_gitlab_details,
}


def _record_change(
    db, ticket, field, change_type, external_id=None, external_updated_at=None, old_value=None, new_value=None
) -> None:
    db.add(
        TicketChangelog(
            ticket_id=ticket.id,
            field=field,
            change_type=change_type,
            external_id=external_id,
            external_updated_at=external_updated_at,
            old_value=old_value,
            new_value=new_value,
        )
    )


def apply_details(db, ticket: Ticket, details: dict) -> None:
    if details["status"] != ticket.status:
        _record_change(
            db,
            ticket,
            "status",
            "created" if ticket.status is None else "updated",
            old_value=ticket.status,
            new_value=details["status"],
        )
        ticket.status = details["status"]

    if details["description"] != ticket.description:
        _record_change(
            db,
            ticket,
            "description",
            "created" if ticket.description is None else "updated",
            old_value=ticket.description,
            new_value=details["description"],
        )
        ticket.description = details["description"]

    known_comments = {}
    for row in db.query(TicketChangelog).filter_by(ticket_id=ticket.id, field="comment").order_by(TicketChangelog.id):
        known_comments[row.external_id] = row

    for comment in details["comments"]:
        new_value = f"{comment['author']}: {comment['body']}"
        known = known_comments.get(comment["id"])
        if known is None:
            _record_change(
                db,
                ticket,
                "comment",
                "created",
                external_id=comment["id"],
                external_updated_at=comment["updated_at"],
                new_value=new_value,
            )
        elif known.external_updated_at != comment["updated_at"]:
            _record_change(
                db,
                ticket,
                "comment",
                "updated",
                external_id=comment["id"],
                external_updated_at=comment["updated_at"],
                old_value=known.new_value,
                new_value=new_value,
            )


def poll_once() -> None:
    with SessionLocal() as db:
        for ticket in db.query(Ticket).all():
            try:
                details = TICKET_DETAIL_FETCHERS[ticket.type](ticket.ticket_url)
                apply_details(db, ticket, details)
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
