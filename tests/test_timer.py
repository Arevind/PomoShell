from focusflow.models import TimerMode
from focusflow.timer import FocusTimer


class Clock:
    def __init__(self): self.value = 0.0
    def __call__(self): return self.value
    def advance(self, seconds): self.value += seconds


def test_pause_resume_and_reset():
    clock = Clock()
    timer = FocusTimer({TimerMode.FOCUS: 10, TimerMode.SHORT_BREAK: 3, TimerMode.LONG_BREAK: 6}, clock)
    timer.start(TimerMode.FOCUS, 7)
    clock.advance(4)
    timer.pause()
    clock.advance(20)
    assert timer.elapsed == 4
    timer.start()
    clock.advance(6)
    assert timer.tick() == TimerMode.FOCUS
    assert timer.mode == TimerMode.SHORT_BREAK
    timer.reset()
    assert timer.mode == TimerMode.IDLE
    assert timer.task_id is None


def test_every_fourth_focus_gets_long_break():
    clock = Clock()
    timer = FocusTimer({TimerMode.FOCUS: 1, TimerMode.SHORT_BREAK: 1, TimerMode.LONG_BREAK: 1}, clock)
    for completed in range(1, 5):
        timer.start(TimerMode.FOCUS)
        clock.advance(1)
        assert timer.tick() == TimerMode.FOCUS
        assert timer.mode == (TimerMode.LONG_BREAK if completed == 4 else TimerMode.SHORT_BREAK)

