# PomoShell

> A local-first terminal workspace for tasks, focused work, and document-grounded study help.

PomoShell is a keyboard-first Python application built with [Textual](https://github.com/Textualize/textual). It combines a visual task list, configurable Pomodoro timer, local SQLite storage, and an optional OpenAI-powered study tutor in one full-screen terminal interface.

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Terminal UI](https://img.shields.io/badge/interface-terminal%20UI-8b5cf6)
![Local first](https://img.shields.io/badge/data-local--first-14b8a6)

## Highlights

- **Today** — create, edit, search, complete, restore, archive, and organize tasks with projects, priorities, tags, due dates, and daily recurrence.
- **Focus** — configure focus and break durations, run linked or unlinked sessions, pause/resume/reset, and track completed sessions locally.
- **Insights** — view today and weekly focus totals, completed tasks, streaks, and project workload.
- **Study Tutor** — chat casually, or add local PDF, DOCX, TXT, and Markdown sources for document-grounded answers with chunk citations.
- **Tutor actions** — the tutor can use constrained local tools to list, create, update, complete, or delete tasks and start, stop, or reset timers when you explicitly ask it to.
- **Modern terminal design** — black and light themes, compact controls, animated status details, and a dense LED-style countdown.
- **Real CLI** — use the same SQLite database from `pomoshell` commands, scripts, and tmux.

## Requirements

- Python 3.11 or newer
- A modern interactive terminal such as Windows Terminal, iTerm2, or a recent Linux terminal emulator
- Optional: an OpenAI API key for the Tutor

## Install

Clone the repository and install it in editable mode:

```powershell
git clone https://github.com/<your-username>/pomoshell.git
cd pomoshell

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

On macOS or Linux, activate the virtual environment with:

```bash
source .venv/bin/activate
```

Start the workspace:

```powershell
pomoshell
```

The first run creates `pomoshell.db` in the current directory. It is ignored by Git.

## Study sources and optional RAG dependencies

The Tutor’s document analysis uses local Chroma storage and the 768-dimensional `BAAI/bge-base-en-v1.5` embedding model. Install these optional dependencies to analyze documents:

```powershell
pip install chromadb sentence-transformers pypdf python-docx
```

In the **Tutor** tab:

1. Add one or more local paths, separated by semicolons.
2. Select **Analyze documents**.
3. Ask questions in the query box. Press Enter to send.

PomoShell normalizes text and indexes it in 900-character chunks with a 150-character overlap. The generated Chroma index is kept locally beside the database as `pomoshell.chroma`.

## Optional OpenAI setup

The app works fully offline without an API key. To enable the Tutor, copy the example file and add your own key:

```powershell
Copy-Item .env.example .env.local
```

Set `OPENAI_API_KEY` in `.env.local`. Never commit that file—it is already listed in `.gitignore`.

The default model is `gpt-4.1-mini`. To choose another compatible model for your local environment, set `POMOSHELL_MODEL` before launching PomoShell.

### Privacy model

- Tasks, sessions, settings, document paths, and vector indexes remain local.
- API keys are read from the environment or `.env.local`; PomoShell does not save or display them.
- Only the message, selected PomoShell context, conversation memory, and relevant retrieved excerpts are sent to OpenAI.
- Tutor task/timer operations are local, validated tool calls. The model has no direct database access and is instructed to act only on explicit user requests.
- A Tutor session’s conversation memory is ephemeral. It creates a rolling summary every ten turns and is cleared with **New session**.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `n` | Create a task |
| `Enter` | Complete or restore the selected task |
| `f` | Start focus for the selected task |
| `e` | Edit the selected task |
| `x` | Archive the selected task |
| `/` | Search tasks |
| `a` | Open the Tutor tab |
| `t` | Toggle black / light theme |
| `Ctrl+P` | Command palette |
| `q` | Quit |

## Focus timer

Use the Focus tab to choose both durations before starting:

- Focus presets: 15, 25, 45, 50, or 90 minutes
- Break presets: 3, 5, 10, 15, or 20 minutes
- Long breaks are three times the selected break length and occur after four completed focus sessions.

Timer state is persisted in SQLite, so CLI commands can inspect, pause, resume, or stop a currently active timer.

## Command-line usage

The full-screen workspace and CLI share the same database. Use `--database PATH` before a command to select another database, and `--json` for script-friendly output.

```powershell
# Tasks
pomoshell add "Review retrieval notes" --project study --priority 1 --tag rag
pomoshell tasks --project study
pomoshell search "retrieval"
pomoshell complete 12

# Timer
pomoshell start 12 --minutes 25
pomoshell pause
pomoshell resume
pomoshell status
pomoshell stop --complete

# Reports and portable backups
pomoshell report --week
pomoshell export pomoshell-backup.json
pomoshell import pomoshell-backup.json
pomoshell backup pomoshell.db.copy
```

Use `pomoshell --help` or [`docs/cli.md`](docs/cli.md) for the complete command reference.

### Shell completion

```powershell
pomoshell --install-completion
```

For a specific shell, print the completion script with:

```powershell
pomoshell --show-completion powershell
```

### tmux status line

```tmux
set -g status-right '#(pomoshell status --tmux)'
```

## Data and backups

SQLite is the source of truth. By default, PomoShell creates `pomoshell.db` in the directory where you run it. Use JSON export/import to move logical data between databases, or `backup` to copy the database file.

Keep your database and `.chroma` directory private if your tasks or study documents contain sensitive information.

## Development

Run the test suite:

```powershell
python -m pytest -q
```

The test suite covers task persistence, recurrence, exports, timer state, tutor actions, worker-thread safety, and core Textual UI flows.

## Contributing

Issues and pull requests are welcome. Please keep changes focused, add or update tests for behavior changes, and run the suite before opening a pull request.

## License

No license has been selected yet. Add a license file before publishing releases or accepting external contributions with defined reuse terms.
