from __future__ import annotations

from datetime import datetime, timezone

from ..models import FocusSession
from ..repository import TaskRepository, utc_now
from .task_service import ResourceNotFoundError


class TimerConflictError(RuntimeError):
    pass


PRESETS: dict[str, dict[str, int]] = {
    "classic": {"focus": 25 * 60, "short_break": 5 * 60, "long_break": 15 * 60, "long_break_after": 4},
    "extended": {"focus": 50 * 60, "short_break": 10 * 60, "long_break": 20 * 60, "long_break_after": 4},
    "deep": {"focus": 90 * 60, "short_break": 20 * 60, "long_break": 30 * 60, "long_break_after": 2},
}


class TimerService:
    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def start(self, task_id: int | None = None, preset: str = "classic", minutes: int | None = None) -> dict[str, object]:
        active = self.repository.active_timer()
        if active:
            raise TimerConflictError("A timer is already active; pause or stop it first")
        if task_id is not None and not self.repository.get_task(task_id):
            raise ResourceNotFoundError(f"Task {task_id} was not found")
        if preset not in PRESETS:
            raise ValueError(f"Unknown preset '{preset}'")
        duration = minutes * 60 if minutes else PRESETS[preset]["focus"]
        if duration <= 0:
            raise ValueError("Minutes must be positive")
        timer = {"task_id": task_id, "mode": "focus", "state": "running", "preset": preset, "duration_seconds": duration, "elapsed_seconds": 0, "started_at": utc_now(), "updated_at": utc_now()}
        self.repository.save_active_timer(timer)
        return self.status()

    def status(self) -> dict[str, object]:
        timer = self.repository.active_timer()
        if not timer:
            return {"state": "idle", "pending": self.repository.pending_count()}
        elapsed = int(timer["elapsed_seconds"])
        if timer["state"] == "running" and timer["started_at"]:
            started = datetime.fromisoformat(str(timer["started_at"]))
            elapsed += max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
        duration = timer["duration_seconds"]
        timer["elapsed_seconds"] = elapsed
        timer["remaining_seconds"] = max(0, int(duration) - elapsed) if duration else None
        task = self.repository.get_task(int(timer["task_id"])) if timer["task_id"] else None
        timer["task_title"] = task.title if task else None
        return timer

    def pause(self) -> dict[str, object]:
        timer = self.repository.active_timer()
        if not timer:
            raise TimerConflictError("No active timer")
        if timer["state"] == "paused":
            return self.status()
        status = self.status()
        timer.update({"state": "paused", "elapsed_seconds": status["elapsed_seconds"], "started_at": None, "updated_at": utc_now()})
        self.repository.save_active_timer(timer)
        return self.status()

    def resume(self) -> dict[str, object]:
        timer = self.repository.active_timer()
        if not timer:
            raise TimerConflictError("No active timer")
        timer.update({"state": "running", "started_at": utc_now(), "updated_at": utc_now()})
        self.repository.save_active_timer(timer)
        return self.status()

    def stop(self, completed: bool = False) -> dict[str, object]:
        status = self.status()
        if status["state"] == "idle":
            raise TimerConflictError("No active timer")
        self.repository.add_session(FocusSession(None, status.get("task_id"), utc_now(), utc_now(), int(status["elapsed_seconds"]), str(status["mode"]), completed))
        self.repository.clear_active_timer()
        return {"state": "idle", "recorded_seconds": status["elapsed_seconds"], "completed": completed}

    def reset(self) -> dict[str, object]:
        """Discard the active countdown without recording a focus session."""
        if not self.repository.active_timer():
            raise TimerConflictError("No active timer")
        self.repository.clear_active_timer()
        return {"state": "idle", "reset": True}
