# agent-jira-poller

An MCP server that lets agents register tickets they care about — Jira issues, GitHub pull requests, or GitLab merge requests — list what they're tracking, and check ticket status. A separate background poller keeps ticket status up to date by calling the Jira, GitHub, and GitLab REST APIs on a schedule.

See [ARCHITECTURE.md](ARCHITECTURE.md) for how the pieces fit together.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill in JIRA_EMAIL, JIRA_API_TOKEN, and (optionally) GITHUB_TOKEN/GITLAB_TOKEN
alembic upgrade head   # creates the database and applies all migrations
```

`JIRA_API_TOKEN` is an Atlassian API token (create one at https://id.atlassian.com/manage-profile/security/api-tokens). This setup targets Jira Cloud.

`GITHUB_TOKEN` and `GITLAB_TOKEN` are optional — personal access tokens, needed only to raise the poller above GitHub/GitLab's unauthenticated API rate limits. Without them, polling public PRs/MRs still works. This setup targets gitlab.com.

## Migrations

Schema is managed by Alembic, not by the app. `alembic upgrade head` creates the SQLite file (or connects to whatever `DATABASE_URL` points at) and brings it to the latest schema — run it once before starting the server or poller for the first time, and again after pulling in new migrations.

After changing a model in `src/agent_jira_poller/models.py`, generate a migration for it:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

Always check the generated file in `migrations/versions/` before applying it — autogenerate is a good first draft, not always a correct one.

## Running

Start the MCP server (speaks stdio, for use from an MCP client / agent):

```bash
agent-jira-poller-server
```

Start the poller in a separate process, to keep ticket status fresh:

```bash
agent-jira-poller-poller
```

Both share the same SQLite database (`DATABASE_URL`, defaults to `./jira_poller.db`).

Stop the poller with Ctrl+C or `kill` (`SIGINT`/`SIGTERM`) — it finishes logging and exits immediately, it does not wait for the current poll interval. Stop the MCP server by letting its client close stdin (the normal way an MCP client ends a stdio server) or with `SIGTERM`; it does not respond to `SIGINT` while idle, since that part of the stdio transport lives in the `mcp` SDK, not this project's code.

## MCP tools

- `register_ticket(type, agent_type, agent_info, ticket_url, session_id)` — start tracking a ticket for a session. `type` is one of `jira`, `github`, `gitlab`. Re-registering the same ticket in the same session updates it instead of duplicating it.
- `list_tracked_tickets(session_id=None)` — list tickets tracked by that session, or every session's tickets if `session_id` is left out.
- `get_ticket_status(ticket_url)` — return the last known status for a tracked ticket (as last written by the poller; not a live call). Not scoped to a session: any session can look up any tracked ticket by its URL, since the ticket's real status doesn't belong to whichever session registered it.
- `get_ticket_changes(ticket_url)` — list every recorded change for a tracked ticket: status/description changes, and new or edited comments. Read-only (repeated calls return the same full history; nothing is marked as seen). Not scoped to a session, same as `get_ticket_status`.

Each response includes a `key` field computed from `type` and `ticket_url`: the Jira issue key (e.g. `PROJ-123`) for `type="jira"`, and `null` for `github`/`gitlab`. The poller fetches status for all three types — `status` is `open`, `closed`, or `merged` for `github`/`gitlab`.

`agent_type` is one of `claude`, `codex`, `gemini` — enforced both in the tool schema (as an enum) and in the database (a `CHECK` constraint), so it can't drift into free text. `agent_info` stays free text, meant to capture *why* the ticket is being tracked (what the user asked for, what to watch for) rather than a description of the agent itself — it's the only context a different, later session gets when it calls `get_ticket_changes`, since it has no memory of the conversation that registered the ticket. The tool's description tells the calling agent how to classify itself; see `src/agent_jira_poller/models.py` for the canonical list (`AGENT_TYPES`).

`session_id` is never auto-resolved by the server. On `register_ticket` it's required — every ticket is tracked under some real session. On `list_tracked_tickets` it's optional, used as a plain filter: pass it to see one session's tickets, leave it out to see every session's. There's no `CLAUDE_CODE_SESSION_ID`-reading fallback on the server side at all: the server can't assume it's running as a local stdio subprocess sharing its caller's environment — MCP also supports remote transports (SSE/HTTP), where the server runs on a different machine with no access to the client's environment whatsoever. Session identity always comes from the explicit `session_id` argument. The *calling agent* is the one that should check its own environment (e.g. read `CLAUDE_CODE_SESSION_ID` if it is Claude Code) and pass that value through — which is exactly what the tool's description tells it to do.

## Getting an agent to track tickets proactively

The MCP tools work with any MCP-capable agent as-is — their descriptions already explain how to call them. `skills/track-tickets/SKILL.md` adds two more behaviors on top: register a ticket automatically when the user shares a link and wants it tracked, instead of only when they explicitly ask for `register_ticket` by name; and, when asked to analyze a ticket's changes and more context than `agent_info` would help, a bundled script (`read_session_since.py`) that a Claude Code agent can run to read the *original registering session's own conversation* from the ticket's registration onward — Claude Code sessions only, same machine only, since it reads that session's local transcript file directly rather than going through any MCP tool.

It follows the [Agent Skills](https://agentskills.io) convention (a `SKILL.md` with `name`/`description` frontmatter under a `skills/` directory), so it installs with either:

```bash
npx skills add maximtcapenko/agent-jira-poller
# or
gh skill install maximtcapenko/agent-jira-poller
```

Both support an `--agent`/`-a` flag (e.g. `claude-code`, `codex`, `gemini-cli`) to target a specific tool, and place the skill correctly for it.

## Tests

```bash
pytest
```
