---
name: track-tickets
description: Use when the user shares a Jira issue, GitHub pull request, or GitLab merge request link and wants it tracked, watched, or followed - register it via the agent-jira-poller MCP tools.
---

# Track a ticket

When the user's intent is ongoing tracking (not just mentioning a link in passing):

1. Read your own session id (a stable per-conversation id your environment gives you - e.g. `$CLAUDE_CODE_SESSION_ID` if you are Claude Code).
2. Call `register_ticket(type, agent_type, agent_info, ticket_url, session_id)`.
   - `type` is `jira`, `github`, or `gitlab`, based on the URL's domain/path shape
     (`atlassian.net/browse/...` → `jira`, `github.com/.../pull/...` → `github`,
     a GitLab host's `.../-/merge_requests/...` → `gitlab`).
   - `agent_type` identifies what kind of agent you are (`claude`, `codex`, or `gemini`).
   - `agent_info` should capture *why* this ticket is being tracked - what the user
     asked for, what you're watching for - not just a description of yourself. A
     different session may later call `get_ticket_changes` on this same ticket with
     no memory of this conversation; `agent_info` is the only context it gets.
3. Re-registering the same `ticket_url` in the same session is safe - it updates
   the existing row rather than duplicating it.
4. To report status later, call `get_ticket_status(ticket_url)`. It reflects
   whatever the background poller last wrote, not a live call.
5. To report recorded changes (status/description changes, new or edited
   comments), call `get_ticket_changes(ticket_url)`. It's read-only - every
   call returns the same full history, not just what's new.
6. If the user asks you to analyze or explain those changes and `agent_info`
   isn't enough context: call `get_ticket_status(ticket_url)` for its
   `session_id`, `agent_type`, and `created_at`. If `agent_type` is `claude`
   and you are yourself Claude Code, run
   `python skills/track-tickets/read_session_since.py <session_id> <created_at>`
   to read what the original registering session discussed from the ticket's
   registration onward. This only works on the same machine that session ran
   on, and only when the registering agent was Claude Code - skip it for any
   other `agent_type`.

Don't register on every link mention - only when the user asks to track, watch, or be notified about it.
