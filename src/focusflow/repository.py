from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .models import FocusSession, Task, now_iso


class TaskRepository:
    """SQLite persistence, deliberately independent from Textual widgets."""

    def __init__(self, path: str | Path = "pomoshell.db") -> None:
        self.path = Path(path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA busy_timeout = 3000")
        self.migrate()

    def migrate(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, color TEXT);
            CREATE TABLE IF NOT EXISTS tasks (
              id INTEGER PRIMARY KEY, title TEXT NOT NULL, project TEXT NOT NULL DEFAULT 'Inbox',
              priority INTEGER NOT NULL DEFAULT 2, due_date TEXT, recurrence TEXT,
              completed_at TEXT, archived_at TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tags (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS task_tags (task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
              tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE, PRIMARY KEY(task_id, tag_id));
            CREATE TABLE IF NOT EXISTS focus_sessions (
              id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
              started_at TEXT NOT NULL, ended_at TEXT, duration_seconds INTEGER NOT NULL DEFAULT 0,
              kind TEXT NOT NULL DEFAULT 'focus', completed INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tutor_messages (
              id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS active_timer (
              singleton INTEGER PRIMARY KEY CHECK(singleton = 1), task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
              mode TEXT NOT NULL, state TEXT NOT NULL, preset TEXT NOT NULL DEFAULT 'classic',
              duration_seconds INTEGER, elapsed_seconds INTEGER NOT NULL DEFAULT 0,
              started_at TEXT, updated_at TEXT NOT NULL
            );
            """
        )
        self.connection.execute("INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, ?)", (utc_now(),))
        self.connection.execute("INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (2, ?)", (utc_now(),))
        self.connection.execute("INSERT OR IGNORE INTO projects(name, color) VALUES ('Inbox', '#8b5cf6')")
        self.connection.commit()

    def add_task(self, task: Task) -> Task:
        cur = self.connection.execute(
            "INSERT INTO tasks(title, project, priority, due_date, recurrence, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (task.title.strip(), task.project.strip() or "Inbox", task.priority, task.due_date, task.recurrence, now_iso()),
        )
        task.id = int(cur.lastrowid)
        self._replace_tags(task.id, task.tags)
        self.connection.commit()
        return task

    def update_task(self, task: Task) -> None:
        if task.id is None:
            raise ValueError("Task must be saved before it can be updated")
        self.connection.execute(
            "UPDATE tasks SET title=?, project=?, priority=?, due_date=?, recurrence=? WHERE id=?",
            (task.title.strip(), task.project.strip() or "Inbox", task.priority, task.due_date, task.recurrence, task.id),
        )
        self._replace_tags(task.id, task.tags)
        self.connection.commit()

    def toggle(self, task_id: int) -> Task:
        row = self.connection.execute("SELECT completed_at, recurrence FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise KeyError(task_id)
        completed = None if row["completed_at"] else now_iso()
        self.connection.execute("UPDATE tasks SET completed_at=? WHERE id=?", (completed, task_id))
        if completed and row["recurrence"] == "daily":
            original = self.get_task(task_id)
            assert original
            original.id = None
            original.completed_at = None
            original.due_date = (date.today() + timedelta(days=1)).isoformat()
            self.add_task(original)
        self.connection.commit()
        return self.get_task(task_id)  # type: ignore[return-value]

    def archive(self, task_id: int) -> None:
        self.connection.execute("UPDATE tasks SET archived_at=? WHERE id=?", (now_iso(), task_id))
        self.connection.commit()

    def delete_task(self, task_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def get_task(self, task_id: int) -> Task | None:
        row = self.connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return self._task_from_row(row) if row else None

    def list_tasks(self, query: str = "", include_completed: bool = True) -> list[Task]:
        clauses = ["archived_at IS NULL"]
        args: list[str] = []
        if not include_completed:
            clauses.append("completed_at IS NULL")
        if query.strip():
            clauses.append("(title LIKE ? OR project LIKE ?)")
            args.extend([f"%{query.strip()}%", f"%{query.strip()}%"])
        rows = self.connection.execute(
            f"SELECT * FROM tasks WHERE {' AND '.join(clauses)} ORDER BY completed_at IS NOT NULL, priority ASC, due_date IS NULL, due_date, id DESC", args
        ).fetchall()
        return [self._task_from_row(row) for row in rows]

    def projects(self) -> list[dict[str, object]]:
        return [dict(row) for row in self.connection.execute("SELECT project AS name, COUNT(*) AS task_count FROM tasks WHERE archived_at IS NULL GROUP BY project ORDER BY project COLLATE NOCASE")]

    def pending_count(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM tasks WHERE archived_at IS NULL AND completed_at IS NULL").fetchone()[0])

    def active_timer(self) -> dict[str, object] | None:
        row = self.connection.execute("SELECT * FROM active_timer WHERE singleton=1").fetchone()
        return dict(row) if row else None

    def save_active_timer(self, timer: dict[str, object]) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO active_timer(singleton, task_id, mode, state, preset, duration_seconds, elapsed_seconds, started_at, updated_at)
                VALUES (1, :task_id, :mode, :state, :preset, :duration_seconds, :elapsed_seconds, :started_at, :updated_at)
                ON CONFLICT(singleton) DO UPDATE SET task_id=excluded.task_id, mode=excluded.mode, state=excluded.state,
                preset=excluded.preset, duration_seconds=excluded.duration_seconds, elapsed_seconds=excluded.elapsed_seconds,
                started_at=excluded.started_at, updated_at=excluded.updated_at""",
                timer,
            )

    def clear_active_timer(self) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM active_timer WHERE singleton=1")

    def _task_from_row(self, row: sqlite3.Row) -> Task:
        tags = self.connection.execute(
            "SELECT tags.name FROM tags JOIN task_tags ON tags.id=task_tags.tag_id WHERE task_tags.task_id=? ORDER BY tags.name", (row["id"],)
        ).fetchall()
        return Task(**dict(row), tags=tuple(item["name"] for item in tags))

    def _replace_tags(self, task_id: int, tags: tuple[str, ...]) -> None:
        self.connection.execute("DELETE FROM task_tags WHERE task_id=?", (task_id,))
        for tag in {tag.strip().lower() for tag in tags if tag.strip()}:
            self.connection.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (tag,))
            tag_id = self.connection.execute("SELECT id FROM tags WHERE name=?", (tag,)).fetchone()[0]
            self.connection.execute("INSERT INTO task_tags(task_id, tag_id) VALUES (?, ?)", (task_id, tag_id))

    def add_session(self, session: FocusSession) -> int:
        cur = self.connection.execute(
            "INSERT INTO focus_sessions(task_id, started_at, ended_at, duration_seconds, kind, completed) VALUES (?, ?, ?, ?, ?, ?)",
            (session.task_id, session.started_at, session.ended_at, session.duration_seconds, session.kind, int(session.completed)),
        )
        self.connection.commit()
        return int(cur.lastrowid)

    def analytics(self) -> dict[str, object]:
        today = date.today().isoformat()
        week = (date.today() - timedelta(days=6)).isoformat()
        focus_today = self.connection.execute("SELECT COALESCE(SUM(duration_seconds),0) FROM focus_sessions WHERE kind='focus' AND started_at >= ?", (today,)).fetchone()[0]
        focus_week = self.connection.execute("SELECT COALESCE(SUM(duration_seconds),0) FROM focus_sessions WHERE kind='focus' AND started_at >= ?", (week,)).fetchone()[0]
        done_today = self.connection.execute("SELECT COUNT(*) FROM tasks WHERE completed_at >= ?", (today,)).fetchone()[0]
        projects = self.connection.execute("SELECT project, COUNT(*) count FROM tasks WHERE archived_at IS NULL GROUP BY project ORDER BY count DESC").fetchall()
        streak = 0
        cursor = date.today()
        while self.connection.execute("SELECT 1 FROM focus_sessions WHERE kind='focus' AND started_at >= ? AND started_at < ? LIMIT 1", (cursor.isoformat(), (cursor + timedelta(days=1)).isoformat())).fetchone():
            streak += 1
            cursor -= timedelta(days=1)
        return {"focus_today": focus_today, "focus_week": focus_week, "done_today": done_today, "streak": streak, "projects": projects}

    def export_json(self, destination: str | Path) -> None:
        data = {table: [dict(row) for row in self.connection.execute(f"SELECT * FROM {table}")] for table in ("projects", "tasks", "tags", "task_tags", "focus_sessions", "settings", "tutor_messages")}
        Path(destination).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def import_json(self, source: str | Path) -> None:
        """Replace local data with a PomoShell JSON export after basic shape validation."""
        tables = ("projects", "tasks", "tags", "task_tags", "focus_sessions", "settings", "tutor_messages")
        data = json.loads(Path(source).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or any(not isinstance(data.get(table), list) for table in tables):
            raise ValueError("Not a valid PomoShell export")
        with self.connection:
            for table in reversed(tables):
                self.connection.execute(f"DELETE FROM {table}")
            for table in tables:
                for row in data[table]:
                    columns = tuple(row.keys())
                    placeholders = ", ".join("?" for _ in columns)
                    self.connection.execute(
                        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
                        tuple(row[column] for column in columns),
                    )
        self.migrate()

    def backup(self, destination: str | Path) -> None:
        self.connection.commit()
        shutil.copy2(self.path, destination)

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.connection.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.connection.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.connection.commit()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
