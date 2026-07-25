from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .models import TimerMode


@dataclass
class FocusTimer:
    durations: dict[TimerMode, int] = field(default_factory=lambda: {TimerMode.FOCUS: 25 * 60, TimerMode.SHORT_BREAK: 5 * 60, TimerMode.LONG_BREAK: 15 * 60})
    clock: Callable[[], float] = time.monotonic
    mode: TimerMode = TimerMode.IDLE
    task_id: int | None = None
    completed_focuses: int = 0
    _started: float | None = None
    _elapsed_before_pause: float = 0
    _paused_mode: TimerMode | None = None

    def start(self, mode: TimerMode = TimerMode.FOCUS, task_id: int | None = None) -> None:
        if self.mode == TimerMode.PAUSED:
            self.mode = self._paused_mode or TimerMode.FOCUS
        else:
            self.mode, self.task_id, self._elapsed_before_pause = mode, task_id, 0
        self._paused_mode = None
        self._started = self.clock()

    def pause(self) -> None:
        if self.running:
            self._elapsed_before_pause = self.elapsed
            self._started = None
            self._paused_mode = self.mode
            self.mode = TimerMode.PAUSED

    def reset(self) -> None:
        self.mode, self.task_id, self._started, self._elapsed_before_pause, self._paused_mode = TimerMode.IDLE, None, None, 0, None

    @property
    def running(self) -> bool:
        return self._started is not None

    @property
    def elapsed(self) -> int:
        return int(self._elapsed_before_pause + (self.clock() - self._started if self._started is not None else 0))

    @property
    def duration(self) -> int:
        active_mode = self._paused_mode if self.mode == TimerMode.PAUSED else self.mode
        return self.durations.get(active_mode, self.durations[TimerMode.FOCUS])

    @property
    def remaining(self) -> int:
        return max(0, self.duration - self.elapsed)

    @property
    def progress(self) -> float:
        return min(1, self.elapsed / self.duration)

    def tick(self) -> TimerMode | None:
        if not self.running or self.remaining:
            return None
        completed = self.mode
        if completed == TimerMode.FOCUS:
            self.completed_focuses += 1
            next_mode = TimerMode.LONG_BREAK if self.completed_focuses % 4 == 0 else TimerMode.SHORT_BREAK
            self.start(next_mode)
        else:
            self.start(TimerMode.FOCUS, self.task_id)
        return completed
