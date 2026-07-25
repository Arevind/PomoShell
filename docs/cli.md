# PomoShell CLI

PomoShell uses the same SQLite database for the full-screen workspace and shell commands. Pass `--database PATH` before a command to select a different database.

## Tasks

```powershell
pomoshell add "Review schema" --project backend --priority 1 --tag database
pomoshell tasks
pomoshell today
pomoshell projects
pomoshell search "schema"
pomoshell complete 42
pomoshell restore 42
pomoshell archive 42
```

## Focus timer

```powershell
pomoshell start 42 --preset classic
pomoshell start --minutes 40
pomoshell pause
pomoshell resume
pomoshell status
pomoshell status --tmux
pomoshell stop --complete
```

Only one active timer may exist per database. Timer state is persisted in SQLite, so a new command invocation can pause, resume, inspect, or stop an existing session.

## Automation output

Use global `--json` before the command for stable machine-readable responses:

```powershell
pomoshell --json tasks --project backend
pomoshell --json status
pomoshell --json report --week
```

Successful results use `{"ok": true, "data": ...}`. Errors use `{"ok": false, "error": {"code": N, "message": "..."}}` with process codes 0 success, 1 application error, 2 invalid input, 3 not found, 4 database error, and 5 active-timer conflict.

## Completion

Typer supplies completion scripts through `pomoshell --show-completion <shell>` and can install completion with `pomoshell --install-completion`.
