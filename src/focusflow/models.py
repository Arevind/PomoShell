from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class TimerMode(StrEnum):
    IDLE = "idle"
    FOCUS = "focus"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"
    PAUSED = "paused"


@dataclass(slots=True)
class Task:
    id: int | None
    title: str
    project: str = "Inbox"
    priority: int = 2
    due_date: str | None = None
    tags: tuple[str, ...] = ()
    recurrence: str | None = None
    completed_at: str | None = None
    archived_at: str | None = None
    created_at: str | None = None

    @property
    def complete(self) -> bool:
        return self.completed_at is not None


@dataclass(slots=True)
class FocusSession:
    id: int | None
    task_id: int | None
    started_at: str
    ended_at: str | None = None
    duration_seconds: int = 0
    kind: str = "focus"
    completed: bool = False


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

