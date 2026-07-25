from datetime import date, datetime

from focusflow.models import FocusSession, Task
from focusflow.repository import TaskRepository


def test_tasks_tags_completion_and_daily_recurrence(tmp_path):
    repo = TaskRepository(tmp_path / "focus.db")
    task = repo.add_task(Task(None, "Read chapter", "Physics", 1, tags=("exam", "study"), recurrence="daily"))
    assert task.id
    assert repo.get_task(task.id).tags == ("exam", "study")
    repo.toggle(task.id)
    assert repo.get_task(task.id).complete
    copies = [item for item in repo.list_tasks() if item.title == "Read chapter"]
    assert len(copies) == 2
    assert any(not item.complete and item.due_date == date.today().fromordinal(date.today().toordinal() + 1).isoformat() for item in copies)


def test_filters_archive_and_export(tmp_path):
    repo = TaskRepository(tmp_path / "focus.db")
    alpha = repo.add_task(Task(None, "Write essay", "History"))
    repo.add_task(Task(None, "Learn verbs", "Spanish"))
    assert [task.title for task in repo.list_tasks("essay")] == ["Write essay"]
    repo.archive(alpha.id)
    assert len(repo.list_tasks()) == 1
    destination = tmp_path / "export.json"
    repo.export_json(destination)
    assert 'Learn verbs' in destination.read_text(encoding="utf-8")
    replacement = TaskRepository(tmp_path / "replacement.db")
    replacement.import_json(destination)
    assert [task.title for task in replacement.list_tasks()] == ["Learn verbs"]


def test_analytics_counts_focus_sessions(tmp_path):
    repo = TaskRepository(tmp_path / "focus.db")
    task = repo.add_task(Task(None, "Practice"))
    repo.add_session(FocusSession(None, task.id, datetime.now().astimezone().isoformat(timespec="seconds"), duration_seconds=1500, completed=True))
    data = repo.analytics()
    assert data["focus_today"] == 1500
    assert data["streak"] == 1
