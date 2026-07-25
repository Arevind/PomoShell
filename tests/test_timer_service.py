from focusflow.repository import TaskRepository
from focusflow.services.timer_service import TimerConflictError, TimerService


def test_active_timer_persists_pause_resume_and_stop(tmp_path):
    repo = TaskRepository(tmp_path / "pomo.db")
    task = repo.add_task(__import__("focusflow.models", fromlist=["Task"]).Task(None, "Deep work"))
    service = TimerService(repo)
    started = service.start(task.id, minutes=10)
    assert started["state"] == "running"
    assert TimerService(TaskRepository(tmp_path / "pomo.db")).status()["state"] == "running"
    paused = service.pause()
    assert paused["state"] == "paused"
    resumed = service.resume()
    assert resumed["state"] == "running"
    stopped = service.stop()
    assert stopped["state"] == "idle"
    assert repo.analytics()["focus_today"] >= 0


def test_only_one_timer_can_be_active(tmp_path):
    service = TimerService(TaskRepository(tmp_path / "pomo.db"))
    service.start(minutes=1)
    try:
        service.start(minutes=1)
    except TimerConflictError:
        pass
    else:
        raise AssertionError("Expected an active timer conflict")


def test_reset_discards_an_active_timer_without_a_session(tmp_path):
    repo = TaskRepository(tmp_path / "pomo.db")
    service = TimerService(repo)
    service.start(minutes=1)
    assert service.reset() == {"state": "idle", "reset": True}
    assert service.status()["state"] == "idle"
