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
3. Re-registering the same `ticket_url` in the same session is safe - it updates
   the existing row rather than duplicating it.
4. To report status later, call `get_ticket_status(ticket_url)`. It reflects
   whatever the background poller last wrote, not a live call.

Don't register on every link mention - only when the user asks to track, watch, or be notified about it.
