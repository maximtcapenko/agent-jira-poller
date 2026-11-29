# Agent rules

Rules for any agent (human-directed or autonomous) working on this codebase.

## Code

- Write human-readable code. Simple over clever.
- Avoid comments. Code should be self-documenting — clear names and structure, not explanations bolted on.
- Don't design for the future. Solve the problem in front of you with the simplest solution that works today, not the one that might generalize later.

## Documentation

- Keep README.md, ARCHITECTURE.md, and IMPLEMENTATION.md actual. If a change makes something in them wrong, update it as part of that change, not later.

## Environment and secrets

- Never inspect the shell or process environment yourself, for any reason — no `env`, `printenv`, reading `.env`, or similar. Don't go looking for what's set on this machine.
- The application's own code reading its documented config variables (see `.env.example`) at runtime is normal and fine — this rule is about you, not about `config.py`.
- Never print, log, or echo back the value of a secret (e.g. `JIRA_API_TOKEN`) if you ever encounter one.
- If you genuinely need some config value to do the work, ask the user to prepare a dedicated file for you (e.g. `.env.agent`) rather than reading the real `.env`. Nothing in this app loads `.env` files automatically, so read that one file's values yourself and pass them to the command you're running (e.g. `env $(cat .env.agent | xargs) pytest`) — reading that specific, user-prepared file is not the same as inspecting the environment.

## Investigation

- When asked to investigate something, first collect as much context from the user as possible, before starting any research.
- Then research. Don't overcomplicate the solution.
- Prefer official documentation as the source, wherever one exists.
- If a fix turns out to need a tricky workaround, explain the idea to the user before doing it.
- The user drives this process. Check in and let them give direction rather than deciding the path alone.

## Scope

- Do exactly what was asked, nothing more. No extra effort, no unrequested refactors, no "while I'm here" improvements.
- If you find a bug, a refactor opportunity, or anything else outside what was asked while doing the work: don't fix it. Finish the actual task, then tell the user what you found and let them decide.
