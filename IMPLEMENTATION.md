# Implementation summary

What got built, in the order it happened, and why. For how to run it see [README.md](README.md); for how the pieces fit together see [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Core MCP server + data model

Built a FastMCP server (`src/agent_jira_poller/server.py`) exposing three tools backed by SQLAlchemy, SQLite by default (`DATABASE_URL`):

- `register_ticket` — start tracking a Jira ticket
- `list_tracked_tickets` — list what's tracked
- `get_ticket_status` — read the last known status

Single `tickets` table (`models.py`). The ticket key is parsed out of the full URL the agent provides (`jira_client.py`), so agents only ever hand over a URL, never a key. (Later generalized to non-Jira ticket types — see section 8.)

Decision: the MCP server never calls Jira itself. A separate `poller.py` process does that on a schedule (`POLL_INTERVAL_SECONDS`) and writes `status`/`last_polled_at` back to the DB. `get_ticket_status` just reads whatever the poller last wrote. This keeps tool calls fast, keeps Jira auth and rate limits in one place, and means an agent calling the server never blocks on Jira being slow or down. Tradeoff: status can be stale by up to one poll interval.

## 2. Migrations

Pinned `mcp<2` (v2.0 had just shipped and renamed `FastMCP`→`MCPServer`; stuck with the battle-tested v1 API). Added Alembic, wired `migrations/env.py` to read `DATABASE_URL` and `Base.metadata` straight from the app's own config/models instead of a hardcoded URL, so one `alembic upgrade head` creates the DB and brings it current. Removed the app's own `create_all()` call entirely — schema is owned by migrations only, never by `server.py` or `poller.py` at runtime.

## 3. Signal handling

Found (by actually sending real signals to running processes, not guessing) that:
- the poller died silently on `SIGTERM` and dumped a raw traceback on `SIGINT`
- the MCP server died silently on `SIGTERM` and, in some stdin configurations, hung indefinitely on `SIGINT` (an internal limitation of the `mcp` SDK's stdio transport, not fixable from this codebase)

Fixed the poller with real signal handlers: logs the signal, stops the loop immediately instead of waiting out the rest of the sleep interval, exits 0. Fixed the server's own `SIGINT`/`SIGTERM` handling to log and exit cleanly rather than printing a traceback, for the cases where the exception does reach application code. Documented the server's one clean way to stop it: let the client close stdin (verified this gives exit code 0).

Added startup/shutdown log lines to both processes — deliberately without `DATABASE_URL` in them, since that can carry credentials (e.g. a Postgres connection string).

## 4. Session identity

Initial design had the calling agent supply `session_id` directly — in practice, an agent has no way to know its own "real" session id, so it just invented one. Checked the `mcp` SDK source directly: there is no protocol-level field exposing a client's conversation/session id to a tool.

First fix: made `session_id` optional on all three tools, auto-resolved from the `CLAUDE_CODE_SESSION_ID` environment variable, which Claude Code sets on every process it spawns and which stays stable across resuming a conversation.

That fallback only works for one host, though, and `agent_type` (section 6) supports `claude`, `codex`, and `gemini` — a Codex or Gemini caller has no `CLAUDE_CODE_SESSION_ID` to fall back to, so the auto-resolve would silently fail for them. More fundamentally, server-side env-var resolution only works because a *local stdio* MCP server happens to inherit its caller's environment — MCP also supports remote transports (SSE/HTTP), where the server runs on a different machine with no access to the client's environment at all. So the server-side fallback was dropped entirely, for every tool: `register_ticket`'s `session_id` is now a plain required argument, no default, no auto-resolution — its description tells each agent type how to find its own real id ("if you are Claude Code, read `CLAUDE_CODE_SESSION_ID`..."), so the agent still supplies something real rather than invented, but the server stops guessing on its behalf.

`list_tracked_tickets`'s `session_id` went through an extra wrong turn: first kept the env-var auto-resolve (inconsistent with the above), then became "required unless `all_sessions=True`" with a separate boolean flag enforced by an `if` check in the function body (since JSON Schema can't express "required unless this other field is true" as a static constraint) — a flag that also quietly broke the point of requiring real session ids elsewhere, since anyone could pass `all_sessions=True` and see every session's tickets regardless of their own identity. Settled on the simplest version: `session_id` is a plain optional filter, no separate flag at all — pass it to see one session's tickets, omit it to see every session's.

## 5. Parameter documentation

Checked the actual JSON schema the server emits (both in-process and over a raw `tools/list` call) and found FastMCP only exposes a tool's docstring as one overall description — never per-parameter. Every `session_id` field in the raw schema was a bare `{"type": "string"}` with no explanation at all.

Fixed by annotating every parameter with `Annotated[type, Field(description=...)]`, confirmed by re-reading the live schema afterward. `session_id`'s description explains the `CLAUDE_CODE_SESSION_ID` fallback directly in the schema, not just in a docstring a client might not surface.

## 6. Agent identity (`agent_type`)

`agent_info` was free text, which meant no reliable way to query "which agents are using this." Added `agent_type` as a closed set, enforced twice:
- as an `enum` in the tool's JSON schema (a calling agent can only pick a listed value)
- as a SQL `CHECK` constraint on the column (so nothing bypassing the tool can violate it either — verified by inserting an invalid value directly via SQL and watching it get rejected)

Started at `claude, codex, openai, gemini, other`, then narrowed to exactly `claude, codex, gemini` per request — which needed a second migration to both tighten the `CHECK` constraint and remap existing `'other'` rows (SQLite requires batch-table-rebuild mode for constraint changes; autogenerate doesn't detect `CHECK` constraint changes on SQLite at all, so both migrations were written by hand).

The parameter's description tells the calling model how to classify *itself* ("'claude' if you are Claude or Claude Code...") rather than just listing the enum values, since an LLM filling this field in is answering "what am I," not picking from a menu it already understands.

## 7. Decoupling get_ticket_status from sessions

`get_ticket_status` originally required a `session_id` and filtered on it, same as the other two tools. Reconsidered: a ticket's real status in Jira is a property of the Jira issue, not of whichever session happened to register it — requiring a session to look it up was the wrong scoping, blocking a perfectly reasonable "any session can check any tracked ticket's status" use case.

Dropped `session_id` from `get_ticket_status` entirely (confirmed via the live schema: it now takes only the ticket's lookup field — `jira_key` at the time, later `ticket_url`, see section 8). Since that field isn't globally unique — the session-scoped pair is the actual unique constraint, so two sessions can track the same real ticket as two separate rows — the lookup orders by `updated_at` descending and returns the most recently touched matching row. Verified with a real cross-session call: looked up a ticket registered under a different session's id, with no session information passed at all, and got it back correctly.

## 8. Generic ticket type (jira / github / gitlab)

The ticket model was Jira-specific: `jira_url`, a stored `jira_key` parsed at registration, and an optional `repository_url` for the related code repo. Generalized it so a tracked "ticket" can be a Jira issue, a GitHub pull request, or a GitLab merge request:

- Added a `type` column (`TICKET_TYPES` in `models.py`: `jira`, `github`, `gitlab`), enforced by a `CHECK` constraint the same way `agent_type` is.
- Renamed `jira_url` to `ticket_url` — the one URL field a ticket has, regardless of type.
- Dropped `repository_url` entirely — a GitHub/GitLab ticket's URL *is* the repo-scoped PR/MR URL now, so a separate repo URL field no longer carries information.
- Dropped the stored `jira_key` column. It only ever made sense for Jira tickets; `_serialize` in `server.py` now computes a `key` field in the response from `type` + `ticket_url` (via `parse_jira_url` for `type="jira"`), returning `null` for `github`/`gitlab`.
- `(session_id, jira_key)` → `(session_id, ticket_url)` as the unique constraint, since `jira_key` no longer exists as a column to constrain on.
- `poller.py` only polled `type="jira"` rows at this point — there was no status-fetching implementation for GitHub/GitLab yet, so those tickets were tracked but stayed `status=NULL`. See section 11 for the GitHub client added later.
- `get_ticket_status`'s lookup parameter changed from `jira_key` to `ticket_url`, since that's the field that's actually stored and unique-constrained now.

Migration (`380aaa45c811`) needed `batch_alter_table` (SQLite table rebuild) for the column rename/drops and constraint changes, same as earlier constraint migrations. First attempt dropped and recreated `uq_session_ticket` inside one batch block and silently ended up with no unique constraint at all on the rebuilt table — SQLAlchemy's SQLite batch mode doesn't reliably replay a drop-then-recreate of a same-named constraint within a single batch. Fixed by splitting the rename/drop work and the unique-constraint recreation into two separate `batch_alter_table` blocks (two table rebuilds instead of one); verified upgrade → downgrade → upgrade against a real SQLite file afterward and inspected `sqlite_master` directly to confirm the constraint was actually there.

## 9. Changelog and read-tracking DAL (schema only)

Laid the groundwork for tracking ticket changes across all three providers — title/description/status changes, comments created/updated/deleted — plus an `active` flag so the poller can eventually stop polling terminal tickets (PR merged; Jira status category "Done"), and a record of which session has read which change.

Added, with no business logic wired up yet (deliberately — this was scoped as DAL-only, to be followed by the actual fetch/diff logic per provider):
- `tickets.active` (`Boolean`, default `true`).
- `ticket_changelog`: generic across ticket types — `field` (`title`/`description`/`status`/`comment`), `change_type` (`created`/`updated`/`deleted`), `external_id` (nullable, holds the remote comment id so an edit/delete can be matched back to the right comment — `title`/`description`/`status` rows don't need it), `old_value`/`new_value`. Kept `old_value` even though `new_value` alone would cover "what changed to" — it's the only place a *deleted* comment's content survives, since `new_value` is `NULL` on a delete.
- `changelog_reads`: one row per `(changelog_id, session_id)` read receipt, unique on that pair so re-marking something read doesn't duplicate.

Migrations `de99516ac45b` and `c66a4e4d1904`. Both verified upgrade → downgrade → re-upgrade against a real SQLite file, and `alembic check` confirmed zero drift against the models each time — the same verification habit as section 8's migration, after that migration's batch-mode surprise.

## 10. Normalized agent_type into agent_sessions

`agent_type` was duplicated on both `tickets` and `changelog_reads` (copy-pasted `CHECK` constraint and all), even though it's really a property of the *session*, not of each row that references one — nothing stopped the same `session_id` from showing up as `claude` on one ticket and `codex` on another, which shouldn't be possible.

Extracted a new `agent_sessions` table (`session_id` primary key, `agent_type`, `created_at`) and made `tickets.session_id` and `changelog_reads.session_id` foreign keys into it, dropping the duplicated `agent_type` column (and its `CHECK` constraint) from both. Named the model `AgentSession`, not `Session` — this codebase already has a `SessionLocal`/SQLAlchemy `Session` for the DB connection itself, and reusing that name for an unrelated concept (an agent's calling session) would be a standing source of confusion in any code that reads `db: Session` next to a model called `Session`.

`register_ticket` now upserts `agent_sessions` (insert on first sighting of a `session_id`, overwrite `agent_type` after) instead of setting `Ticket.agent_type` directly; `_serialize` looks `agent_type` up via `db.get(AgentSession, ticket.session_id)`. The public tool signatures and response shape didn't change, so the existing test suite needed no edits.

Migration `69dfdabc65c7` backfills `agent_sessions` from the `tickets` rows that already existed, picking each session's *most recently updated* ticket's `agent_type` as the source of truth where a session had registered tickets under more than one `agent_type` (shouldn't happen going forward, but old data didn't enforce it). Verified with a real SQLite file seeded with exactly that conflicting case (`session-1` with one ticket as `claude`, a later one as `codex`) — backfill picked `codex`; downgrade rewrote both tickets back to the session's single current value (unavoidable information loss on downgrade, same tradeoff as any denormalize-on-downgrade). `alembic check` confirmed zero drift after re-upgrading.

## 11. GitHub client

Added `github_client.py`, mirroring `jira_client.py`'s shape: `parse_github_pr_url` extracts `(owner, repo, number)` from a PR URL via a regex on the path (`/{owner}/{repo}/pull/{number}`), raising `GithubUrlError` (parallel to `JiraUrlError`) on a non-URL or non-PR path. `fetch_status` calls `GET /repos/{owner}/{repo}/pulls/{number}` on the GitHub REST API and returns `"merged"` if `merged_at` is set, else the API's `state` (`"open"`/`"closed"`) — `state` alone can't distinguish merged from closed-without-merging, which matters for the deferred auto-stop-tracking logic.

Unlike Jira, GitHub credentials are optional: `GITHUB_TOKEN` (new in `config.py`/`.env.example`) is sent as a `Bearer` header when set, but public PRs can be polled unauthenticated — it only raises the unauthenticated rate limit, so `fetch_status` doesn't raise if it's missing.

`poller.py`'s `poll_once` now dispatches by `ticket.type` (`_fetch_ticket_status` picks `jira_client` or `github_client`) and queries `type IN ('jira', 'github')` instead of just `'jira'`. `gitlab` tickets are still tracked but never polled — there's no GitLab client yet.

Added `tests/test_github_client.py` (URL parsing only, same pattern as `test_jira_client.py` — no live API calls in tests).

## 12. GitLab client, and dict dispatch in the poller

Added `gitlab_client.py`, same shape as `github_client.py`: `parse_gitlab_mr_url` extracts `(project_path, mr_iid)` from an MR URL (`/{project_path}/-/merge_requests/{iid}`, where `project_path` itself can contain slashes for a nested group/subgroup), raising `GitlabUrlError` on a non-URL or non-MR path. `fetch_status` calls `GET /api/v4/projects/{url-encoded project_path}/merge_requests/{iid}` on the GitLab REST API (gitlab.com) and returns `"merged"` if `merged_at` is set, else `"open"` if GitLab's own `state` is `"opened"` (normalized to match `github_client`'s vocabulary), else `state` as-is (`"closed"`/`"locked"`). `GITLAB_TOKEN` (new in `config.py`/`.env.example`) is optional, same rationale as `GITHUB_TOKEN` — sent as a `PRIVATE-TOKEN` header when set, not required for public MRs.

Replaced `poller.py`'s if/elif dispatch (added in section 11) with a dict: `TICKET_STATUS_FETCHERS = {"jira": _fetch_jira_status, "github": _fetch_github_status, "gitlab": _fetch_gitlab_status}`, each value a small wrapper taking `ticket_url` and returning the status string (parse + fetch for that provider). `poll_once` now queries every ticket (no `type` filter needed, since all three types have a fetcher) and looks up `TICKET_STATUS_FETCHERS[ticket.type](ticket.ticket_url)` inside the existing per-ticket `try`/`except`.

Added `tests/test_gitlab_client.py`, including a case for a nested-subgroup project path, mirroring `test_github_client.py`.

## 13. Poller writes to the changelog (section 9's DAL now has logic)

Section 9 added `ticket_changelog` with no code behind it. Wired that up: each client's `fetch_status` became `fetch_details`, returning `{"status", "description", "comments"}` instead of just a status string.

- `jira_client.fetch_details` switched from `/rest/api/3/` to `/rest/api/2/` specifically so `description` and comment `body` come back as plain strings — v3 returns them as Atlassian Document Format objects, which would need a separate parser to diff or display.
- `github_client.fetch_details` adds a second call, `GET /repos/{owner}/{repo}/issues/{number}/comments` (PRs are issues for commenting purposes on GitHub's API), and returns the PR body as `description`.
- `gitlab_client.fetch_details` adds `GET .../merge_requests/{iid}/notes`, filtering out notes with `"system": true` (GitLab logs things like "assigned to X" as notes too) so only actual user comments turn into changelog rows.

`tickets` gained a `description` column (migration `1ab3cf7cc82c`) — the poller's own cache for diffing, mirroring how `status` already worked, not meant to be read directly by a tool.

`poller.py`: `TICKET_STATUS_FETCHERS` → `TICKET_DETAIL_FETCHERS` (same dict-dispatch shape, section 12). New `apply_details(db, ticket, details)`: compares `details["status"]`/`details["description"]` against the ticket's cached values and records a `ticket_changelog` row (`"created"` if the cached value was `NULL`, else `"updated"`) before overwriting it; for comments, queries the `external_id`s already recorded for that ticket under `field="comment"` and records a `"created"` row for any comment id not already present. Comment edits/deletes aren't detected — a comment is only ever checked for existence, never re-diffed — so `change_type` values `"updated"`/`"deleted"` on `field="comment"`, and `field="title"` entirely, stay schema-only for now; nothing fetches a title or re-reads a known comment to compare bodies.

Deliberately out of scope for this pass (still schema-only, per section 9): `changelog_reads` (nothing reads `ticket_changelog` yet — no tool exposes "what's new since I last checked") and `tickets.active`.

Added `tests/test_poller.py`, unit-testing `apply_details` directly against plain dicts (no network/mocking needed, same reasoning as the existing client tests only covering URL parsing): first-poll values recorded as `"created"`, unchanged polls record nothing, changed status/description recorded as `"updated"` with correct `old_value`/`new_value`, a repeated comment isn't duplicated, and only a genuinely new comment is recorded on a later poll.

## 14. Comment edits

Section 13 left comment edits undetected — a comment already seen by `external_id` was skipped unconditionally, body never compared. Fixed without needing to diff full comment bodies: all three providers' comment objects carry their own last-modified timestamp distinct from creation time (Jira's `updated`, GitHub's/GitLab's `updated_at`), so each client's `fetch_details` now returns that as `updated_at` alongside each comment.

`ticket_changelog` gained an `external_updated_at` column (migration `a765fb7ce87a`) to remember each comment's last-recorded timestamp. `apply_details`'s comment loop changed from a flat set of known `external_id`s to a dict of `external_id` → its latest `ticket_changelog` row (last one wins, iterating in `id` order): an unseen `external_id` is still `"created"`; a seen one whose `external_updated_at` has moved on from what's recorded is `"updated"`, with the previous row's `new_value` becoming this row's `old_value`; a seen one with the same `external_updated_at` is skipped. Each edit appends a new row rather than mutating the earlier one — the changelog stays a pure append-only event log, same as every other field.

Deliberately not done: comment deletes (nothing notices a comment disappearing from the fetched list — `change_type="deleted"` on `field="comment"` stays schema only), and trusting `updated_at` as the sole change signal assumes no provider bumps it for something other than a genuine content edit (e.g. a reaction) — no evidence either way, just an assumption worth knowing about.

Extended `tests/test_poller.py`: an edited comment (same `id`, new `body` and `updated_at`) is recorded as `"updated"` with the correct `old_value`/`new_value`; a comment re-fetched with an unchanged `updated_at` is not recorded again.

## 15. .env wasn't actually loaded

`config.py` always read env vars with plain `os.getenv`, so `README.md`'s `cp .env.example .env` step did nothing on its own — it only ever worked if something else (shell, IDE, etc.) exported those vars separately. Added `python-dotenv`; `config.py` now calls `load_dotenv()` before reading anything. `load_dotenv()` doesn't override variables already set in the real environment, so a real env var still wins over `.env` — which is also why `tests/conftest.py` setting `DATABASE_URL` directly in `os.environ` before any import still works unchanged.

## 16. Exposed the changelog: get_ticket_changes

Everything through section 14 was backend-only — the poller wrote `ticket_changelog`, but no MCP tool read it. Added `get_ticket_changes(ticket_url)`, same lookup and session scoping as `get_ticket_status` (no `session_id` parameter at all — not scoped to a session, reads the most recently updated `Ticket` row matching `ticket_url` if more than one session tracks it). First version required `session_id` and scoped the lookup to that exact `(session_id, ticket_url)` row, on the reasoning that each session's own `Ticket` row is polled and diffed independently, so there's no single canonical changelog for a `ticket_url` across sessions — reverted in favor of matching `get_ticket_status`'s existing precedent instead (a ticket's recorded history isn't considered to belong to whichever session registered it, same call as section 7 made for status).

Deliberately read-only: it lists every `ticket_changelog` row for that ticket, ordered by `created_at`, and writes nothing — `changelog_reads` stays untouched. Repeated calls return the same full history, not a diff of what's new. A "what's new since I last checked" version (writing to `changelog_reads`, returning only unread rows) was the original plan but got scoped down to this first; wiring that up is still open.

Added tests in `test_server.py`: returns recorded changes, two calls back-to-back return identical results (nothing marked seen), unknown ticket errors, and (mirroring section 7's `get_ticket_status` test) no `session_id` passed at all still finds a ticket registered under one.

## 17. agent_info repurposed: why, not who

Considered having an agent reach for more context on a ticket by resuming/reading the original registering session's own conversation transcript (Claude Code supports `claude -p --resume <session-id> "..."`, confirmed by checking its docs directly). Dropped: only works for Claude Code, not Codex/Gemini which this skill also targets; needs the project directory to locate the transcript file, which isn't stored anywhere (`agent_sessions` only has `session_id`, `agent_type`, `created_at`); and reading another session's *entire* conversation to answer a ticket question pulls in whatever else that session discussed, which is more than this needs and a real scope/privacy concern.

Took the cheaper route instead: `agent_info` was always free text but described as "a description of the calling agent" — nothing ever told an agent to put anything *useful* there. Repurposed its description (in `register_ticket`'s `Field`, and `skills/track-tickets/SKILL.md`) to ask for *why* the ticket is being tracked instead — what the user asked for, what to watch for — so a later session calling `get_ticket_changes` with no memory of the original conversation still has some context, without ever touching another session's transcript. No schema or behavior change, just what the field is asked to hold.

## 18. Revisited section 17's dropped idea, narrowed to Claude Code only

Section 17 dropped reading another session's transcript over three concerns: Claude-Code-only, needing a project directory that isn't stored anywhere, and pulling in a whole unrelated conversation instead of just the ticket-relevant part.

Narrowed the idea down until each concern either resolved or was accepted as a known limit, rather than building the general version:
- **Claude-Code-only** stopped being a blocker once reframed as "build the `claude` strategy; leave Codex/Gemini as unimplemented," the same dispatch-by-type shape `TICKET_DETAIL_FETCHERS` already uses elsewhere in this codebase. Nothing dispatches by `agent_type` yet (there's only the one strategy), but the shape is why this didn't need to be "solved for every agent" before being useful for one.
- **No stored project directory**: turned out not to matter. `session_id` is a UUID, so `~/.claude/projects/*/<session_id>.jsonl` (glob across every project folder) finds the right transcript without storing anything new — confirmed against this very repo's own `.claude/projects/` directory, which has exactly that `<project>/<session-id>.jsonl` layout.
- **Whole conversation vs. ticket-relevant slice**: bounded by timestamp instead of resuming anything. Confirmed directly (read an actual transcript line from this project) that real message entries carry a `timestamp` field (`"2026-11-28T22:33:28.439Z"` observed) distinct from the session-metadata lines that don't (`mode`, `permission-mode`, `session-owner`, `atis-latch`, `file-history-snapshot`), so filtering to entries at/after a cutoff is a plain sequential file read (`for line in f`, streams one line at a time, cheap at the single-digit-MB sizes actually observed) — no live `--resume` call needed at all. Narrows but doesn't close the privacy concern: it drops everything said *before* the ticket was registered, but a session that kept going afterward on unrelated things is still included from the cutoff to the file's end.

Added `skills/track-tickets/read_session_since.py`: takes `session_id` and a cutoff timestamp, globs for the transcript, keeps `type in ("user", "assistant")` entries at/after the cutoff, extracts just the text content (skips tool-call/tool-result blocks — the goal is conversational context, not an execution trace), prints `[timestamp] role: text`.

Caught before shipping, not after: `ticket.created_at.isoformat()` (what `get_ticket_status` returns, and what `SKILL.md` tells the agent to pass as the cutoff) renders as `"...+00:00"` with microsecond precision, while the transcript's own timestamps render as `"...Z"` with millisecond precision. Those two formats don't compare correctly as raw strings beyond their shared prefix — digit characters sort before `'Z'`, so a naive string comparison would silently misclassify entries near the cutoff. Fixed by parsing both into `datetime` objects (`datetime.fromisoformat` after normalizing `Z` → `+00:00`) before comparing, verified directly by running the script with both formats as the cutoff for the same instant and confirming consistent results.

`SKILL.md` step 6: if `agent_info` isn't enough context and `get_ticket_status`'s `agent_type` is `claude` and the current agent is itself Claude Code, run the script with that `session_id`/`created_at`; skip it for any other `agent_type`.

## 19. Fixed a naive-vs-aware datetime crash in read_session_since.py

Reported via another agent's testing: the script crashed with `TypeError: can't compare offset-naive and offset-aware datetimes`. Reproduced directly rather than taking the report on faith — called `register_ticket` then `get_ticket_status` against a real (non-in-memory) SQLite file and printed the actual `created_at` string: `'2026-11-29T19:16:44.945938'`, no timezone offset at all, despite `Ticket.created_at` being declared `DateTime(timezone=True)`. SQLAlchemy's SQLite dialect doesn't preserve `tzinfo` through a real round trip (`utcnow()` writes an aware UTC value, but SQLite has no native datetime type, and what comes back out via the ORM is naive) — the earlier manual tests in section 18 happened to pass only because every cutoff tried by hand was typed with an explicit offset (`+00:00` or `Z`), which never exercised this path.

Fixed in `parse_timestamp`: a parsed value with no `tzinfo` is now assumed to be UTC (`.replace(tzinfo=timezone.utc)`) — correct, since every naive timestamp this script will ever see came from `utcnow()`, which is always real UTC regardless of what SQLite's round trip strips from it. Verified by running the script with the ticket's actual naive `created_at` string as the cutoff (no crash) and confirming it returns the identical result as the equivalent cutoff with an explicit `+00:00` offset.

Flagged a broader version of the same gap: any consumer of `created_at`/`last_polled_at` from `get_ticket_status`/`get_ticket_changes`/`list_tracked_tickets`/`register_ticket` got the same offset-less string. Fixed at the source: new `_isoformat_utc(dt)` in `server.py` treats a naive datetime as UTC (same reasoning as the script's `parse_timestamp` — every naive value here came from `utcnow()`, so it already was UTC, SQLite's round trip just dropped the marker) before calling `.isoformat()`; `_serialize` and `_serialize_changelog` both route through it now instead of calling `.isoformat()` directly. Verified the same way as the bug report: registered a ticket against a real (non-in-memory) SQLite file and confirmed `get_ticket_status`'s `created_at` now comes back `'...+00:00'` with real `tzinfo`, not the naive string from before.

## Verified, not assumed

Every claim above was checked directly rather than inferred:
- real `SIGINT`/`SIGTERM` sent to running processes, exit codes and output inspected
- the live tool schema read both in-process and over a raw JSON-RPC `tools/list` round-trip against the actual spawned binary
- the `CHECK` constraint tested by attempting a direct SQL insert with a disallowed value
- a "still fails" bug report from a second session traced to that session's MCP subprocess running stale in-memory code from before the `agent_type` changes existed (processes don't reload source on file change, even under an editable install) — confirmed by spawning a fresh process and reproducing success, then confirming the other session's next attempt succeeded after it restarted

## Current test coverage

29 tests (`pytest`), covering: Jira, GitHub, and GitLab URL parsing, register/list/get-status happy paths for both `jira` and `github` ticket types, update-not-duplicate on re-registration, session filtering, `register_ticket` requiring `session_id` (raises `TypeError` if omitted), `get_ticket_status` working with no session info at all, `list_tracked_tickets` with no `session_id` listing every session's tickets, `apply_details`'s changelog recording (first-poll, no-op on unchanged, updated values, new-vs-repeated comments, and comment edits detected/ignored via `external_updated_at`), and `get_ticket_changes` (returns recorded changes, read-only across repeated calls, errors on an unknown ticket or a non-registering session).

## Known loose ends

- The dev SQLite DB (`jira_poller.db`) has a handful of manually-created test tickets (`KAN-1`, `KAN-2`, `TEST-101`, `TEST-102`, `TEST-123`) from exercising the MCP tools by hand during this work — harmless, but not real tracked tickets. Not cleaned up yet.
- The poller has not been run against real Jira credentials — `status`/`last_polled_at` are `NULL` on every row so far.
