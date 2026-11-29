# Architecture

Two independent processes share one SQLite database (via SQLAlchemy):

```
 agent/MCP client            agent-jira-poller-server         agent-jira-poller-poller
 ----------------            -------------------------        -------------------------
 register_ticket     ----->  write row (status=NULL)
 get_ticket_status    <----  read cached status                read all tickets
 get_ticket_changes   <----  read ticket_changelog              call Jira/GitHub/GitLab REST API per row
                                                                 write status + last_polled_at
                                                                 diff against previous status/description/
                                                                 comments, write ticket_changelog rows
```

The MCP server never calls Jira, GitHub, or GitLab itself — it only reads and writes the `tickets` and `ticket_changelog` tables. This keeps tool calls fast and keeps auth/rate limits isolated to one place: the poller. `get_ticket_status` returns whatever the poller last wrote, which may be up to `POLL_INTERVAL_SECONDS` old, and can be called from any session regardless of which session registered the ticket. The poller dispatches each ticket to the right client by `type` (`TICKET_DETAIL_FETCHERS` in `poller.py`), and on each pass records any status/description change and any new or edited comment as a `ticket_changelog` row (`apply_details` in `poller.py`) before overwriting the cached `status`/`description` on the `tickets` row itself. `get_ticket_changes` reads that same table back out for one ticket, same session scoping (or lack of it) as `get_ticket_status`; it's read-only — it doesn't write to `changelog_reads`, so it always returns the full recorded history, not just what's new.

## Data model

Four tables (see `src/agent_jira_poller/models.py`):

`agent_sessions` — one row per `session_id`, the session's identity:

| column | meaning |
|---|---|
| `session_id` | primary key |
| `agent_type` | which kind of agent this session is — one of `AGENT_TYPES` (`claude`, `codex`, `gemini`), enforced by a `CHECK` constraint |
| `created_at` | when this session was first seen |

`tickets` — one row per ticket tracked by a session:

| column | meaning |
|---|---|
| `session_id` | FK to `agent_sessions.session_id` — the session that registered the ticket, see "Session identity" below |
| `agent_info` | free-text note from the registering agent on *why* this ticket is being tracked, as given at registration — not a description of the agent itself; see "Agent identity" below |
| `type` | what kind of ticket this is — one of `TICKET_TYPES` (`jira`, `github`, `gitlab`), enforced by a `CHECK` constraint |
| `ticket_url` | the full URL the agent provided (a Jira issue, GitHub PR, or GitLab MR) |
| `status` | last known status name, `NULL` until the poller's first pass |
| `description` | last known description/body text, `NULL` until the poller's first pass — the poller's own cache, used only to detect the next change; not meant to be read directly, see `ticket_changelog` below |
| `active` | whether the poller should keep polling this ticket, default `true`. Meant to be flipped to `false` once a ticket reaches a terminal state (PR merged, Jira status category "Done") — not wired up yet; see note below |
| `last_polled_at` | when the poller last successfully updated this row |

There's no stored ticket key column — `_serialize` in `server.py` computes a `key` field in the response from `type` and `ticket_url` (parsed out of the URL, e.g. `PROJ-123`, for `type="jira"`; `null` for `github`/`gitlab`).

`(session_id, ticket_url)` is unique — registering the same ticket twice in the same session updates the existing row (e.g. refreshed `agent_info`) rather than creating a duplicate. `ticket_url` alone is *not* unique: two different sessions can each register the same real ticket, as two separate rows. `get_ticket_status` (see below) picks the most recently updated matching row when that happens.

`ticket_changelog` — one row per detected change on a ticket (title/description/status changed, comment created/updated/deleted): `ticket_id` (FK to `tickets.id`), `field` (one of `CHANGELOG_FIELDS`), `change_type` (one of `CHANGELOG_CHANGE_TYPES`), `external_id` (the remote comment id, for `field="comment"` rows only — disambiguates which comment an edit/delete applies to), `external_updated_at` (the remote comment's own last-modified timestamp as reported by the provider — Jira's `updated`, GitHub's/GitLab's `updated_at` — for `field="comment"` rows only; it's how the poller tells a genuine edit from a re-fetch of the same comment, without comparing full bodies), `old_value`/`new_value`, `created_at`. Written by the poller's `apply_details` (`poller.py`): a `status`/`description` change is `"created"` the first time a ticket gets a non-`NULL` value and `"updated"` after that; for comments, an `external_id` not seen before is `"created"`, and one that's been seen but whose `external_updated_at` has moved on since the last recorded row for it is `"updated"` (each edit appends a new row — the changelog never mutates an earlier one). Comment deletes aren't detected (the `"deleted"` change type on `field="comment"` is schema only — a comment that disappears from the fetched list just stops showing up, nothing notices). `title` is also schema-only — `tickets` has no `title` column yet, so nothing can be diffed against for it.

`changelog_reads` — one row per `(changelog_id, session_id)` read receipt: which session has seen which changelog entry, and when (`read_at`). Unique on that pair, so re-marking the same entry read is a no-op rather than a duplicate.

`active` and `changelog_reads` are schema only right now — nothing in `server.py` or `poller.py` reads or writes them yet. `get_ticket_changes` reads `ticket_changelog` but deliberately doesn't touch `changelog_reads`: it always returns the full history, not a "what's new since I last checked" diff, so there's nothing yet to mark as read.

## Modules

- `config.py` — all configuration is environment variables, read once at import time.
- `db.py` — SQLAlchemy engine/session setup, defaults to SQLite via `DATABASE_URL`.
- `models.py` — the `AgentSession`, `Ticket`, `TicketChangelog`, and `ChangelogRead` ORM models.
- `jira_client.py` — parses a Jira issue URL into `(base_url, key)`, and `fetch_details` fetches an issue's status, description, and comments from the Jira Cloud REST API (`/rest/api/2/`, not `/3/`, specifically so description/comment bodies come back as plain strings instead of Atlassian Document Format objects).
- `github_client.py` — parses a GitHub pull request URL into `(owner, repo, number)`, and `fetch_details` fetches its status (`open`/`closed`/`merged`), body (as `description`), and issue comments from the GitHub REST API.
- `gitlab_client.py` — parses a GitLab merge request URL into `(project_path, mr_iid)`, and `fetch_details` fetches its status (`open`/`closed`/`merged`), description, and notes (as `comments`, filtering out GitLab's system-generated notes) from the GitLab REST API.
- `server.py` — the MCP server (FastMCP) exposing the three tools.
- `poller.py` — a loop that re-fetches status/description/comments for every tracked ticket every `POLL_INTERVAL_SECONDS`, dispatching to the right client by `type` via `TICKET_DETAIL_FETCHERS`, then diffing the result against the cached row and writing `ticket_changelog` entries for anything new (`apply_details`).

## Session identity

MCP gives a tool no reliable way to learn the calling agent's real conversation/session id — nothing in the protocol exposes it, so a tool that let the agent pass one would just get whatever string the agent decided to invent, unless something helps it supply the right one.

An earlier design had the *server* resolve `session_id` itself from the `CLAUDE_CODE_SESSION_ID` environment variable when the caller omitted it. That turned out to be wrong for two compounding reasons:

1. `agent_type` supports `claude`, `codex`, and `gemini` — a default sourced from one host's environment variable can only ever be right for that one host. For `codex`/`gemini` it would silently resolve to nothing and fail, instead of making the requirement visible.
2. More fundamentally, reading the *server's* environment only works at all because stdio MCP servers happen to be local child processes that inherit their caller's environment. MCP also supports remote transports (SSE/HTTP), where the server runs on a different machine and has no access to the client's environment whatsoever. Server-side env-var resolution is a same-machine-only trick, not something the architecture can rely on in general.

So there is no auto-resolution on the server side at all, for any tool. `register_ticket`'s `session_id` is a required argument, full stop — every ticket is tracked under some real session. `list_tracked_tickets`'s `session_id` is a plain optional filter: given, it scopes the results to that session; omitted, it returns every session's tickets. (There's no separate `all_sessions` flag — the presence or absence of `session_id` alone decides it, which is simpler and was the whole point of removing the earlier "required unless some other flag is set" version.) Each tool's description tells the *calling agent* how to find its own real session id (Claude Code: read your own `CLAUDE_CODE_SESSION_ID`; other hosts: whatever stable per-conversation id your own environment gives you) — the agent is always the one reading its own environment, since it's the only side guaranteed to be on the same machine as itself.

`get_ticket_status` has no session concept at all: a ticket's real status doesn't belong to whichever session registered it, so any session (or agent type) can look up any tracked ticket by its URL alone.

## Agent identity

`agent_type` identifies which kind of agent is calling, as a closed set (`AGENT_TYPES` in `models.py`) rather than free text — `agent_info` is for open-ended detail (specifically, why this ticket is being tracked, not what the agent is), so `agent_type` exists specifically to be queryable and can't drift into inconsistent strings like "Claude Code" vs "claude-code" vs "Claude". It's enforced twice: as an `enum` in the tool's JSON schema (so a calling agent can only pick a listed value) and as a `CHECK` constraint on the `agent_sessions.agent_type` column (so nothing bypassing the tool, e.g. a direct DB write, can violate it either). The tool's parameter description tells the calling model how to classify itself (e.g. "'claude' if you are Claude or Claude Code") rather than just listing the options, since an LLM filling in this field is answering "what am I", not picking from a menu it already understands.

`agent_type` lives on `agent_sessions`, not on `tickets` — it's a property of the session, not of each ticket that session happens to register. `register_ticket` upserts the session's `agent_sessions` row (insert on first sighting, overwrite `agent_type` after), so a `session_id` always resolves to exactly one current `agent_type`, never a different value per ticket row. `_serialize` in `server.py` joins through `ticket.session_id` to read it for each response's `agent_type` field.

## Why a separate poller instead of a live Jira/GitHub/GitLab call per tool call

Keeping these calls out of the MCP server means:
- tool calls stay fast and don't fail if Jira/GitHub/GitLab is slow/down
- API rate limits are shouldered by one process polling on its own schedule, not by however many agents are calling `get_ticket_status`
- the server has no Jira/GitHub/GitLab credentials in its hot path — only the poller needs them

The tradeoff is staleness: status is only as fresh as the last poll.

## Switching off SQLite

Set `DATABASE_URL` to any SQLAlchemy-supported URL (e.g. `postgresql://user:pass@host/db`). Nothing else changes — both processes, and Alembic, read the same env var.

## Migrations

Schema is owned by Alembic (`migrations/`), not by application code — neither `server.py` nor `poller.py` creates or alters tables. `migrations/env.py` points Alembic at `agent_jira_poller.config.DATABASE_URL` and `agent_jira_poller.db.Base.metadata`, so a migration is generated by diffing the models in `models.py` against the live schema:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

Tests bypass Alembic entirely and call `Base.metadata.create_all()` against a throwaway SQLite file (see `tests/conftest.py`) — fast and isolated, since what's under test is the tool logic, not the migration history.
