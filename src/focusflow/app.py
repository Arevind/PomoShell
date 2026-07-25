from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.css.query import NoMatches
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Markdown, ProgressBar, Select, Static, TabbedContent, TabPane, TextArea

from .assistant import StudyAssistantService, TutorMemory
from .models import FocusSession, Task, TimerMode, now_iso
from .repository import TaskRepository
from .rag import StudyRag
from .services.task_service import TaskService
from .services.timer_service import TimerConflictError, TimerService
from .timer import FocusTimer


class TaskEditor(ModalScreen[Task | None]):
    def __init__(self, task: Task | None = None) -> None:
        super().__init__()
        self.editing_task = task

    def compose(self) -> ComposeResult:
        task = self.editing_task or Task(None, "")
        yield Container(
            Label("Edit task" if self.editing_task else "New task", classes="modal-title"),
            Input(task.title, placeholder="What needs your attention?", id="title"),
            Horizontal(
                Input(task.project, placeholder="Project", id="project"),
                Select([("P1 · urgent", 1), ("P2 · normal", 2), ("P3 · someday", 3)], value=task.priority, id="priority"),
            ),
            Horizontal(
                Input(task.due_date or "", placeholder="Due date YYYY-MM-DD", id="due"),
                Input(", ".join(task.tags), placeholder="tags, comma-separated", id="tags"),
            ),
            Select([("No repeat", ""), ("Repeat daily", "daily")], value=task.recurrence or "", id="recurrence"),
            Horizontal(Button("Save", variant="primary", id="save"), Button("Cancel", id="cancel")),
            id="task-editor",
        )

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        title = self.query_one("#title", Input).value.strip()
        if not title:
            self.query_one("#title", Input).focus()
            return
        self.dismiss(Task(
            self.editing_task.id if self.editing_task else None, title,
            self.query_one("#project", Input).value.strip() or "Inbox",
            int(self.query_one("#priority", Select).value),
            self.query_one("#due", Input).value.strip() or None,
            tuple(tag.strip() for tag in self.query_one("#tags", Input).value.split(",") if tag.strip()),
            self.query_one("#recurrence", Select).value or None,
            self.editing_task.completed_at if self.editing_task else None,
            self.editing_task.archived_at if self.editing_task else None,
            self.editing_task.created_at if self.editing_task else None,
        ))

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(None)


class AssistantScreen(ModalScreen[None]):
    def compose(self) -> ComposeResult:
        yield Container(
            Label("Study Assistant", classes="modal-title"),
            Static("Ask for an explanation or a realistic study plan. Suggested tasks always need your approval.", classes="muted"),
            Markdown("*Ready when a real API key is configured.*", id="assistant-output"),
            TextArea("", id="assistant-input"),
            Horizontal(Button("Ask", variant="primary", id="ask"), Button("Close", id="close")),
            id="assistant-modal",
        )

    @on(Button.Pressed, "#close")
    def close(self) -> None:
        self.dismiss()

    @on(Button.Pressed, "#ask")
    def ask(self) -> None:
        prompt = self.query_one("#assistant-input", TextArea).text.strip()
        if prompt:
            self.query_one("#assistant-output", Markdown).update("*Thinking…*")
            self.run_answer(prompt)

    @work(thread=True, exclusive=True)
    def run_answer(self, prompt: str) -> None:
        app = self.app
        service = app.assistant  # type: ignore[attr-defined]
        selected = app.selected_task()  # type: ignore[attr-defined]
        context = {"selected task": selected.title if selected else "", "project": selected.project if selected else "", "timer": app.timer.mode}  # type: ignore[attr-defined]
        response = ""
        try:
            for chunk in service.stream(prompt, context):
                response += chunk
                app.call_from_thread(self.query_one("#assistant-output", Markdown).update, response)
        except Exception as error:
            app.call_from_thread(self.query_one("#assistant-output", Markdown).update, f"**Assistant unavailable**\n\n{error}")


class PomoShell(App):
    TITLE = "PomoShell"
    SUB_TITLE = "today, intentionally"
    CSS = """
    $surface: #050505; $panel: #0d0d0f; $violet: #a78bfa; $cyan: #35e6cf; $ink: #f5f5f5; $muted: #9b9ba1;
    Screen { background: $surface; color: $ink; }
    Header { background: #080809; color: $ink; dock: top; }
    Footer { background: #080809; color: $muted; }
    #brand-logo { height: 8; padding: 1 2 0 2; color: $ink; text-style: bold; background: #050505; }
    #brand-orbit { height: 1; padding: 0 2; color: $muted; background: #050505; border-bottom: solid #242428; }
    #brand-orbit .brand-live { color: $cyan; text-style: bold; }
    TabbedContent { background: $surface; }
    TabPane { padding: 1 2; }
    Tabs { background: #080809; color: $muted; }
    Tab { padding: 0 3; } Tab.-active { color: $cyan; text-style: bold; }
    #today-layout { height: 1fr; }
    #task-area { width: 3fr; } #context-rail { width: 26; margin-left: 2; }
    #task-table { height: 1fr; background: #0d0d0f; border: tall #242428; }
    DataTable > .datatable--cursor { background: #292338; color: $ink; text-style: bold; }
    .eyebrow { color: $violet; text-style: bold; } .muted { color: $muted; }
    .section-title { color: $cyan; text-style: bold; margin-top: 1; }
    #focus-title { color: $violet; text-style: bold; } #timer-digit { height: 10; text-align: center; margin: 1 0 0 0; }
    #focus-length { height: auto; align: center middle; margin: 0 0 1 0; }
    #focus-length-label { width: 16; color: $muted; }
    #timer-preset { width: 13; margin: 0 1 0 0; }
    #break-preset { width: 15; margin: 0 1 0 0; }
    #timer-apply { width: 17; margin: 0; }
    ProgressBar { color: $violet; } ProgressBar > .bar--bar { color: $violet; }
    Button { margin: 1 1 0 0; background: #1a1a1e; border: none; } Button.-primary { background: $violet; color: #09090b; text-style: bold; }
    Input, TextArea, Select { background: #080809; border: tall #303035; color: $ink; margin: 1 0; }
    ModalScreen { align: center middle; background: #00000099; }
    #task-editor, #assistant-modal { width: 72; height: auto; max-height: 90%; padding: 2 3; background: $panel; border: tall $violet; }
    #assistant-output { height: 15; overflow: auto; background: #080809; padding: 1; border: tall #303035; margin: 1 0; }
    #assistant-input { height: 5; }
    #tutor-layout { height: 1fr; }
    #tutor-sources { width: 34; padding-right: 2; }
    #tutor-workspace { width: 1fr; }
    #tutor-output { height: 1fr; background: #0d0d0f; border: tall #242428; padding: 1 2; }
    #tutor-paths, #tutor-query { margin: 1 0; }
    #tutor-status { color: $muted; min-height: 3; }
    #analyze-docs { width: 1fr; height: 3; margin: 1 0 0 0; background: $violet; color: #09090b; border: tall #c4b5fd; text-style: bold; }
    #tutor-progress { margin: 1 0; color: $cyan; }
    .tutor-kicker { color: $violet; text-style: bold; }
    .modal-title { color: $cyan; text-style: bold; margin-bottom: 1; }
    #insight-copy { padding: 2; background: #0d0d0f; border: tall #242428; }
    Screen.light-theme { background: #f7f7f5; color: #171717; }
    Screen.light-theme Header, Screen.light-theme Footer, Screen.light-theme Tabs { background: #ffffff; color: #616168; }
    Screen.light-theme TabbedContent { background: #f7f7f5; }
    Screen.light-theme Label, Screen.light-theme Static, Screen.light-theme Markdown, Screen.light-theme DataTable { color: #171717; }
    Screen.light-theme Tab.-active, Screen.light-theme .section-title, Screen.light-theme .modal-title { color: #007c70; }
    Screen.light-theme .eyebrow { color: #6d4cc7; }
    Screen.light-theme .muted { color: #686870; }
    Screen.light-theme #task-table, Screen.light-theme #insight-copy { background: #ffffff; border: tall #dfdfe2; }
    Screen.light-theme DataTable > .datatable--cursor { background: #ece7ff; color: #171717; }
    Screen.light-theme Input, Screen.light-theme TextArea, Screen.light-theme Select, Screen.light-theme #assistant-output { background: #ffffff; border: tall #d7d7dc; color: #171717; }
    Screen.light-theme SelectCurrent { background: #ffffff; border: tall #c7c7cf; color: #171717; }
    Screen.light-theme SelectCurrent Static#label, Screen.light-theme SelectCurrent.-has-value Static#label { color: #171717; }
    Screen.light-theme SelectCurrent .arrow { color: #5f5f67; }
    Screen.light-theme Select > SelectOverlay { background: #ffffff; border: tall #9b7aea; color: #171717; }
    Screen.light-theme Button { background: #e9e7ef; color: #171717; }
    Screen.light-theme Button.-primary { background: #7654d6; color: #ffffff; }
    Screen.light-theme #task-editor, Screen.light-theme #assistant-modal { background: #ffffff; border: tall #7654d6; }
    Screen.light-theme #tutor-output { background: #ffffff; border: tall #dfdfe2; }
    Screen.light-theme #analyze-docs { background: #7654d6; color: #ffffff; border: tall #5d42b0; }
    Screen.light-theme #brand-logo, Screen.light-theme #brand-orbit { background: #ffffff; color: #171717; }
    Screen.light-theme #brand-orbit { border-bottom: solid #dfdfe2; }
    Screen.light-theme #timer-progress { color: #7654d6; }
    Screen.light-theme FooterKey {
        .footer-key--key { color: #6d4cc7; background: #eee9ff; }
        .footer-key--description { color: #37373d; background: #ffffff; }
    }
    """
    BINDINGS = [
        ("n", "new_task", "New"), ("enter", "toggle_task", "Complete"), ("f", "focus_task", "Focus"),
        ("e", "edit_task", "Edit"), ("x", "archive_task", "Archive"), ("slash", "search", "Search"), ("a", "assistant", "Tutor"),
        ("t", "toggle_theme", "Theme"),
        ("ctrl+p", "command_palette", "Commands"), ("q", "quit", "Quit"),
    ]

    def __init__(self, database: str | Path = "pomoshell.db") -> None:
        super().__init__()
        self.repo = TaskRepository(database)
        self.tasks = TaskService(self.repo)
        self.timer_service = TimerService(self.repo)
        self.timer = FocusTimer()
        try:
            self.focus_minutes = max(1, int(self.repo.get_setting("timer.focus_minutes", "25")))
        except ValueError:
            self.focus_minutes = 25
        try:
            self.break_minutes = max(1, int(self.repo.get_setting("timer.break_minutes", "5")))
        except ValueError:
            self.break_minutes = 5
        self.timer.durations[TimerMode.FOCUS] = self.focus_minutes * 60
        self.timer.durations[TimerMode.SHORT_BREAK] = self.break_minutes * 60
        self.timer.durations[TimerMode.LONG_BREAK] = self.break_minutes * 3 * 60
        self.assistant = StudyAssistantService()
        self.tutor_memory = TutorMemory()
        self.rag = StudyRag(database)
        self.search_query = ""
        self.light_theme = self.repo.get_setting("theme", "black") == "light"
        self.brand_frame = 0
        self.tutor_paths = self.repo.get_setting("tutor.document_paths", "")

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(
            """[bold #a78bfa]██████╗  ██████╗ ███╗   ███╗ ██████╗
██╔══██╗██╔═══██╗████╗ ████║██╔═══██╗
██████╔╝██║   ██║██╔████╔██║██║   ██║
██╔═══╝ ██║   ██║██║╚██╔╝██║██║   ██║
██║     ╚██████╔╝██║ ╚═╝ ██║╚██████╔╝
╚═╝      ╚═════╝ ╚═╝     ╚═╝ ╚═════╝[/]
[bold]                         S H E L L[/]""",
            id="brand-logo",
        )
        yield Static("[cyan]●[/]  LOCAL MODE    /    COMMAND PALETTE  [bold]CTRL+P[/]", id="brand-orbit")
        with TabbedContent(initial="today"):
            with TabPane("Today", id="today"):
                with Horizontal(id="today-layout"):
                    with Vertical(id="task-area"):
                        yield Label("TODAY / NEXT ACTIONS", classes="eyebrow")
                        yield Input(placeholder="Search title or project…", id="search")
                        yield DataTable(id="task-table", cursor_type="row", zebra_stripes=True)
                    with Vertical(id="context-rail"):
                        yield Label("ACTIVE CONTEXT", classes="eyebrow")
                        yield Static("No focus session running", id="active-task", classes="muted")
                        yield Label("QUICK FLOW", classes="section-title")
                        yield Static("n  create\nenter  complete\nf  start focus\na  ask tutor\nt  toggle theme", classes="muted")
            with TabPane("Focus", id="focus"):
                yield Label("FOCUS SESSION", classes="eyebrow")
                with Horizontal(id="focus-length"):
                    yield Label("FOCUS / BREAK", id="focus-length-label")
                    yield Select(
                        [("15 min", "15"), ("25 min", "25"), ("45 min", "45"), ("50 min", "50"), ("90 min", "90")],
                        value=str(self.focus_minutes) if self.focus_minutes in {15, 25, 45, 50, 90} else "25",
                        id="timer-preset",
                    )
                    yield Select(
                        [("3 min break", "3"), ("5 min break", "5"), ("10 min break", "10"), ("15 min break", "15"), ("20 min break", "20")],
                        value=str(self.break_minutes) if self.break_minutes in {3, 5, 10, 15, 20} else "5",
                        id="break-preset",
                    )
                    yield Button("Apply length", variant="primary", id="timer-apply")
                yield Static(self.big_timer(self.focus_minutes * 60, light=self.light_theme), id="timer-digit")
                yield ProgressBar(total=100, show_eta=False, id="timer-progress")
                yield Static("Choose a task in Today, then press f to begin.", id="timer-detail", classes="muted")
                with Horizontal():
                    yield Button("Start / resume", variant="primary", id="timer-start")
                    yield Button("Pause", id="timer-pause")
                    yield Button("Skip", id="timer-skip")
                    yield Button("Reset", id="timer-reset")
            with TabPane("Insights", id="insights"):
                yield Label("YOUR RHYTHM", classes="eyebrow")
                yield Static(id="insight-copy")
            with TabPane("Tutor", id="tutor"):
                with Horizontal(id="tutor-layout"):
                    with Vertical(id="tutor-sources"):
                        yield Label("STUDY SOURCES", classes="tutor-kicker")
                        yield Static("Add local PDF, DOCX, TXT, or MD paths. Separate multiple paths with semicolons.", classes="muted")
                        yield Input(self.tutor_paths, placeholder="C:\\notes\\chapter.pdf; C:\\notes\\summary.md", id="tutor-paths")
                        yield Button("Analyze documents", variant="primary", id="analyze-docs")
                        yield ProgressBar(total=100, show_eta=False, id="tutor-progress")
                        yield Static("No vector index yet. Analyze sources before asking study questions.", id="tutor-status")
                        yield Label("TASK ACTIONS", classes="section-title")
                        yield Static("/task add title\n/task update ID title\n/task complete ID\n/task archive ID\n/task delete ID", classes="muted")
                    with Vertical(id="tutor-workspace"):
                        yield Label("DOCUMENT-GROUNDED TUTOR", classes="tutor-kicker")
                        yield Markdown("Add sources and analyze them. Answers will cite the retrieved document chunks. Without sources, this is a casual chat.", id="tutor-output")
                        yield Static("Session memory: 0 recent turns", id="tutor-memory", classes="muted")
                        yield Input(placeholder="Ask about your sources, or use /task …", id="tutor-query")
                        with Horizontal():
                            yield Button("Send", variant="primary", id="tutor-ask")
                            yield Button("New session", id="tutor-new-session")
        yield Footer()

    def on_mount(self) -> None:
        self.apply_theme()
        logo = self.query_one("#brand-logo", Static)
        logo.styles.opacity = 0
        logo.styles.animate("opacity", 1, duration=0.35, easing="out_cubic")
        table = self.query_one("#task-table", DataTable)
        table.add_columns("", "Task", "Project", "Due", "Priority", "Tags")
        self.refresh_tasks()
        self.refresh_insights()
        # Keep the initial viewport anchored at the top-level Today workspace
        # instead of allowing a lower Focus control to claim first focus.
        self.query_one(TabbedContent).active = "today"
        self.query_one("#search", Input).focus()
        self.set_interval(0.25, self.update_timer)
        self.set_interval(0.18, self.animate_brand)

    def animate_brand(self) -> None:
        frames = ("◐", "◓", "◑", "◒")
        self.brand_frame = (self.brand_frame + 1) % len(frames)
        active = "FOCUS ACTIVE" if self.timer.running else "LOCAL MODE"
        try:
            self.query_one("#brand-orbit", Static).update(
                f"[cyan]{frames[self.brand_frame]}[/]  [bold]{active}[/]    /    COMMAND PALETTE  [bold]CTRL+P[/]"
            )
        except NoMatches:
            return

    def selected_task(self) -> Task | None:
        table = self.query_one("#task-table", DataTable)
        if table.row_count == 0 or table.cursor_row is None:
            return None
        row_key = table.get_row_at(table.cursor_row)[0]
        try:
            return self.repo.get_task(int(str(row_key)))
        except (ValueError, TypeError):
            return None

    def refresh_tasks(self) -> None:
        table = self.query_one("#task-table", DataTable)
        table.clear()
        for task in self.repo.list_tasks(self.search_query):
            mark = "✓" if task.complete else "○"
            priority = {1: "P1", 2: "P2", 3: "P3"}.get(task.priority, "P2")
            table.add_row(str(task.id), f"{mark}  {task.title}", task.project, task.due_date or "—", priority, " · ".join(task.tags) or "—", key=str(task.id))

    def refresh_insights(self) -> None:
        info = self.repo.analytics()
        projects = "\n".join(f"  {row['project']:<18} {row['count']} tasks" for row in info["projects"]) or "  No projects yet"
        def minutes(seconds: int) -> str: return f"{seconds // 60} min"
        self.query_one("#insight-copy", Static).update(
            f"[b]Today[/b]      {minutes(int(info['focus_today']))} focused  ·  {info['done_today']} tasks completed\n"
            f"[b]This week[/b]  {minutes(int(info['focus_week']))} focused  ·  {info['streak']} day streak\n\n"
            f"[b]PROJECT LOAD[/b]\n{projects}"
        )

    @on(Input.Changed, "#search")
    def changed_search(self, event: Input.Changed) -> None:
        self.search_query = event.value
        self.refresh_tasks()

    @on(Input.Changed, "#tutor-paths")
    def changed_tutor_paths(self, event: Input.Changed) -> None:
        self.tutor_paths = event.value
        self.repo.set_setting("tutor.document_paths", event.value)

    @on(Button.Pressed, "#analyze-docs")
    def analyze_docs(self) -> None:
        paths = self.query_one("#tutor-paths", Input).value
        self.query_one("#analyze-docs", Button).disabled = True
        self.set_tutor_progress(2, "Preparing local document analysis…")
        self.index_tutor_sources(paths)

    def set_tutor_progress(self, progress: int, status: str) -> None:
        self.query_one("#tutor-progress", ProgressBar).update(progress=progress)
        self.query_one("#tutor-status", Static).update(status)

    def finish_tutor_index(self) -> None:
        self.query_one("#analyze-docs", Button).disabled = False

    def complete_tutor_index(self, paths: str, documents: int, chunks: int) -> None:
        self.repo.set_setting("tutor.document_paths", paths)
        self.set_tutor_progress(100, f"Ready: {documents} documents · {chunks} local chunks indexed")

    @work(thread=True, exclusive=True)
    def index_tutor_sources(self, paths: str) -> None:
        try:
            stats = self.rag.index(paths.split(";"), lambda value, text: self.call_from_thread(self.set_tutor_progress, value, text))
            self.call_from_thread(self.complete_tutor_index, paths, stats["documents"], stats["chunks"])
        except Exception as error:
            self.call_from_thread(self.set_tutor_progress, 0, f"Indexing failed: {error}")
        finally:
            self.call_from_thread(self.finish_tutor_index)

    @on(Button.Pressed, "#tutor-ask")
    @on(Input.Submitted, "#tutor-query")
    def submit_tutor_query(self) -> None:
        query = self.query_one("#tutor-query", Input)
        message = query.value.strip()
        if not message:
            return
        query.value = ""
        if self.run_tutor_task_action(message):
            return
        if self.run_tutor_natural_action(message):
            return
        self.query_one("#tutor-output", Markdown).update("*Retrieving relevant source excerpts…*")
        # SQLite is owned by Textual's main thread. Take the small UI/database
        # snapshot here; the worker below is reserved for network/model work.
        selected = self.selected_task()
        context = {
            "selected task": selected.title if selected else "",
            "project": selected.project if selected else "",
            "timer": self.timer.mode,
        }
        self.run_tutor_query(message, context)

    @on(Button.Pressed, "#tutor-new-session")
    def new_tutor_session(self) -> None:
        self.tutor_memory.clear()
        self.query_one("#tutor-memory", Static).update("Session memory: 0 recent turns")
        self.query_one("#tutor-output", Markdown).update("New Tutor session started. Document sources remain available; conversation memory was cleared.")

    def run_tutor_task_action(self, message: str) -> bool:
        if not message.lower().startswith("/task "):
            return False
        parts = message.split(maxsplit=3)
        try:
            action = parts[1].lower()
            if action == "add" and len(parts) >= 3:
                task = self.tasks.add(" ".join(parts[2:]))
                result = f"Created task {task.id}: **{task.title}**"
            elif action == "update" and len(parts) >= 4:
                task = self.tasks.get(int(parts[2])); task.title = parts[3]; self.tasks.update(task)
                result = f"Updated task {task.id}: **{task.title}**"
            elif action in {"complete", "restore", "archive", "delete"} and len(parts) >= 3:
                task_id = int(parts[2])
                if action == "complete": self.tasks.complete(task_id)
                elif action == "restore": self.tasks.restore(task_id)
                elif action == "archive": self.tasks.archive(task_id)
                else: self.tasks.delete(task_id)
                verbs = {"complete": "completed", "restore": "restored", "archive": "archived", "delete": "deleted"}
                result = f"Task {task_id} {verbs[action]}."
            else:
                raise ValueError("Use /task add TITLE, /task update ID TITLE, /task complete ID, /task archive ID, or /task delete ID")
            self.query_one("#tutor-output", Markdown).update(result)
            self.refresh_tasks(); self.refresh_insights()
        except Exception as error:
            self.query_one("#tutor-output", Markdown).update(f"**Task action failed**\n\n{error}")
        return True

    def run_tutor_natural_action(self, message: str) -> bool:
        """Execute explicit, local task/timer intent before the remote tutor sees it."""
        lowered = message.casefold()
        create = re.search(r"(?:create|add|make)\s+(?:a\s+)?task(?:\s+(?:called|named))?\s+['\"]?(.+?)['\"]?(?=\s+(?:and|then)\s+(?:start|begin)|[.!]?$)", message, re.IGNORECASE)
        timer = re.search(r"(?:start|begin)\s+(?:a\s+)?(\d+)\s*(?:min|mins|minutes?)\s*(?:focus\s*)?timer", lowered)
        complete = re.search(r"(?:complete|finish)\s+(?:task\s*)?(\d+)", lowered)
        delete = re.search(r"(?:delete|remove)\s+(?:task\s*)?(\d+)", lowered)
        if not any((create, timer, complete, delete)):
            return False
        results: list[str] = []
        task_id: int | None = None
        try:
            if create:
                title = create.group(1).strip(" '\".,")
                task = self.tasks.add(title)
                task_id = task.id
                results.append(f"Created task {task.id}: **{task.title}**")
                self.refresh_tasks(); self.refresh_insights()
            if complete:
                task = self.tasks.complete(int(complete.group(1)))
                results.append(f"Completed task {task.id}: **{task.title}**")
                self.refresh_tasks(); self.refresh_insights()
            if delete:
                identifier = int(delete.group(1)); self.tasks.delete(identifier)
                results.append(f"Deleted task {identifier}")
                self.refresh_tasks(); self.refresh_insights()
            if timer:
                minutes = int(timer.group(1))
                status = self.timer_service.start(task_id, minutes=minutes)
                self.timer.start(TimerMode.FOCUS, task_id)
                self.query_one("#active-task", Static).update(self.tasks.get(task_id).title if task_id else "Unlinked focus session")
                results.append(f"Started a **{minutes}-minute** focus timer")
            self.query_one("#tutor-output", Markdown).update("\n\n".join(results))
        except (ValueError, TimerConflictError, LookupError) as error:
            self.query_one("#tutor-output", Markdown).update(f"**Action failed**\n\n{error}")
        return True

    def execute_tutor_tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        """The only bridge from an AI tool call to local user data."""
        try:
            if name == "list_tasks":
                return {"ok": True, "tasks": [
                    {"id": task.id, "title": task.title, "project": task.project, "priority": task.priority,
                     "due_date": task.due_date, "tags": list(task.tags), "complete": task.complete}
                    for task in self.repo.list_tasks()
                ]}
            if name == "create_task":
                task = self.tasks.add(str(arguments["title"]), str(arguments.get("project") or "Inbox"), int(arguments.get("priority") or 2), arguments.get("due_date") or None, tuple(arguments.get("tags") or ()))
                self.refresh_tasks(); self.refresh_insights()
                return {"ok": True, "task": {"id": task.id, "title": task.title}}
            if name == "update_task":
                task = self.tasks.get(int(arguments["task_id"]))
                for field in ("title", "project", "priority", "due_date", "tags"):
                    value = arguments.get(field)
                    if value is not None:
                        setattr(task, field, tuple(value) if field == "tags" else value)
                self.tasks.update(task); self.refresh_tasks(); self.refresh_insights()
                return {"ok": True, "task": {"id": task.id, "title": task.title}}
            if name == "complete_task":
                task = self.tasks.complete(int(arguments["task_id"])); self.refresh_tasks(); self.refresh_insights()
                return {"ok": True, "task": {"id": task.id, "title": task.title, "complete": True}}
            if name == "delete_task":
                task_id = int(arguments["task_id"]); self.tasks.delete(task_id); self.refresh_tasks(); self.refresh_insights()
                return {"ok": True, "deleted_task_id": task_id}
            if name == "timer_status":
                return {"ok": True, "timer": self.timer_service.status()}
            if name == "start_timer":
                task_id = arguments.get("task_id")
                task_id = int(task_id) if task_id is not None else None
                minutes = int(arguments["minutes"])
                status = self.timer_service.start(task_id, minutes=minutes)
                self.timer.durations[TimerMode.FOCUS] = minutes * 60
                self.timer.start(TimerMode.FOCUS, task_id)
                task = self.tasks.get(task_id) if task_id else None
                self.query_one("#active-task", Static).update(task.title if task else "Unlinked focus session")
                return {"ok": True, "timer": status}
            if name == "stop_timer":
                status = self.timer_service.stop(); self.timer.reset(); self.refresh_insights()
                return {"ok": True, "timer": status}
            if name == "reset_timer":
                status = self.timer_service.reset(); self.timer.reset()
                return {"ok": True, "timer": status}
            return {"ok": False, "error": f"Unknown tool '{name}'"}
        except (ValueError, TimerConflictError, LookupError) as error:
            return {"ok": False, "error": str(error)}

    @work(thread=True, exclusive=True)
    def run_tutor_query(self, message: str, context: dict[str, str]) -> None:
        sources = self.rag.retrieve(message) if self.tutor_paths.strip() else []
        response = ""
        try:
            for chunk in self.assistant.stream(message, context, sources, self.tutor_memory.context(), lambda name, args: self.call_from_thread(self.execute_tutor_tool, name, args)):
                response += chunk
                self.call_from_thread(self.query_one("#tutor-output", Markdown).update, response)
            self.tutor_memory.add(message, response)
            if self.tutor_memory.should_summarize():
                summary = self.assistant.summarize(self.tutor_memory.summary, self.tutor_memory.turns)
                self.tutor_memory.replace_with_summary(summary)
            turns = self.tutor_memory.turn_count
            summary_state = " · rolling summary saved" if self.tutor_memory.summary else ""
            self.call_from_thread(self.query_one("#tutor-memory", Static).update, f"Session memory: {turns} recent turns{summary_state}")
        except Exception as error:
            self.call_from_thread(self.query_one("#tutor-output", Markdown).update, f"**Tutor unavailable**\n\n{error}")

    def action_search(self) -> None:
        self.query_one("#search", Input).focus()

    def apply_theme(self) -> None:
        self.screen.set_class(self.light_theme, "light-theme")

    def action_toggle_theme(self) -> None:
        self.light_theme = not self.light_theme
        self.apply_theme()
        self.query_one("#timer-digit", Static).update(self.big_timer(self.timer.remaining, light=self.light_theme))
        theme = "light" if self.light_theme else "black"
        self.repo.set_setting("theme", theme)
        self.notify(f"{theme.title()} theme enabled", severity="information")

    def action_new_task(self) -> None:
        self.push_screen(TaskEditor(), self.save_editor)

    def action_edit_task(self) -> None:
        task = self.selected_task()
        if task:
            self.push_screen(TaskEditor(task), self.save_editor)

    def save_editor(self, task: Task | None) -> None:
        if task:
            if task.id:
                self.tasks.update(task)
            else:
                self.repo.add_task(task)
            self.refresh_tasks()
            self.refresh_insights()

    def action_toggle_task(self) -> None:
        task = self.selected_task()
        if task and task.id:
            (self.tasks.restore if task.complete else self.tasks.complete)(task.id)
            self.refresh_tasks()
            self.refresh_insights()
            self.notify("Task restored" if task.complete else "Task complete — nicely done.", severity="information")

    def action_archive_task(self) -> None:
        task = self.selected_task()
        if task and task.id:
            self.tasks.archive(task.id)
            self.refresh_tasks()
            self.notify("Task archived", severity="information")

    def action_focus_task(self) -> None:
        task = self.selected_task()
        try:
            self.timer_service.start(task.id if task else None, minutes=self.timer.duration // 60)
        except TimerConflictError as error:
            self.notify(str(error), severity="warning")
            return
        self.timer.start(TimerMode.FOCUS, task.id if task else None)
        self.query_one(TabbedContent).active = "focus"
        self.query_one("#active-task", Static).update(task.title if task else "Unlinked focus session")
        self.notify("Focus session started", severity="information")

    def action_assistant(self) -> None:
        self.query_one(TabbedContent).active = "tutor"
        self.query_one("#tutor-query", Input).focus()

    @on(Button.Pressed, "#timer-start")
    def start_timer(self) -> None:
        if self.timer.mode == TimerMode.IDLE:
            try:
                self.timer_service.start(self.timer.task_id, minutes=self.timer.duration // 60)
            except TimerConflictError as error:
                self.notify(str(error), severity="warning")
                return
            self.timer.start()
        elif self.timer.mode == TimerMode.PAUSED:
            self.timer_service.resume()
            self.timer.start()

    @on(Button.Pressed, "#timer-apply")
    def apply_timer_length(self) -> None:
        try:
            minutes = int(self.query_one("#timer-preset", Select).value)
            break_minutes = int(self.query_one("#break-preset", Select).value)
            if not 1 <= minutes <= 240 or not 1 <= break_minutes <= 60:
                raise ValueError
        except ValueError:
            self.notify("Choose valid focus and break lengths.", severity="error")
            return
        if self.timer.mode != TimerMode.IDLE or self.timer_service.status()["state"] != "idle":
            self.notify("Reset or stop the active timer before changing its length.", severity="warning")
            return
        self.focus_minutes = minutes
        self.break_minutes = break_minutes
        self.timer.durations[TimerMode.FOCUS] = minutes * 60
        self.timer.durations[TimerMode.SHORT_BREAK] = break_minutes * 60
        self.timer.durations[TimerMode.LONG_BREAK] = break_minutes * 3 * 60
        self.repo.set_setting("timer.focus_minutes", str(minutes))
        self.repo.set_setting("timer.break_minutes", str(break_minutes))
        self.query_one("#timer-digit", Static).update(self.big_timer(minutes * 60, light=self.light_theme))
        self.notify(f"Focus: {minutes} min · break: {break_minutes} min.", severity="information")

    @on(Button.Pressed, "#timer-pause")
    def pause_timer(self) -> None:
        if self.timer.running:
            self.timer_service.pause()
        self.timer.pause()

    @on(Button.Pressed, "#timer-skip")
    def skip_timer(self) -> None:
        self.finish_current_session(False)
        self.timer.reset()

    @on(Button.Pressed, "#timer-reset")
    def reset_timer(self) -> None:
        if self.timer_service.status()["state"] != "idle":
            self.timer_service.reset()
        self.timer.reset()

    def update_timer(self) -> None:
        finished = self.timer.tick()
        if finished:
            self.finish_current_session(True, finished)
            self.bell()
            self.notify("Focus complete — take your break.", severity="information", timeout=6)
            self.refresh_insights()
        try:
            remaining = self.timer.remaining
            self.query_one("#timer-digit", Static).update(self.big_timer(remaining, light=self.light_theme))
            self.query_one("#timer-progress", ProgressBar).update(progress=int(self.timer.progress * 100))
            label = self.timer.mode.replace("_", " ").title()
            task = self.repo.get_task(self.timer.task_id) if self.timer.task_id else None
            self.query_one("#timer-detail", Static).update(f"{label}  ·  {task.title if task else 'Unlinked session'}")
        except NoMatches:
            # Textual mounts inactive tab panes lazily.
            return

    def finish_current_session(self, completed: bool, kind: TimerMode | None = None) -> None:
        if self.timer.mode == TimerMode.IDLE:
            return
        if self.timer_service.status()["state"] != "idle":
            self.timer_service.stop(completed)
            return
        session_kind = (kind or self.timer.mode).replace("_break", "")
        self.repo.add_session(FocusSession(None, self.timer.task_id, now_iso(), datetime.now().astimezone().isoformat(timespec="seconds"), self.timer.elapsed, session_kind, completed))

    @staticmethod
    def big_timer(seconds: int, light: bool = False) -> str:
        """A large, warm dot-matrix countdown made from terminal-safe pixels."""
        glyphs = {
            "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
            "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
            "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
            "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
            "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
            "5": ("11111", "10000", "10000", "11110", "00001", "00001", "11110"),
            "6": ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
            "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
            "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
            "9": ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
            ":": ("000", "000", "010", "000", "010", "000", "000"),
        }
        text = f"{max(0, seconds) // 60:02d}:{max(0, seconds) % 60:02d}"
        # Full blocks remove the glyph padding that made adjacent rows appear
        # detached; two cells keep each LED visually square in terminal fonts.
        lit, unlit = (
            ("[bold #8a4d00]██[/]", "[#d4d4d8]░░[/]")
            if light else ("[bold #f4d86b]██[/]", "[#24242a]░░[/]")
        )
        return "\n".join("  ".join("".join(lit if pixel == "1" else unlit for pixel in glyphs[character][row]) for character in text) for row in range(7))


def main() -> None:
    PomoShell().run()
