from __future__ import annotations

from ..models import Task
from ..repository import TaskRepository


class ResourceNotFoundError(LookupError):
    pass


class TaskService:
    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def add(self, title: str, project: str = "Inbox", priority: int = 2, due_date: str | None = None, tags: tuple[str, ...] = ()) -> Task:
        if not title.strip():
            raise ValueError("Task title cannot be empty")
        if priority not in (1, 2, 3):
            raise ValueError("Priority must be 1, 2, or 3")
        return self.repository.add_task(Task(None, title, project, priority, due_date, tags))

    def get(self, task_id: int) -> Task:
        task = self.repository.get_task(task_id)
        if not task:
            raise ResourceNotFoundError(f"Task {task_id} was not found")
        return task

    def complete(self, task_id: int) -> Task:
        task = self.get(task_id)
        return task if task.complete else self.repository.toggle(task_id)

    def restore(self, task_id: int) -> Task:
        task = self.get(task_id)
        return self.repository.toggle(task_id) if task.complete else task

    def archive(self, task_id: int) -> None:
        self.get(task_id)
        self.repository.archive(task_id)

    def update(self, task: Task) -> Task:
        self.get(task.id or -1)
        self.repository.update_task(task)
        return task

    def delete(self, task_id: int) -> None:
        self.get(task_id)
        self.repository.delete_task(task_id)
