import logging
import signal
import threading

from .config import POLL_INTERVAL_SECONDS
from .db import SessionLocal
from .jira_client import fetch_status, parse_jira_url
from .models import Ticket, utcnow

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("poller")

stop_event = threading.Event()


def _handle_stop_signal(signum, frame) -> None:
    log.info("received signal %s, shutting down", signal.Signals(signum).name)
    stop_event.set()


def poll_once() -> None:
    with SessionLocal() as db:
        for ticket in db.query(Ticket).filter_by(type="jira").all():
            try:
                base_url, jira_key = parse_jira_url(ticket.ticket_url)
                ticket.status = fetch_status(base_url, jira_key)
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
