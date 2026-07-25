from pathlib import Path

from focusflow.repository import TaskRepository
from focusflow.services.task_service import TaskService
from focusflow.services.timer_service import TimerService


def test_local_task_and_timer_services_support_tutor_request(tmp_path):
    repo = TaskRepository(Path(tmp_path) / "pomo.db")
    task = TaskService(repo).add("Study RAG")
    status = TimerService(repo).start(task.id, minutes=25)
    assert task.title == "Study RAG"
    assert status["task_id"] == task.id
    assert status["duration_seconds"] == 1500
