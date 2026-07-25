from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Optional

import typer
from typer import Context

from .app import PomoShell
from .repository import TaskRepository
from .services.task_service import ResourceNotFoundError, TaskService
from .services.timer_service import PRESETS, TimerConflictError, TimerService

app = typer.Typer(add_completion=True, no_args_is_help=False, help="PomoShell local-first terminal productivity workspace.")


def _db(ctx: Context) -> TaskRepository:
    return ctx.obj["repository"]


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def emit(ctx: Context, data: Any, message: str | None = None) -> None:
    if ctx.obj["json"]:
        typer.echo(json.dumps({"ok": True, "data": _jsonable(data)}, default=str, sort_keys=True))
    elif message:
        typer.echo(message)
    elif isinstance(data, list):
        for item in data:
            typer.echo(str(item))
    else:
        typer.echo(str(data))


def fail(ctx: Context, error: Exception, code: int = 1) -> None:
    if ctx.obj.get("json"):
        typer.echo(json.dumps({"ok": False, "error": {"code": code, "message": str(error)}}, sort_keys=True))
    else:
        typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(code)


@app.callback(invoke_without_command=True)
def main(
    ctx: Context,
    database: Path = typer.Option(Path("pomoshell.db"), "--database", help="SQLite database path."),
    as_json: bool = typer.Option(False, "--json", help="Emit stable JSON output."),
) -> None:
    ctx.ensure_object(dict)
    ctx.obj["json"] = as_json
    ctx.obj["repository"] = TaskRepository(database)
    if ctx.invoked_subcommand is None:
        PomoShell(database).run()


@app.command()
def add(
    ctx: Context,
    title: str,
    project: str = typer.Option("Inbox", "--project"),
    priority: int = typer.Option(2, "--priority", min=1, max=3),
    due: Optional[str] = typer.Option(None, "--due"),
    tag: list[str] = typer.Option([], "--tag"),
) -> None:
    try:
        task = TaskService(_db(ctx)).add(title, project, priority, due, tuple(tag))
        emit(ctx, task, f"Added task {task.id}: {task.title}")
    except ValueError as error:
        fail(ctx, error, 2)


@app.command()
def complete(ctx: Context, task_id: int) -> None:
    try:
        task = TaskService(_db(ctx)).complete(task_id)
        emit(ctx, task, f"Completed task {task.id}: {task.title}")
    except ResourceNotFoundError as error:
        fail(ctx, error, 3)


@app.command()
def restore(ctx: Context, task_id: int) -> None:
    try:
        task = TaskService(_db(ctx)).restore(task_id)
        emit(ctx, task, f"Restored task {task.id}: {task.title}")
    except ResourceNotFoundError as error:
        fail(ctx, error, 3)


@app.command()
def archive(ctx: Context, task_id: int) -> None:
    try:
        TaskService(_db(ctx)).archive(task_id)
        emit(ctx, {"task_id": task_id}, f"Archived task {task_id}")
    except ResourceNotFoundError as error:
        fail(ctx, error, 3)


@app.command()
def tasks(ctx: Context, project: Optional[str] = typer.Option(None, "--project"), include_completed: bool = typer.Option(False, "--completed"), as_json: bool = typer.Option(False, "--json")) -> None:
    ctx.obj["json"] = ctx.obj["json"] or as_json
    items = _db(ctx).list_tasks(include_completed=include_completed)
    if project:
        items = [item for item in items if item.project.casefold() == project.casefold()]
    if ctx.obj["json"]:
        emit(ctx, items)
    else:
        for task in items:
            state = "done" if task.complete else "todo"
            typer.echo(f"{task.id:>4}  {state:<4}  P{task.priority}  {task.project:<14}  {task.title}")


@app.command()
def today(ctx: Context) -> None:
    tasks(ctx, include_completed=False)


@app.command()
def projects(ctx: Context, as_json: bool = typer.Option(False, "--json")) -> None:
    ctx.obj["json"] = ctx.obj["json"] or as_json
    data = _db(ctx).projects()
    if ctx.obj["json"]:
        emit(ctx, data)
    else:
        for project in data:
            typer.echo(f"{project['name']:<20} {project['task_count']} tasks")


@app.command()
def search(ctx: Context, query: str, as_json: bool = typer.Option(False, "--json")) -> None:
    ctx.obj["json"] = ctx.obj["json"] or as_json
    items = _db(ctx).list_tasks(query=query)
    if ctx.obj["json"]:
        emit(ctx, items)
    else:
        for task in items:
            typer.echo(f"{task.id:>4}  {task.project:<14}  {task.title}")


@app.command()
def start(ctx: Context, task_id: Optional[int] = typer.Argument(None), preset: str = typer.Option("classic", "--preset"), minutes: Optional[int] = typer.Option(None, "--minutes")) -> None:
    try:
        status = TimerService(_db(ctx)).start(task_id, preset, minutes)
        emit(ctx, status, f"Started {status['preset']} focus session")
    except ResourceNotFoundError as error:
        fail(ctx, error, 3)
    except TimerConflictError as error:
        fail(ctx, error, 5)
    except ValueError as error:
        fail(ctx, error, 2)


@app.command()
def pause(ctx: Context) -> None:
    try:
        emit(ctx, TimerService(_db(ctx)).pause(), "Timer paused")
    except TimerConflictError as error:
        fail(ctx, error, 5)


@app.command()
def resume(ctx: Context) -> None:
    try:
        emit(ctx, TimerService(_db(ctx)).resume(), "Timer resumed")
    except TimerConflictError as error:
        fail(ctx, error, 5)


@app.command()
def stop(ctx: Context, complete_session: bool = typer.Option(False, "--complete")) -> None:
    try:
        result = TimerService(_db(ctx)).stop(complete_session)
        emit(ctx, result, f"Stopped timer after {int(result['recorded_seconds']) // 60} minutes")
    except TimerConflictError as error:
        fail(ctx, error, 5)


@app.command()
def status(ctx: Context, tmux: bool = typer.Option(False, "--tmux"), as_json: bool = typer.Option(False, "--json")) -> None:
    ctx.obj["json"] = ctx.obj["json"] or as_json
    data = TimerService(_db(ctx)).status()
    if tmux:
        if data["state"] == "idle":
            typer.echo(f"IDLE | {data['pending']} pending tasks")
        else:
            seconds = int(data.get("remaining_seconds") or 0)
            clock = f"{seconds // 60:02d}:{seconds % 60:02d}"
            mode = str(data["mode"]).upper().replace("_", " ")
            typer.echo(f"{clock} {mode} | {data.get('task_title') or 'Unlinked'}")
    elif ctx.obj["json"]:
        emit(ctx, data)
    elif data["state"] == "idle":
        typer.echo(f"Idle — {data['pending']} pending tasks")
    else:
        typer.echo(f"{data['state'].title()} {data['mode']} — {int(data.get('remaining_seconds') or 0) // 60} minutes remaining")


@app.command()
def report(ctx: Context, week: bool = typer.Option(False, "--week"), as_json: bool = typer.Option(False, "--json")) -> None:
    ctx.obj["json"] = ctx.obj["json"] or as_json
    data = _db(ctx).analytics()
    if ctx.obj["json"]:
        emit(ctx, data)
    else:
        focused = int(data["focus_week" if week else "focus_today"]) // 60
        label = "This week" if week else "Today"
        typer.echo(f"{label}: {focused} focused minutes, {data['done_today']} tasks completed, {data['streak']} day streak")


@app.command()
def export(ctx: Context, path: Path) -> None:
    _db(ctx).export_json(path)
    emit(ctx, {"path": str(path)}, f"Export complete: {path}")


@app.command(name="import")
def import_data(ctx: Context, path: Path) -> None:
    try:
        _db(ctx).import_json(path)
        emit(ctx, {"path": str(path)}, f"Import complete: {path}")
    except (ValueError, OSError) as error:
        fail(ctx, error, 2)


@app.command()
def backup(ctx: Context, path: Path) -> None:
    _db(ctx).backup(path)
    emit(ctx, {"path": str(path)}, f"Backup complete: {path}")


@app.command()
def completion(shell: str = typer.Argument(..., help="bash, zsh, fish, or powershell")) -> None:
    shell = shell.lower()
    if shell not in {"bash", "zsh", "fish", "powershell"}:
        raise typer.BadParameter("Choose bash, zsh, fish, or powershell")
    typer.echo(f"Run: pomoshell --show-completion {shell}")


def run() -> None:
    app()


if __name__ == "__main__":
    run()
